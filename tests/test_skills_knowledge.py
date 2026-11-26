"""Mechanism/integration checks only: no paid model, benchmark, or quality comparison."""
import asyncio
import copy
import hashlib
import json
import time
import uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.delivery import chat_task
from agentharness.learning_resources import freeze as freeze_resources, validate as validate_resources
from agentharness.persistence import atomic_json, read_atomic_json
from agentharness.runtime import Runtime
from agentharness.semantic_knowledge import assertion, json_facts, validate as validate_knowledge, PREFIX as KNOWLEDGE_PREFIX
from agentharness.sessions import ChatManager
from agentharness.skills import SkillRegistry, validate as validate_skills, PREFIX as SKILL_PREFIX
from agentharness.tools import ToolFailure
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, final, tool_reply, call


@pytest.fixture
def manager(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *a: ScriptedProvider([final('fixture')]),learning_resources_enabled=True)
    yield m
    m.store.close()


def session(m,tmp_path,name='project'):
    root=tmp_path/name;root.mkdir(exist_ok=True)
    w=m.bind_workspace(str(root));return m.create_session(w['id'])


def seed(m,s,document=None,*,receipts=None,claim='助手的未验证结论',state='COMPLETED'):
    document=document if document is not None else {'runtime':{'python':'.eval-venv'},'workers':2}
    raw=json.dumps(document,ensure_ascii=False)
    file_sha=hashlib.sha256(raw.encode()).hexdigest()
    t=m.submit(s['id'],'配置 settings.json runtime python workers',uuid.uuid4().hex,options={'knowledge':True,'memory':False})
    if receipts is None:
        result={'ok':True,'data':{'path':'workspace/settings.json','lines':[{'line':1,'text':raw}],
                'total_lines':1,'next_line':None,'sha256':file_sha,'newline':'LF','bom':False}}
        receipts=[('read_file',{'path':'workspace/settings.json','start_line':1,'max_lines':80},result)]
    messages=[]
    for i,(tool,args,result) in enumerate(receipts):
        messages += [{'role':'assistant','content':None,'tool_calls':[call('c'+str(i),tool,**args)]},
                     {'role':'tool','tool_call_id':'c'+str(i),'content':json.dumps(result,ensure_ascii=False)}]
    folder=m.path(t['id']);folder.mkdir(parents=True,exist_ok=True)
    atomic_json(folder/'checkpoint.json',{'format':1,'state':state,'turn_start':0,'messages':messages})
    m.store.write('UPDATE turns SET state=?,response=?,reason=? WHERE id=?',(state,claim,'fixture',t['id']))
    return m.turn(t['id']),m.project_memory.capture(t['id'])


def view(m,s,**opts):
    return freeze_resources(m,s,opts or {'skills':True,'knowledge':True},'settings.json runtime python workers 项目评测')


def tools(m,s,frozen,tmp_path):
    outputs=tmp_path/('outputs-'+uuid.uuid4().hex);outputs.mkdir()
    return WorkspaceTools(m.storage/'inputs',outputs,chat_task(None).policy,s['workspace_path'],learning_resources=frozen)


def proposal(memory,value='先检查已安装的测试解释器'):
    return {'subject':'项目评测','predicate':'执行前检查','value':value,'conditions':['仅当前项目','运行完整测试前'],
            'evidence':[{'memory_id':memory['id'],'source_sha256':memory['source_sha256'],'receipt_index':0,
                         'quote':memory['source']['receipts'][0]['receipt_excerpt']}]}


def update(m,row,status,**kwargs):
    return m.knowledge.update(row['id'],{'revision':row['revision'],'status':status,'note':'操作者核对来源后处理','expires_at':None,**kwargs})


def test_disabled_host_and_default_requests_unchanged(tmp_path):
    m=ChatManager(tmp_path/'legacy',lambda *a:ScriptedProvider([final()]))
    try:
        s=session(m,tmp_path)
        tables={r['name'] for r in m.store.rows("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not {'semantic_knowledge','semantic_knowledge_revisions','project_memories'} & tables
        assert 'learning_resources' not in m.index()
        for key in ('skills','knowledge'):
            with pytest.raises(ValueError,match='尚未启用'):
                m.submit(s['id'],'调研配置',uuid.uuid4().hex,options={key:True})
        turn=m.submit(s['id'],'普通任务',uuid.uuid4().hex,options={})
        frozen=json.loads(turn['preferences'])
        assert set(frozen['task_options'])=={'memory','observer','review','versions'}
        assert 'learning_resources' not in frozen['behavior']
    finally:m.store.close()


def test_skill_catalog_progressive_disclosure_and_frozen_version():
    snapshot=SkillRegistry().freeze();entry=snapshot['entries'][0]
    assert entry['id']=='evidence-research'
    assert 'check_skill_output' in entry['body'] and 'check_skill_output' not in snapshot['index']
    assert len(snapshot['index'])<len(entry['body'])/2
    assert entry['version']==hashlib.sha256(entry['body'].encode()).hexdigest()


@pytest.mark.parametrize('mutation', ['body','index','version','path','description'])
def test_skill_snapshot_tamper_rejected(mutation):
    value=SkillRegistry().freeze()
    if mutation=='index':value['index']+='changed'
    else:value['entries'][0][mutation]+='changed'
    with pytest.raises(ValueError):validate_skills(value)


@pytest.mark.parametrize('header',['name: bad\ndescription: x','name: test\nname: test\ndescription: x','name: test\ndescription: x\nexecute: shell','description: x'])
def test_registry_rejects_unsupported_or_ambiguous_frontmatter(tmp_path,header):
    root=tmp_path/'registry';folder=root/'test';folder.mkdir(parents=True)
    (folder/'SKILL.md').write_text('---\n'+header+'\n---\nBody',encoding='utf-8')
    with pytest.raises(ValueError):SkillRegistry(root).freeze()


def test_skill_path_is_exact_readonly_and_version_frozen(manager,tmp_path):
    s=session(manager,tmp_path);snapshot=view(manager,s,skills=True);w=tools(manager,s,snapshot,tmp_path)
    entry=snapshot['skills']['entries'][0]
    read=w.read_file(entry['path'],1,80)
    assert read['learning_resource']['kind']=='skill'
    assert read['sha256']==entry['version']
    assert entry['path'] in w.loaded_learning_resources
    assert not w.execute('write_file',json.dumps({'path':entry['path'],'content':'replace'}))['ok']
    for path in [SKILL_PREFIX+'../SKILL.md',entry['path'].replace(entry['version'],'0'*64),'artifacts/knowledge/guess.json']:
        with pytest.raises(ToolFailure):w.read_file(path,1,80)


def test_knowledge_needs_bound_project_but_skills_work_without_it(manager):
    s=manager.create_session()
    turn=manager.submit(s['id'],'项目调研',uuid.uuid4().hex,options={'skills':True})
    assert json.loads(turn['preferences'])['behavior']['learning_resources']['skills']
    with pytest.raises(ValueError,match='绑定'):
        manager.submit(s['id'],'知识',uuid.uuid4().hex,options={'knowledge':True})


@pytest.mark.parametrize('bad',[1,'true',None,[]])
def test_options_require_bool(manager,tmp_path,bad):
    s=session(manager,tmp_path)
    with pytest.raises(ValueError):manager.submit(s['id'],'知识',uuid.uuid4().hex,options={'knowledge':bad})


def test_json_observations_become_structured_knowledge_not_transcript(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s)
    result=manager.knowledge.distill(memory['id'])
    assert result['derived']==2
    rows=manager.knowledge.list(s['workspace_id'])
    assert {r['predicate'] for r in rows}=={'json:/runtime/python','json:/workers'}
    py=next(r for r in rows if r['predicate']=='json:/runtime/python')
    assert py['value']=='.eval-venv' and py['kind']=='fact' and py['status']=='active'
    assert py['subject']=='workspace/settings.json'
    assert py['derivation']['method']=='complete_json_receipt'
    assert py['evidence'][0]['source_sha256']==memory['source_sha256']
    assert '历史来源观测' in ' '.join(py['conditions'])
    assert manager.memory.list()==[]
    # Retrying the same source does not duplicate records or revisions.
    manager.knowledge.distill(memory['id'])
    assert len(manager.store.rows('SELECT * FROM semantic_knowledge_revisions'))==2


@pytest.mark.parametrize('case',['failed','partial','wrong_path','bad_sha','assistant_only','truncated','list_value','secret_key'])
def test_do_not_abstract_unsupported_evidence(manager,tmp_path,case):
    s=session(manager,tmp_path)
    raw='{"workers":2}'
    data={'path':'workspace/settings.json','lines':[{'line':1,'text':raw}],'total_lines':1,'next_line':None,'sha256':'a'*64}
    result={'ok':True,'data':data};args={'path':'workspace/settings.json','start_line':1,'max_lines':80}
    if case=='failed':result={'ok':False,'error':{'code':'failed','message':raw}}
    if case=='partial':data['next_line']=2
    if case=='wrong_path':data['path']='workspace/other.json'
    if case=='bad_sha':data['sha256']='invalid'
    if case=='truncated':data['lines'][0]['text']='{"blob":"'+'x'*1000+'"}'
    if case=='list_value':data['lines'][0]['text']='{"workers":[1,2]}'
    if case=='secret_key':data['lines'][0]['text']='{"monkey":2}' # conservative key rule
    receipts=[] if case=='assistant_only' else [('read_file',args,result)]
    _,memory=seed(manager,s,receipts=receipts,claim='workers 是 2')
    assert manager.knowledge.distill(memory['id'])['derived']==0


def test_rules_are_candidates_until_confirmed_and_cas_guarded(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s)
    row=manager.knowledge.propose(s['workspace_id'],proposal(memory))
    assert row['status']=='candidate' and not manager.knowledge.freeze(s,'项目评测')['entries']
    active=update(manager,row,'active')
    assert active['revision']==2 and active['confirmation_note']
    with pytest.raises(ValueError,match='revision'):update(manager,row,'revoked')
    assert manager.knowledge.freeze(s,'项目评测')['entries'][0]['id']==row['id']
    revoked=update(manager,active,'revoked')
    again=manager.knowledge.propose(s['workspace_id'],proposal(memory))
    assert again['status']=='revoked' and again['revision']==revoked['revision']


@pytest.mark.parametrize('case',['quote','scope','claim','source_hash','receipt_index'])
def test_rule_evidence_forgery_or_scope_rejected(manager,tmp_path,case):
    s=session(manager,tmp_path);_,memory=seed(manager,s);p=proposal(memory);scope=s['workspace_id']
    if case=='quote':p['evidence'][0]['quote']='nonexistent evidence'
    if case=='scope':scope=session(manager,tmp_path,'other')['workspace_id']
    if case=='claim':p['evidence'][0]['quote']=memory['source']['assistant_claim_not_verification']
    if case=='source_hash':p['evidence'][0]['source_sha256']='0'*64
    if case=='receipt_index':p['evidence'][0]['receipt_index']=5
    with pytest.raises(ValueError):manager.knowledge.propose(scope,p)


def test_conflicting_facts_are_withheld_until_explicit_resolution(manager,tmp_path):
    s=session(manager,tmp_path)
    _,a=seed(manager,s,{'workers':2});manager.knowledge.distill(a['id'])
    frozen=manager.knowledge.freeze(s,'workers settings')
    _,b=seed(manager,s,{'workers':4});manager.knowledge.distill(b['id'])
    rows=manager.knowledge.list(s['workspace_id'])
    assert len(rows)==2 and all(r['status']=='conflicted' for r in rows)
    current=manager.knowledge.freeze(s,'workers settings')
    assert not current['entries'] and all(r['reason']=='conflicted' for r in current['withheld'])
    chosen=next(r for r in rows if r['value']==4);update(manager,chosen,'active')
    assert manager.knowledge.freeze(s,'workers settings')['entries'][0]['value']==4
    assert frozen['entries'][0]['value']==2 # already frozen tasks never silently change


def test_source_revocation_and_expiry_withheld_without_changing_old_snapshot(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s,{'workers':2});manager.knowledge.distill(memory['id'])
    frozen=manager.knowledge.freeze(s,'workers')
    manager.project_memory.update(memory['id'],{'revision':1,'status':'revoked','note':'来源撤回'})
    new=manager.knowledge.freeze(s,'workers')
    assert not new['entries'] and new['withheld'][0]['reason']=='source_changed_or_revoked'
    assert validate_knowledge(frozen)['entries'][0]['value']==2


def test_expiry_and_unrelated_query_not_injected(manager,tmp_path,monkeypatch):
    s=session(manager,tmp_path);_,memory=seed(manager,s,{'workers':2});manager.knowledge.distill(memory['id'])
    row=manager.knowledge.list(s['workspace_id'])[0]
    until=time.time()+30;update(manager,row,'active',expires_at=until)
    import agentharness.semantic_knowledge as knowledge
    monkeypatch.setattr(knowledge.time,'time',lambda:until+1)
    assert manager.knowledge.freeze(s,'workers')['withheld'][0]['reason']=='expired'
    assert not manager.knowledge.freeze(s,'orchids photosynthesis')['entries']
    other=session(manager,tmp_path,'other')
    assert not manager.knowledge.freeze(other,'workers')['entries']


def test_resource_snapshot_hash_and_workspace_binding(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s);manager.knowledge.distill(memory['id'])
    frozen=view(manager,s);bad=copy.deepcopy(frozen);bad['knowledge']['entries'][0]['value']='changed'
    with pytest.raises(ValueError):validate_resources(bad)
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True)
    wrong=tmp_path/'wrong';wrong.mkdir()
    with pytest.raises(ValueError,match='workspace changed'):
        Runtime(ScriptedProvider([]),inputs,tmp_path/'run',task=chat_task(None),workspace=wrong,
                behavior={'mode':'general','instructions':frozen['index'],'learning_resources':frozen})


def report_for(path,sha,line=1,quote='Project: Example'):
    return {'summary':'项目入口已核对','claims':[{'text':'项目名是 Example','kind':'fact','evidence':[
        {'path':path,'line':line,'quote':quote,'sha256':sha}]}],'limitations':['未运行外部评测']}


def checker_setup(m,s,tmp_path):
    root=Path(s['workspace_path']);(root/'README.md').write_text('Project: Example\nNot read yet\n',encoding='utf-8')
    frozen=view(m,s,skills=True);w=tools(m,s,frozen,tmp_path)
    e=frozen['skills']['entries'][0];w.read_file(e['path'],1,80)
    read=w.read_file('workspace/README.md',1,1)
    report=report_for('workspace/README.md',read['sha256'])
    w.write_file('outputs/evidence-report.json',json.dumps(report,ensure_ascii=False))
    return w,report,e


def test_skill_output_checker_validates_real_citation_and_reports_limit(manager,tmp_path):
    s=session(manager,tmp_path);w,_,e=checker_setup(manager,s,tmp_path)
    result=w.execute('check_skill_output',json.dumps({'skill':e['id'],'path':'outputs/evidence-report.json'}))
    assert result['ok'] and result['data']['passed']
    assert result['data']['semantic_truth_verified'] is False
    assert result['data']['artifact_sha256']==hashlib.sha256(w.raw_text('outputs/evidence-report.json')).hexdigest()


@pytest.mark.parametrize('case',['quote','sha','unread_line','changed_source','missing_evidence','generated_evidence','bad_shape'])
def test_checker_rejects_bad_output_with_actionable_feedback(manager,tmp_path,case):
    s=session(manager,tmp_path);w,report,e=checker_setup(manager,s,tmp_path)
    ref=report['claims'][0]['evidence'][0]
    if case=='quote':ref['quote']='fabricated quote'
    if case=='sha':ref['sha256']='0'*64
    if case=='unread_line':ref.update(line=2,quote='Not read yet')
    if case=='changed_source':(Path(s['workspace_path'])/'README.md').write_text('changed',encoding='utf-8')
    if case=='missing_evidence':report['claims'][0]['evidence']=[]
    if case=='generated_evidence':ref['path']='outputs/evidence-report.json'
    if case=='bad_shape':report['unexpected']=True
    (w.outputs/'evidence-report.json').write_text(json.dumps(report),encoding='utf-8')
    result=w.check_skill_output(e['id'],'outputs/evidence-report.json')
    assert not result['passed'] and result['errors']


def test_checker_requires_loading_skill_and_optin_tool_isolation(manager,tmp_path):
    s=session(manager,tmp_path);frozen=view(manager,s,skills=True);w=tools(manager,s,frozen,tmp_path)
    with pytest.raises(ToolFailure,match='Read the skill'):w.check_skill_output('evidence-research','outputs/report.json')
    (tmp_path/'plain').mkdir()
    off=WorkspaceTools(manager.storage/'inputs',tmp_path/'plain',chat_task(None).policy,s['workspace_path'])
    assert 'check_skill_output' not in {v['function']['name'] for v in off.specs}
    assert not off.execute('check_skill_output',json.dumps({'skill':'evidence-research','path':'outputs/x.json'}))['ok']


async def run_turn(m,s,text,options):
    t=m.submit(s['id'],text,uuid.uuid4().hex,options=options)
    async with asyncio.timeout(30):
        while m.turn(t['id'])['state'] in {'QUEUED','RUNNING'}:await asyncio.sleep(.01)
    return m.turn(t['id'])


def test_runtime_skill_loading_error_feedback_then_repair_and_check(manager,tmp_path):
    s=session(manager,tmp_path);root=Path(s['workspace_path']);raw='Project: Example\n';(root/'README.md').write_bytes(raw.encode('utf-8'))
    e=manager.skills.freeze()['entries'][0];good=report_for('workspace/README.md',hashlib.sha256(raw.encode()).hexdigest())
    bad=copy.deepcopy(good);bad['claims'][0]['evidence'][0]['quote']='made up'
    provider=ScriptedProvider([
        tool_reply(call('skill','read_file',path=e['path'],start_line=1,max_lines=80)),
        tool_reply(call('source','read_file',path='workspace/README.md',start_line=1,max_lines=80)),
        tool_reply(call('bad','write_file',path='outputs/bad.json',content=json.dumps(bad))),
        tool_reply(call('check-bad','check_skill_output',skill=e['id'],path='outputs/bad.json')),
        tool_reply(call('good','write_file',path='outputs/good.json',content=json.dumps(good))),
        tool_reply(call('check-good','check_skill_output',skill=e['id'],path='outputs/good.json')),final('已根据程序反馈修正引用')])
    manager.factory=lambda *a:provider
    async def scenario():
        await manager.start()
        try:
            t=await run_turn(manager,s,'核对项目入口，形成证据化报告',{'skills':True,'memory':False})
            assert t['state']=='COMPLETED',t
            assert e['description'] in provider.requests[0][0]['content']
            assert '## 方法' not in provider.requests[0][0]['content']
            failures=[json.loads(m['content'])['data'] for m in provider.requests[4] if m.get('role')=='tool' and m.get('tool_call_id')=='check-bad']
            assert failures and failures[0]['passed'] is False
            cp=read_atomic_json(manager.path(t['id'])/'checkpoint.json')
            results=[json.loads(m['content']) for m in cp['messages'] if m.get('tool_call_id')=='check-good']
            assert results[0]['data']['passed'] is True
            assert e['path'] in cp['learning_resource_reads']['loaded']
        finally:await manager.close()
    asyncio.run(scenario())


def test_runtime_finished_task_distills_fact_and_next_session_reads_it(manager,tmp_path):
    s=session(manager,tmp_path);root=Path(s['workspace_path']);(root/'settings.json').write_text('{"workers":2}',encoding='utf-8')
    first_provider=ScriptedProvider([tool_reply(call('config','read_file',path='workspace/settings.json',start_line=1,max_lines=80)),final('已读取配置')])
    manager.factory=lambda *a:first_provider
    async def scenario():
        await manager.start()
        try:
            a=await run_turn(manager,s,'读取 settings.json 的 workers 配置',{'knowledge':True,'memory':False})
            assert a['state']=='COMPLETED',a
            rows=manager.knowledge.list(s['workspace_id']);assert len(rows)==1
            assert read_atomic_json(manager.path(a['id'])/'knowledge-result.json')['derived']['derived']==1
            b=manager.create_session(s['workspace_id']);path=KNOWLEDGE_PREFIX+rows[0]['id']+'.json'
            p=ScriptedProvider([tool_reply(call('knowledge','read_file',path=path,start_line=1,max_lines=80)),final('历史配置为2，当前状态需重读')]);manager.factory=lambda *a:p
            second=await run_turn(manager,b,'settings.json workers 历史知识',{'knowledge':True,'memory':False})
            assert second['state']=='COMPLETED',second
            assert '结构化语义知识' in p.requests[0][0]['content']
            assert rows[0]['evidence'][0]['source_sha256'] in str(p.requests[1])
            assert manager.memory.list()==[]
        finally:await manager.close()
    asyncio.run(scenario())


def test_candidates_artifact_only_accepts_frozen_sources(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s)
    t=manager.submit(s['id'],'settings.json 项目评测',uuid.uuid4().hex,options={'knowledge':True})
    folder=manager.path(t['id'])/'artifacts';folder.mkdir(parents=True)
    (folder/'knowledge-candidates.json').write_text(json.dumps([proposal(memory)]),encoding='utf-8')
    result=manager.knowledge.import_candidates(t)
    assert result['imported']==1
    assert manager.knowledge.get(result['ids'][0])['status']=='candidate'
    # A real source from the same project but not granted to this task is rejected.
    _,new=seed(manager,s,{'workers':5});p=proposal(new,'别的建议')
    (folder/'knowledge-candidates.json').write_text(json.dumps([p]),encoding='utf-8')
    with pytest.raises(ValueError,match='not granted'):manager.knowledge.import_candidates(t)


def test_http_discovery_distillation_confirmation_and_origin_guard(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s)
    client=TestClient(create_app(manager,port=8766),base_url='http://127.0.0.1:8766')
    h={'X-AgentHarness':'local','Content-Type':'application/json'}
    assert client.get('/api/skills').status_code==403
    client.get('/')
    assert client.get('/api/skills').json()['entries'][0]['id']=='evidence-research'
    assert client.post('/api/knowledge/distill',headers=h,json={'memory_id':memory['id']}).json()['derived']==2
    assert len(client.get('/api/knowledge',params={'workspace_id':s['workspace_id']}).json()['entries'])==2
    row=client.post('/api/knowledge/proposals',headers=h,json={'workspace_id':s['workspace_id'],'proposal':proposal(memory)}).json()
    result=client.post('/api/knowledge/'+row['id'],headers=h,json={'revision':row['revision'],'status':'active','note':'已核对适用范围和来源','expires_at':None})
    assert result.status_code==200 and result.json()['status']=='active'
    assert client.post('/api/knowledge/'+row['id'],headers=h,json={'revision':row['revision'],'status':'revoked','note':'过期','expires_at':None}).status_code==400
    client.close()

def test_same_fact_new_source_refreshes_support_without_duplicate(manager,tmp_path):
    s=session(manager,tmp_path);_,a=seed(manager,s,{'workers':2});manager.knowledge.distill(a['id'])
    original=manager.knowledge.list(s['workspace_id'])[0]
    _,b=seed(manager,s,{'workers':2});manager.knowledge.distill(b['id'])
    refreshed=manager.knowledge.list(s['workspace_id'])[0]
    assert refreshed['id']==original['id'] and refreshed['revision']==2
    assert refreshed['evidence'][0]['memory_id']==b['id']
    manager.project_memory.update(a['id'],{'revision':1,'status':'revoked','note':'旧来源撤回'})
    assert manager.knowledge.freeze(s,'workers')['entries'][0]['value']==2


def test_declared_file_hash_must_match_complete_json_lines(manager,tmp_path):
    s=session(manager,tmp_path)
    data={'path':'workspace/settings.json','lines':[{'line':1,'text':'{"workers":2}'}],'total_lines':1,'next_line':None,'sha256':'a'*64}
    _,memory=seed(manager,s,receipts=[('read_file',{'path':'workspace/settings.json'}, {'ok':True,'data':data})])
    assert not manager.knowledge.distill(memory['id'])['entries']


def test_restart_preserves_knowledge_and_revision_history(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s);manager.knowledge.distill(memory['id'])
    other=ChatManager(manager.storage,learning_resources_enabled=True)
    try:
        assert len(other.knowledge.list(s['workspace_id']))==2
        assert len(other.store.rows('SELECT * FROM semantic_knowledge_revisions'))==2
    finally:other.store.close()


def test_checkpoint_restores_loaded_skill_and_read_lines_without_registry_reloading(manager,tmp_path):
    from agentharness.control import RunPaused
    s=session(manager,tmp_path);root=Path(s['workspace_path']);raw=b'Project: Example\n';(root/'README.md').write_bytes(raw)
    frozen=view(manager,s,skills=True);e=frozen['skills']['entries'][0]
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True);run=tmp_path/'resume-run'
    def pause(event):
        if event['type']=='tool_result' and event.get('tool')=='read_file' and event.get('call_id')=='source':raise RunPaused()
    provider=ScriptedProvider([tool_reply(call('skill','read_file',path=e['path'],start_line=1,max_lines=80)),
                               tool_reply(call('source','read_file',path='workspace/README.md',start_line=1,max_lines=80))])
    behavior={'mode':'general','instructions':frozen['index'],'learning_resources':frozen}
    first=asyncio.run(Runtime(provider,inputs,run,Limits(max_steps=12,max_model_calls=12),live=False,task=chat_task(None),
                             workspace=root,behavior=behavior,on_event=pause).run())
    assert first['state']=='PAUSED',first
    report=report_for('workspace/README.md',hashlib.sha256(raw).hexdigest())
    follow=ScriptedProvider([tool_reply(call('report','write_file',path='outputs/report.json',content=json.dumps(report))),
                            tool_reply(call('check','check_skill_output',skill=e['id'],path='outputs/report.json')),final('done')])
    result=asyncio.run(Runtime.from_checkpoint(follow,run).run())
    assert result['state']=='COMPLETED',result
    checkpoint=read_atomic_json(run/'checkpoint.json')
    data=next(json.loads(m['content'])['data'] for m in checkpoint['messages'] if m.get('tool_call_id')=='check')
    assert data['passed'] and checkpoint['calls']==5


def test_auxiliary_knowledge_error_visible_without_faking_task_failure(manager,tmp_path,monkeypatch):
    s=session(manager,tmp_path)
    def broken(*args):raise OSError('injected write failure')
    monkeypatch.setattr(manager.knowledge,'distill',broken)
    async def scenario():
        await manager.start()
        try:
            turn=await run_turn(manager,s,'配置读取',{'knowledge':True})
            assert turn['state']=='COMPLETED'
            detail=manager.detail(s['id'])['turns'][-1]
            assert detail['knowledge_error']['code']=='knowledge_capture_failed'
            assert detail['knowledge_result'] is None
        finally:await manager.close()
    asyncio.run(scenario())

def test_partial_skill_read_is_not_complete_loading(manager,tmp_path):
    s=session(manager,tmp_path);frozen=view(manager,s,skills=True);w=tools(manager,s,frozen,tmp_path)
    e=frozen['skills']['entries'][0];first=w.read_file(e['path'],1,2)
    assert first['learning_resource']['complete'] is False and e['path'] not in w.loaded_learning_resources
    with pytest.raises(ToolFailure,match='Read the skill'):w.check_skill_output(e['id'],'outputs/report.json')
    w.read_file(e['path'],3,80)
    assert e['path'] in w.loaded_learning_resources


def test_frozen_skill_does_not_read_mutable_registry_again(manager,tmp_path):
    root=tmp_path/'registry';folder=root/'test';folder.mkdir(parents=True)
    source=folder/'SKILL.md';source.write_text('---\nname: test\ndescription: Test only\n---\nOriginal method',encoding='utf-8')
    manager.skills=SkillRegistry(root);s=session(manager,tmp_path);frozen=view(manager,s,skills=True)
    source.write_text('---\nname: test\ndescription: Test only\n---\nChanged method',encoding='utf-8')
    w=tools(manager,s,frozen,tmp_path);entry=frozen['skills']['entries'][0]
    text=w.raw_text(entry['path']).decode('utf-8')
    assert 'Original method' in text and 'Changed method' not in text
    assert manager.skills.freeze()['entries'][0]['version']!=entry['version']


def test_current_task_can_generalize_knowledge_but_only_as_candidate(manager,tmp_path):
    s=session(manager,tmp_path);(Path(s['workspace_path'])/'settings.json').write_bytes(b'{"workers":2}')
    p={'subject':'项目执行','predicate':'并发配置参考','value':'执行前先读取 workers 而不是猜测并发数',
       'conditions':['仅此项目','启动并发任务之前'], 'evidence':[{'tool_call_id':'config-read','quote':'workers'}]}
    provider=ScriptedProvider([
        tool_reply(call('config-read','read_file',path='workspace/settings.json',start_line=1,max_lines=80)),
        tool_reply(call('proposal','write_file',path='outputs/knowledge-candidates.json',content=json.dumps([p],ensure_ascii=False))),final('已提出可复用候选')])
    manager.factory=lambda *a:provider
    async def scenario():
        await manager.start()
        try:
            t=await run_turn(manager,s,'读取 settings.json workers 并归纳执行方法',{'knowledge':True,'skills':True,'memory':False})
            assert t['state']=='COMPLETED',t
            assert not (manager.path(t['id'])/'knowledge-error.json').exists()
            result=read_atomic_json(manager.path(t['id'])/'knowledge-result.json')
            assert result['derived']['derived']==1 and result['proposals']['imported']==1
            rows=manager.knowledge.list(s['workspace_id'])
            candidate=next(r for r in rows if r['kind']=='rule')
            assert candidate['status']=='candidate'
            memory=manager.project_memory.get(candidate['evidence'][0]['memory_id'])
            assert memory['source_turn']==t['id']
            assert memory['source_sha256']==candidate['evidence'][0]['source_sha256']
            assert len(provider.requests)==3 # no hidden reflection/model call
        finally:await manager.close()
    asyncio.run(scenario())


def test_current_task_unavailable_call_id_cannot_become_rule(manager,tmp_path):
    s=session(manager,tmp_path);turn,memory=seed(manager,s)
    path=manager.path(turn['id'])/'artifacts';path.mkdir()
    p=proposal(memory);p['evidence']=[{'tool_call_id':'invented-call','quote':'workers'}]
    (path/'knowledge-candidates.json').write_text(json.dumps([p]),encoding='utf-8')
    with pytest.raises(ValueError,match='omitted or unknown'):manager.knowledge.import_candidates(turn,memory)


def test_no_automatic_semantic_promotion_from_many_repeated_proposals(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s)
    for _ in range(6):row=manager.knowledge.propose(s['workspace_id'],proposal(memory))
    assert row['status']=='candidate' and row['revision']==1
    assert not manager.knowledge.freeze(s,'项目评测')['entries']

def test_new_conflicting_observation_invalidates_a_previously_resolved_fact(manager,tmp_path):
    s=session(manager,tmp_path)
    _,a=seed(manager,s,{'workers':2});manager.knowledge.distill(a['id'])
    _,b=seed(manager,s,{'workers':4});manager.knowledge.distill(b['id'])
    chosen=next(r for r in manager.knowledge.list(s['workspace_id']) if r['value']==4)
    update(manager,chosen,'active')
    assert manager.knowledge.freeze(s,'workers')['entries'][0]['value']==4
    _,c=seed(manager,s,{'workers':2});manager.knowledge.distill(c['id'])
    assert not manager.knowledge.freeze(s,'workers')['entries']
    assert all(r['status']=='conflicted' for r in manager.knowledge.list(s['workspace_id']))


def test_duplicate_json_keys_do_not_become_knowledge(manager,tmp_path):
    s=session(manager,tmp_path);raw='{"workers":2,"workers":4}'
    data={'path':'workspace/settings.json','lines':[{'line':1,'text':raw}],'total_lines':1,'next_line':None,'sha256':hashlib.sha256(raw.encode()).hexdigest()}
    _,memory=seed(manager,s,receipts=[('read_file',{'path':'workspace/settings.json'}, {'ok':True,'data':data})])
    assert manager.knowledge.distill(memory['id'])['derived']==0

def test_cli_can_enable_resources_in_explicit_isolated_storage(tmp_path,monkeypatch):
    from agentharness.cli import main
    import agentharness.chat_web as web
    captured={}
    def serve(*args,**kwargs):captured.update(kwargs);return 0
    monkeypatch.setattr(web,'serve',serve)
    storage=str(tmp_path/'isolated')
    assert main(['web','--port','8766','--storage',storage,'--learning-resources'])==0
    assert captured['storage']==storage and captured['learning_resources_enabled'] is True


def test_bounded_read_cache_does_not_leave_invalid_loaded_checkpoint(manager,tmp_path):
    s=session(manager,tmp_path);frozen=view(manager,s,skills=True);w=tools(manager,s,frozen,tmp_path)
    entry=frozen['skills']['entries'][0];w.read_file(entry['path'],1,80)
    for n in range(65):
        name=f'f{n}.txt';(Path(s['workspace_path'])/name).write_text('test',encoding='utf-8');w.read_file('workspace/'+name,1,1)
    assert len(w.learning_read_lines)==64
    assert entry['path'] not in w.loaded_learning_resources
    w.read_file(entry['path'],1,80)
    assert entry['path'] in w.loaded_learning_resources

def test_knowledge_schema_boilerplate_is_not_relevance(manager,tmp_path):
    s=session(manager,tmp_path);_,memory=seed(manager,s);manager.knowledge.distill(memory['id'])
    assert not manager.knowledge.freeze(s,'workspace json memory knowledge 语义知识')['entries']
    assert manager.knowledge.freeze(s,'workers settings')['entries']

def test_first_knowledge_task_exposes_proposal_protocol_without_extra_skill(manager,tmp_path):
    s=session(manager,tmp_path)
    turn=manager.submit(s['id'],'检查当前项目',uuid.uuid4().hex,options={'knowledge':True,'memory':False})
    frozen=json.loads(turn['preferences'])['behavior']
    assert not frozen['learning_resources']['knowledge']['entries']
    assert frozen['learning_resources']['skills'] is None
    assert 'outputs/knowledge-candidates.json' in frozen['instructions']
    assert 'tool_call_id' in frozen['instructions'] and '只登记规则候选' in frozen['instructions']
