"""Host-side turn intervention; never model tools and never an implicit new turn."""
import re
from .control import queue_instruction, instruction_records
from .persistence import load_checkpoint

REQUEST_ID = re.compile(r'[\w-]{8,80}\Z')


def supplement_turn(manager, key, text, request_id):
    turn = manager.turn(key)
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError('补充要求须为 1–4000 字')
    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
        raise ValueError('Invalid supplement request ID')
    text = text.strip()
    folder = manager.path(key)
    # A lost HTTP response can be retried even after the run has finished.
    for record in instruction_records(folder):
        if record.get('request_id') == request_id:
            if record['text'] != text:
                raise ValueError('补充请求 ID 已用于不同内容')
            with manager.store.lock,manager.store.db:manager._publish(key,'supplement',record['id'])
            return {'id': record['id'], 'accepted': True, 'duplicate': True}
    if turn['state'] not in {'RUNNING', 'PAUSED', 'INTERRUPTED', 'WAITING_USER'}:
        raise ValueError('本轮已结束或尚未开始；请作为下一条消息发送')
    if key in manager.controls and manager.controls[key].requested():
        raise ValueError('本轮正在取消，不能再补充；请等停止后发送新消息')
    marker = folder/'control'/'cancel.request'
    if marker.exists():
        raise ValueError('本轮已有取消请求；请停止后发送新消息')
    data = load_checkpoint(folder)
    if data['phase'] in {'final_received', 'stopped'} and data['state'] not in {'INTERRUPTED'}:
        raise ValueError('本轮已取得最终回复；请作为下一条消息发送')
    if data.get('state') in {'FAILED', 'LIMITED', 'CANCELLED', 'COMPLETED'}:
        raise ValueError('本轮已经停止；请作为下一条消息发送')
    identifier = queue_instruction(folder, text, request_id=request_id)
    with manager.store.lock,manager.store.db:manager._publish(key,'supplement',identifier)
    manager.changed()
    return {'id': identifier, 'accepted': True, 'duplicate': False}
