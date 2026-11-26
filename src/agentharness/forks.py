"""Finished-turn conversation forks. History snapshots are not filesystem rollbacks."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid
from .artifacts import ArtifactAccess
from .persistence import atomic_json, read_atomic_json
from .tools import check_no_links

MAX_SEED = 24 * 1024 * 1024


def _root(manager, key):
    from .sessions import identifier
    return check_no_links(manager.storage/'forks'/identifier(key))


def seed(manager, session_id):
    rows = manager.store.rows('SELECT * FROM session_forks WHERE session_id=?', (session_id,))
    if not rows:
        return None
    row = rows[0]; path = _root(manager, session_id)/'seed.json'
    check_no_links(path)
    if path.stat().st_size > MAX_SEED:
        raise ValueError('分支历史超过快照上限')
    raw = path.read_bytes()
    if len(raw) > MAX_SEED or hashlib.sha256(raw).hexdigest() != row['seed_sha256']:
        raise ValueError('分支历史快照已改变；不会改读原对话代替')
    return json.loads(raw)


def _commit(manager, key, original, source_turn, request_id, digest):
    from .sessions import now
    # All visible rows commit together, after the immutable seed has been published.
    with manager.store.lock, manager.store.db:
        manager.store.db.execute('INSERT INTO sessions(id,title,workspace_id,profile,created) VALUES(?,?,?,?,?)',
            (key, original['title'][:64]+' · 分支', original['workspace_id'], original['profile'], now()))
        manager.store.db.execute('INSERT INTO session_preferences(session_id,mode) VALUES(?,?)', (key, original['mode']))
        manager.store.db.execute('INSERT INTO session_forks VALUES(?,?,?,?,?)',
            (key, original['id'], source_turn, request_id, digest))


def create(manager, session_id, turn_id, request_id):
    from .sessions import identifier, TERMINAL
    original = manager.session(session_id); identifier(turn_id)
    if not isinstance(request_id, str) or not re.fullmatch(r'[\w-]{8,80}', request_id):
        raise ValueError('Invalid request ID')
    existing = manager.store.rows('SELECT * FROM session_forks WHERE source_session=? AND request_id=?', (session_id, request_id))
    if existing:
        if existing[0]['source_turn'] != turn_id:
            raise ValueError('同一分支请求不能选择不同轮次')
        return manager.session(existing[0]['session_id'])
    selected = manager.turn(turn_id)
    if selected['session_id'] != session_id or selected['state'] not in TERMINAL:
        raise ValueError('只能从本对话已结束的轮次新建分支')
    original = dict(original)
    original['profile'] = selected['profile']
    original['mode'] = json.loads(selected['preferences']).get('behavior',{}).get('mode','general')
    prefix = manager.store.rows('SELECT id,state FROM turns WHERE session_id=? AND rowid<=(SELECT rowid FROM turns WHERE id=?) ORDER BY rowid', (session_id, turn_id))
    if any(t['state'] not in TERMINAL for t in prefix):
        raise ValueError('选定位置之前还有未结束任务，不能截取不完整历史')
    key = uuid.uuid5(uuid.NAMESPACE_URL, session_id+'/'+request_id).hex
    final = _root(manager, key); final.parent.mkdir(exist_ok=True)
    if not final.exists():
        staging = final.with_name(key+'.staging-'+uuid.uuid4().hex); staging.mkdir()
        try:
            history, context_seed = manager._history(selected, inclusive=True)
            history.append({'role':'assistant','content':'[宿主分支说明] 以下是新对话：仅继承截至选定轮次的历史和只读产物；work/ 从空目录开始，不是原会话文件回滚或工作副本快照。需要旧工作文件时请明确重新提供。'})
            refs = context_seed[1] if context_seed else {}
            context = staging/'context'; context.mkdir()
            total = 0
            for ref, size in refs.items():
                if not re.fullmatch(r'ctx-[0-9a-f]{64}', ref):
                    raise ValueError('无效上下文归档引用')
                source = check_no_links(Path(context_seed[0])/(ref+'.txt'))
                if source.stat().st_size>1024*1024:
                    raise ValueError('分支所需上下文归档超过上限')
                raw = source.read_bytes(); total += len(raw)
                if len(raw) != size or len(raw)>1024*1024 or total>16*1024*1024 or hashlib.sha256(raw).hexdigest()!=ref[4:]:
                    raise ValueError('分支所需上下文归档已变化')
                (context/source.name).write_bytes(raw)
            own_ids = {t['id'] for t in prefix}
            inherited = seed(manager, session_id)
            turns = [t for t in manager.detail(session_id)['turns'] if t.get('inherited') or t['id'] in own_ids]
            records = dict(inherited.get('records', {})) if inherited else {}
            for t in turns:
                if not t.get('inherited'):
                    records[t['id']] = {s['id']: manager.read_receipt(t['id'], s['id']) for s in t.get('sources', [])}
                t['inherited'] = True; t['partial'] = ''
            grants = manager._artifact_sources(selected, inclusive=True)
            for t in turns:
                t['artifacts'] = sorted(grants.get(t['id'],{}).get('files',{}))
            # Reject changed historical files now; reads also validate the committed hash later.
            access = ArtifactAccess(grants)
            for turn, grant in grants.items():
                for name in grant['files']:
                    path, expected = access.resolve(f'artifacts/{turn}/{name}')
                    if path.stat().st_size > 16*1024*1024 or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
                        raise ValueError('分支历史产物与已提交哈希不一致')
            value = {'source_session':session_id,'source_turn':turn_id,'history':history,'refs':refs,
                     'artifact_sources':grants,'turns':turns,'records':records,'work_policy':'empty_independent'}
            if len(json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8'))>MAX_SEED-4096:
                raise ValueError('分支历史超过本地快照上限')
            atomic_json(staging/'seed.json',value)
            staging.rename(final)
        finally:
            if staging.exists():
                # Only the exact internal staging directory is ever removed, never source/work.
                if staging.resolve().parent != final.parent.resolve():
                    raise ValueError('Invalid fork staging path')
                shutil.rmtree(staging)
    value = read_atomic_json(final/'seed.json')
    if value['source_session'] != session_id or value['source_turn'] != turn_id:
        raise ValueError('分支请求与已发布快照冲突')
    digest = hashlib.sha256((final/'seed.json').read_bytes()).hexdigest()
    _commit(manager,key,original,turn_id,request_id,digest)
    manager.changed()
    return manager.session(key)


def artifact(manager, session_id, turn_id, relative):
    data = seed(manager, session_id)
    if data is None:
        raise ValueError('没有继承产物')
    access = ArtifactAccess(data['artifact_sources'])
    path, expected = access.resolve(f'artifacts/{turn_id}/{relative}')
    if path.stat().st_size > 16*1024*1024:
        raise ValueError('历史产物超过读取上限')
    raw = path.read_bytes(); access.validate(f'artifacts/{turn_id}/{relative}',raw,expected)
    return raw
