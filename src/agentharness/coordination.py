"""Local bounded coordination: durable task receipts, not an LLM router.

Events share the caller's SQLite transaction with the state they announce. They
never execute tools, infer task ownership, or inject one task's result into another.
"""
from datetime import datetime,timezone

def install(store):
    with store.lock,store.db:
        store.db.executescript("""
        CREATE TABLE IF NOT EXISTS task_events(
          sequence INTEGER PRIMARY KEY AUTOINCREMENT,
          event_key TEXT NOT NULL UNIQUE,
          session_id TEXT NOT NULL REFERENCES sessions(id),
          turn_id TEXT NOT NULL REFERENCES turns(id),
          kind TEXT NOT NULL,state TEXT NOT NULL,reason TEXT,created TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS task_events_session ON task_events(session_id,sequence);
        """)

def emit(manager,turn,kind,*,suffix=None):
    # Caller owns store.lock + transaction; duplicate _finish/recovery is harmless.
    key=turn['id']+':'+kind+':'+str(suffix if suffix is not None else str(turn.get('resume_count',0))+':'+turn['state'])
    manager.store.db.execute("INSERT INTO task_events(event_key,session_id,turn_id,kind,state,reason,created) VALUES(?,?,?,?,?,?,?) ON CONFLICT(event_key) DO NOTHING",
        (key,turn['session_id'],turn['id'],kind,turn['state'],turn.get('reason'),datetime.now(timezone.utc).isoformat()))

def events(manager,after=0,limit=50,session_id=None,latest=False):
    if type(after) is not int or after<0 or after>2**63-1 or type(limit) is not int or not 1<=limit<=100:
        raise ValueError('事件游标须为非负整数；每页1至100条')
    if type(latest) is not bool or (latest and after):raise ValueError('最新页不能与增量游标同时使用')
    where='e.sequence>?';args=[after]
    if session_id is not None:
        manager.session(session_id);where+=' AND e.session_id=?';args.append(session_id)
    rows=manager.store.rows('SELECT e.sequence,e.session_id,e.turn_id,e.kind,e.state,e.reason,e.created,s.title FROM task_events e JOIN sessions s ON s.id=e.session_id WHERE '+where+' ORDER BY e.sequence '+('DESC' if latest else 'ASC')+' LIMIT ?',(*args,limit+1))
    more=len(rows)>limit;rows=rows[:limit]
    if latest:rows.reverse();more=False
    return {'events':rows,'cursor':rows[-1]['sequence'] if rows else after,'has_more':more}
