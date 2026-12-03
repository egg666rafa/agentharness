from pathlib import Path
import json
import os
import sys
import uvicorn

from usage_gate import install

os.environ['LITELLM_CONFIG_PATH']=str(Path(sys.argv[1]).resolve(strict=True))
os.environ['CONFIG_FILE_PATH']=os.environ['LITELLM_CONFIG_PATH']
install()
from litellm.proxy.proxy_server import app

MAX_REQUEST = 2 * 1024 * 1024


async def reject(send, status):
    await send({'type':'http.response.start','status':status,'headers':[]})
    await send({'type':'http.response.body','body':b''})


async def restricted(scope, receive, send):
    if scope['type'] == 'lifespan':
        return await app(scope,receive,send)
    if scope['type'] == 'websocket':
        return await send({'type':'websocket.close','code':1008})
    route = scope['method'],scope['path']
    if route == ('GET','/health/liveliness') and not scope['query_string']:
        return await app(scope,receive,send)
    if route != ('POST','/v1/chat/completions') or scope['query_string']:
        return await reject(send,404)
    # Billing hook covers the streaming OpenAI adapter only. No alternate format,
    # model override, dynamic upstream or LiteLLM mock parameters pass this boundary.
    body = bytearray()
    while True:
        event = await receive()
        if event['type'] == 'http.disconnect':return
        body.extend(event.get('body',b''))
        if len(body)>MAX_REQUEST:return await reject(send,413)
        if not event.get('more_body'):break
    try:
        request = json.loads(body)
    except (ValueError,RecursionError):
        return await reject(send,400)
    if (not isinstance(request,dict) or request.get('stream') is not True
            or request.get('stream_options') != {'include_usage':True} or
            set(request)-{'model','messages','tools','max_tokens','stream','stream_options'}):
        return await reject(send,400)
    restored=False
    async def replay():
        nonlocal restored
        if restored:return await receive()
        restored=True
        return {'type':'http.request','body':bytes(body),'more_body':False}
    await app(scope,replay,send)


port=int(sys.argv[2]) if len(sys.argv)>2 else 4008
uvicorn.run(restricted,host='127.0.0.1',port=port,access_log=False,log_level='warning')
