"""Bounded work versions and operator-frozen unittest acceptance, not Git or model judging.

Only text-only work copies are supported. Verifier side effects stay in an isolated
copy, never the active work or original workspace. Restores preserve displaced work.
"""
import hashlib
import json
import re
from pathlib import Path
import uuid
from .tools import check_no_links, ToolFailure
from .persistence import atomic_json, read_atomic_json
from .workcopy import scan
from .execution_contract import CommandExecutor

SCOPE='宿主冻结测试、隔离副本 unittest；零测试不通过。只验证这些用例，不代表通用业务或安全正确性'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def tree(tools):
    if tools.work_root is None:
        raise ToolFailure('verification_unavailable','需要已有的会话 work 工作副本')
    try:data,raws=scan(tools.work_root,tools,keep_bytes=True)
    except ValueError:raise ToolFailure('verification_unavailable','工作副本链接、大小、编码或条目边界不满足版本验证要求；未建立不完整版本') from None
    if data['skipped']:
        raise ToolFailure('verification_unavailable','本轮版本检查只支持完整的有界 UTF-8 文本工作副本；存在被排除或非文本条目，未忽略后继续')
    manifest={r['path']:r['sha256'] for r in data['files']}
    return manifest,raws


class WorkVersions:
    def __init__(self,run_dir):
        self.root=check_no_links(Path(run_dir)/'verification')
        self.root.mkdir(exist_ok=True)
        self.versions=self.root/'versions';check_no_links(self.versions);self.versions.mkdir(exist_ok=True)

    def save(self,manifest,raws):
        identity=digest(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode())
        target=check_no_links(self.versions/identity)
        if target.exists():
            old,old_raw=self.read(identity)
            if old!=manifest or old_raw!=raws:raise ToolFailure('context_changed','工作版本不一致')
            return identity
        staged=check_no_links(self.versions/('staged-'+uuid.uuid4().hex))
        staged.mkdir()
        for rel,sha in manifest.items():
            raw=raws[rel]
            if digest(raw)!=sha:raise ToolFailure('context_changed','快照内容与哈希不一致')
            path=staged/'files'/rel;check_no_links(path);path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as stream:stream.write(raw)
        atomic_json(staged/'manifest.json',manifest)
        staged.rename(target)
        return identity

    def read(self,identity):
        import re
        if not isinstance(identity,str) or not re.fullmatch('[0-9a-f]{64}',identity):raise ValueError('Invalid version ID')
        folder=check_no_links(self.versions/identity)
        manifest=read_atomic_json(folder/'manifest.json')
        if (not isinstance(manifest,dict) or len(manifest)>200 or
                digest(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode())!=identity):
            raise ToolFailure('context_changed','版本清单损坏')
        raws={};size=0
        from .agenttools import valid_segments
        for rel,sha in manifest.items():
            valid_segments('work/'+rel,'work/')
            path=check_no_links(folder/'files'/rel)
            if path.stat().st_size>262144:raise ToolFailure('input_limit','版本单文件超限')
            raw=path.read_bytes();size+=len(raw)
            if size>8*1024*1024 or digest(raw)!=sha:raise ToolFailure('context_changed','版本文件改变或超限')
            raws[rel]=raw
        return manifest,raws

    def capture(self,tools):
        return self.save(*tree(tools))

    def freeze(self,tools,spec):
        identity=self.capture(tools)
        manifest,_=self.read(identity)
        prefix=spec['test_dir']+'/'
        tests=[p for p in manifest if p.startswith(prefix) and Path(p).name.startswith('test') and p.endswith('.py')]
        if not tests:raise ToolFailure('verification_unavailable','指定测试目录没有 test*.py；不能把零测试当作通过')
        if any(p.split('/')[0].startswith('.ah-') for p in manifest):raise ToolFailure('path_denied','工作副本占用了保留验证器路径')
        return identity

    async def verify(self,tools,spec,baseline,execution: CommandExecutor | None,control,remaining,attempt):
        if not execution or not execution.ready:raise ToolFailure('isolation_unavailable','独立验收需要已验证的隔离执行后端，无宿主回退')
        control.raise_if_requested()
        before,raws=tree(tools);original,frozen=self.read(baseline)
        prefix=spec['test_dir']+'/'
        old_tests={p:h for p,h in original.items() if p.startswith(prefix)}
        current_tests={p:h for p,h in before.items() if p.startswith(prefix)}
        # Replacing/deleting tests does not change the oracle. Extra tests under the
        # protected directory are also rejected, not silently accepted as validation.
        if old_tests!=current_tests:
            return {'passed':False,'status':'FAIL','errors':['冻结测试目录被修改、删除或新增；恢复原测试，不能更换验收标准'],
                    'checks':[{'name':'冻结测试未改变','status':'FAIL'}],'scope':SCOPE,'spec':spec}
        # Bind the receipt and the isolated copy to the same bytes.
        candidate=self.save(before,raws)
        folder=check_no_links(self.root/('attempt-'+str(attempt)+'-'+uuid.uuid4().hex[:8]));folder.mkdir()
        copy=folder/'work';copy.mkdir()
        for rel,raw in raws.items():
            path=copy/rel;check_no_links(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        # Deterministic runner, not arbitrary user/model-supplied shell. It explicitly
        # counts test cases and reports the count alongside the real command exit.
        runner='''import json,os,sys,unittest
sys.path.insert(0,os.getcwd())
try:
 suite=unittest.defaultTestLoader.discover(TEST_DIR,pattern='test*.py',top_level_dir=TEST_DIR)
 count=suite.countTestCases()
 result=unittest.TextTestRunner(verbosity=2).run(suite)
 passed=count>0 and result.testsRun>len(result.skipped) and result.wasSuccessful()
 print('AH_ACCEPTANCE_RESULT='+json.dumps({'tests':result.testsRun,'skipped':len(result.skipped),'passed':passed,'errors':len(result.errors),'failures':len(result.failures)}),flush=True)
 raise SystemExit(0 if passed else 1)
except Exception as exc:
 print('AH_ACCEPTANCE_RESULT='+json.dumps({'tests':0,'passed':False,'error_type':type(exc).__name__}),flush=True)
 raise SystemExit(1)
'''
        runner='TEST_DIR='+repr(spec['test_dir'])+'\n'+runner
        (copy/'.ah-verify-runner.py').write_text(runner,encoding='utf8')
        if remaining<=0:raise ToolFailure('tool_timeout','没有剩余验收时间')
        try:
            # Combine unittest stderr and the receipt stdout before Docker transports them.
            result=await control.wait(lambda:execution.run('python -I .ah-verify-runner.py 2>&1',copy,min(60,remaining)),min(65,remaining))
        except (TimeoutError,ToolFailure) as exc:
            if getattr(execution,'last_cleanup_confirmed',None) is not True:
                execution.ready=False
                raise ToolFailure('sandbox_cleanup_failed','验收容器清理未确认；不再执行修复命令') from None
            if isinstance(exc,ToolFailure) and exc.code!='tool_timeout':raise
            result={'exit_code':None,'output':'验收超时；隔离容器已清理，可检查后在原预算内修复','truncated':False}
        if getattr(execution,'last_cleanup_confirmed',None) is not True:
            execution.ready=False
            raise ToolFailure('sandbox_cleanup_failed','验收容器清理未确认')
        control.raise_if_requested()
        after,_=tree(tools)
        if after!=before:raise ToolFailure('stale_file','验收期间真实 work 已改变，不能提交旧版本')
        output=result.get('output','');parsed=None
        for line in output.splitlines():
            if line.startswith('AH_ACCEPTANCE_RESULT='):
                try:parsed=json.loads(line.split('=',1)[1])
                except (ValueError,TypeError):parsed=None
        passed=(result.get('exit_code')==0 and not result.get('truncated') and isinstance(parsed,dict)
                and type(parsed.get('tests')) is int and parsed['tests']>0 and parsed.get('passed') is True)
        record={'passed':passed,'status':'PASS' if passed else 'FAIL','checks':[{'name':'冻结 Python unittest（至少 1 个）','status':'PASS' if passed else 'FAIL'}],
                'errors':[] if passed else ['独立验收未通过；参考真实输出修复，不得删改冻结测试'],
                'scope':SCOPE,'spec':spec,'exit_code':result.get('exit_code'),'tests':parsed.get('tests',0) if isinstance(parsed,dict) else 0,
                'output':output[:12000],'output_truncated':bool(result.get('truncated')) or len(output)>12000,
                'candidate_version':candidate,'baseline_version':baseline,'attempt':attempt}
        atomic_json(folder/'result.json',record)
        return record


def restore_preview(manager,key,version):
    if not isinstance(version,str) or not re.fullmatch('[0-9a-f]{64}',version):raise ValueError('Invalid version ID')
    turn=manager.turn(key)
    from .workcopy import require_idle
    session=require_idle(manager,turn['session_id'])
    if manager.processes and any(p['state'] in {'running','starting','stopping','unknown_after_restart','cleanup_failed'} for p in manager.processes.list(turn['session_id'])):
        raise ValueError('请先停止本会话的后台进程，再恢复版本')
    cp=read_atomic_json(manager.path(key)/'checkpoint.json');gate=cp.get('delivery_state',{})
    if version not in {gate.get('baseline_version'),gate.get('verified_version')}:raise ValueError('只能选择本轮起点或验收通过的版本')
    from .workspace import WorkspaceTools
    from .tasks import get_task
    tools=WorkspaceTools(manager.storage/'inputs',manager.storage/'preview',get_task('chat').policy,session['workspace_path'],work_root=manager.work_root(turn['session_id']))
    store=WorkVersions(manager.path(key));store.read(version)
    current,raws=tree(tools);identity=store.save(current,raws)
    journal=store.root/'restore-journal.json'
    if journal.exists() and read_atomic_json(journal).get('state')!='completed':raise ValueError('上次版本恢复未完成，保留所有目录，请人工检查恢复日志')
    return store,tools,{'version':version,'expected_current':identity,'scope':'仅恢复会话 work；当前工作副本保留为 displaced 备份，不修改原项目或历史产物'}


def restore_version(manager,key,version,expected_current):
    if not isinstance(expected_current,str) or not re.fullmatch('[0-9a-f]{64}',expected_current):raise ValueError('Invalid expected work hash')
    store,tools,preview=restore_preview(manager,key,version)
    if preview['expected_current']!=expected_current:raise ValueError('预览后 work 已改变；请重新预览，未覆盖新修改')
    return publish_restore(manager,store,tools,preview,expected_current)


def publish_restore(manager,store,tools,preview,expected_current):
    """Shared staged restore; callers validate authorization, idleness and version."""
    if not isinstance(expected_current,str) or not re.fullmatch('[0-9a-f]{64}',expected_current):raise ValueError('Invalid expected work hash')
    _,raws=store.read(preview['version'])
    root=Path(tools.work_root).resolve();parent=(manager.storage/'work').resolve()
    if root.parent!=parent or not root.is_relative_to(parent):raise ValueError('恢复目标不在当前存储的会话 work 内')
    tag=uuid.uuid4().hex;staged=store.root/('restore-'+tag);staged.mkdir()
    for rel,raw in raws.items():
        path=staged/rel;check_no_links(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
    # Verify CAS immediately before rename. No recursive deletion, and the displaced
    # work remains intact outside the model capability tree after a successful swap.
    current,_=tree(tools)
    if digest(json.dumps(current,sort_keys=True,ensure_ascii=False).encode())!=expected_current:
        raise ValueError('恢复准备期间 work 改变，未覆盖')
    displaced=store.root/('displaced-'+tag)
    record={**preview,'state':'prepared','work':str(root),'staged':str(staged.resolve()),'displaced':str(displaced.resolve())}
    atomic_json(store.root/'restore-journal.json',record)
    check_no_links(root);check_no_links(displaced);check_no_links(staged)
    root.rename(displaced)
    try:staged.rename(root)
    except OSError:
        displaced.rename(root)
        atomic_json(store.root/'restore-journal.json',{**record,'state':'completed','restored':False})
        raise ValueError('恢复发布失败，原工作副本已放回') from None
    atomic_json(store.root/'restore-journal.json',{**record,'state':'completed','restored':True})
    manager.changed()
    return {**preview,'restored':True,'displaced_preserved':True}
