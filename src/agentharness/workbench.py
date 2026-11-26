"""Presentation-only session settings and durable read receipts. Never execute a task."""
import json

OPEN_STATES = ('QUEUED','RUNNING','PAUSED','WAITING_USER','INTERRUPTED')


def update_session(manager, key, data):
    manager.session(key)
    if not isinstance(data, dict) or not data or set(data) - {'title','pinned','archived'}:
        raise ValueError('只允许修改 title、pinned、archived')
    if 'title' in data:
        title = data['title']
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120 or any(ord(c)<32 for c in title):
            raise ValueError('会话标题须为 1—120 个字符，不能包含换行或控制字符')
    for field in ('pinned','archived'):
        if field in data and type(data[field]) is not bool:
            raise ValueError(field + ' 必须是布尔值')
    with manager.store.lock, manager.store.db:
        db=manager.store.db
        if data.get('archived') and db.execute("SELECT 1 FROM turns WHERE session_id=? AND state IN ('QUEUED','RUNNING','PAUSED','WAITING_USER','INTERRUPTED') LIMIT 1",(key,)).fetchone():
            raise ValueError('此会话仍有未结束任务，请先完成或取消，再归档')
        if 'title' in data:db.execute('UPDATE sessions SET title=? WHERE id=?',(data['title'].strip(),key))
        db.execute('INSERT OR IGNORE INTO session_preferences(session_id) VALUES(?)',(key,))
        for field in ('pinned','archived'):
            if field in data:db.execute('UPDATE session_preferences SET '+field+'=? WHERE session_id=?',(int(data[field]),key))
    manager.changed()
    return manager.session(key)


def read_receipts(messages, include_lines=False):
    """Return only successful, paired read results stored in this turn's checkpoint.

    A receipt is the page the model actually received, not a whole-file snapshot.
    No fallback reads of current disk content are allowed here.
    """
    calls={};receipts=[]
    for message in messages:
        if message.get('role')=='assistant':
            for call in message.get('tool_calls',[]):
                calls[call.get('id')]=call.get('function',{}).get('name')
        if message.get('role')!='tool' or calls.get(message.get('tool_call_id')) not in {'read_file','read_artifact'}:continue
        try:value=json.loads(message.get('content',''))
        except (TypeError,ValueError):continue
        if not isinstance(value,dict) or not value.get('ok'):continue
        data=value.get('data',{})
        if not isinstance(data,dict) or not isinstance(data.get('path'),str) or not isinstance(data.get('lines'),list):continue
        lines=[x for x in data['lines'] if isinstance(x,dict) and type(x.get('line')) is int and isinstance(x.get('text'),str)]
        receipt={'id':message['tool_call_id'],'path':data['path'],'sha256':data.get('sha256'),
                 'start_line':lines[0]['line'] if lines else None,'end_line':lines[-1]['line'] if lines else None,
                 'total_lines':data.get('total_lines'),'kind':'recorded_read'}
        if include_lines:receipt['lines']=lines
        receipts.append(receipt)
    return receipts
