"""Task-level transport for the workbench.

A task is a thin product object over one existing session. The Runtime,
checkpoints, tools and recovery remain unchanged.
"""
import asyncio
import json

from fastapi import Request
from fastapi.responses import StreamingResponse
from .task_templates import template_list


def register_routes(app, manager):
    async def body(request):
        value = await request.json()
        if not isinstance(value, dict):
            raise ValueError('Expected a JSON object')
        return value

    @app.get('/api/task-templates')
    async def templates():
        return {'templates': template_list()}

    @app.get('/api/tasks')
    async def list_tasks(limit: int = 50):
        return {'tasks': manager.tasks(limit), 'templates': template_list()}

    @app.post('/api/tasks')
    async def create_task(request: Request):
        data = await body(request)
        if set(data) - {'goal', 'workspace_id', 'profile', 'template', 'message', 'request_id'}:
            raise ValueError('任务只接受 goal、workspace_id、profile、template、message、request_id')
        task = manager.create_task(data.get('goal'), data.get('workspace_id') or None,
                                   data.get('profile'), data.get('template', 'solution-scout'),
                                   message=data.get('message'), request_id=data.get('request_id'))
        return manager.task_detail(task['session_id'])

    @app.get('/api/tasks/{key}')
    async def task_detail(key: str):
        return manager.task_detail(key)

    @app.post('/api/tasks/{key}/messages')
    async def task_message(key: str, request: Request):
        data = await body(request)
        from .task_options import message_arguments
        return manager.submit(key, **message_arguments(data))

    @app.post('/api/tasks/{key}/supplements')
    async def task_supplement(key:str,request:Request):
        data=await body(request)
        if set(data)!={'turn_id','message','request_id'}:raise ValueError('补充须指定turn_id、message、request_id')
        manager.task(key)
        if manager.turn(data['turn_id'])['session_id']!=key:raise ValueError('目标轮次不属于此任务')
        return manager.supplement(data['turn_id'],data['message'],data['request_id'])

    @app.post('/api/tasks/{key}/cancel')
    async def task_cancel(key: str):
        return manager.task_cancel(key)

    @app.post('/api/tasks/{key}/resume')
    async def task_resume(key: str):
        return manager.task_resume(key)

    @app.get('/api/tasks/{key}/artifacts')
    async def task_artifacts(key: str):
        data = manager.task_detail(key)
        return {'task': data['task'], 'artifacts': data['artifacts']}

    @app.get('/api/tasks/{key}/sources')
    async def task_sources(key: str):
        data = manager.task_detail(key)
        sources = []
        for turn in data['turns']:
            for source in turn.get('sources', []):
                sources.append({**source, 'turn_id': turn['id'], 'message': turn['message'][:80]})
        return {'task': data['task'], 'sources': sources}

    @app.get('/api/tasks/{key}/events')
    async def task_events(key: str, request: Request):
        manager.task(key)
        async def stream():
            revision = -1
            heartbeat = 0
            while not await request.is_disconnected():
                if revision != manager.revision:
                    revision = manager.revision
                    yield ('id: %s\nevent: snapshot\ndata: %s\n\n' %
                           (revision, json.dumps(manager.task_detail(key), ensure_ascii=False)))
                heartbeat += 1
                if heartbeat % 50 == 0:
                    yield ': keepalive\n\n'
                await asyncio.sleep(.2)
        return StreamingResponse(stream(), media_type='text/event-stream',
                                 headers={'X-Accel-Buffering': 'no'})
