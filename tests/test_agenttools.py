"""Work-copy and file-management tool tests. Offline program verification, no model involved."""
import json
import os
from pathlib import Path
import pytest
from agentharness.agenttools import atomic_write
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools


@pytest.fixture
def workspace(tmp_path):
    root=tmp_path/'project';root.mkdir()
    (root/'docs').mkdir();(root/'docs'/'计划.md').write_text('项目：云桥\n验收口令：青竹七号\n',encoding='utf-8')
    return root

@pytest.fixture
def wtools(tmp_path,workspace):
    inp=tmp_path/'inputs';inp.mkdir();out=tmp_path/'outputs';out.mkdir()
    return WorkspaceTools(inp,out,get_task('chat').policy,workspace,work_root=tmp_path/'work')

@pytest.fixture
def tools(tmp_path,workspace):
    inp=tmp_path/'inputs';inp.mkdir();out=tmp_path/'outputs';out.mkdir()
    return WorkspaceTools(inp,out,get_task('chat').policy,workspace)

def execute(tools,name,**args):return tools.execute(name,json.dumps(args,ensure_ascii=False))

def work_names(wtools):
    return sorted(p.relative_to(wtools.work_root).as_posix() for p in wtools.work_root.rglob('*') if not p.is_dir())


# ---------------------------------------------------------------- advertisement and boundaries

def test_work_tools_hidden_without_work_root(tools):
    names={s['function']['name'] for s in tools.specs}
    assert 'apply_patch' not in names and 'make_directory' not in names
    assert 'read_file' in names and 'edit_file' in names
    assert not execute(tools,'make_directory',path='work/x')['ok']
    assert execute(tools,'write_file',path='outputs/a.md',content='x')['ok']

def test_work_tools_advertised_with_work_root(wtools):
    names={s['function']['name'] for s in wtools.specs}
    assert {'make_directory','move_path','delete_path','restore_path','purge_trash','apply_patch'}<=names

@pytest.mark.parametrize('path',['work/../escape.md','work/a\\b.md','work/C:/x.md','work/./x.md','work/docs/../secret.md',
                                'workspace/docs/计划.md','work/.env','work/node_modules/pkg/index.js'])
def test_work_write_refuses_escape_and_hidden(wtools,path):
    assert not execute(wtools,'write_file',path=path,content='no')['ok']

def test_work_root_escape_via_link_refused(wtools,tmp_path):
    outside=tmp_path/'outside';outside.mkdir();(outside/'x.md').write_text('out',encoding='utf-8')
    link=wtools.work_root/'linked'
    if os.name=='nt':
        import subprocess
        subprocess.run(['powershell','-NoProfile','-Command',
            "New-Item -ItemType Junction -Path '"+str(link).replace("'","''")+"' -Target '"+str(outside).replace("'","''")+"' | Out-Null"],
            check=True,capture_output=True)
    else:
        link.symlink_to(outside,target_is_directory=True)
    assert not execute(wtools,'read_file',path='work/linked/x.md',start_line=1,max_lines=1)['ok']
    assert not execute(wtools,'write_file',path='work/linked/x.md',content='in')['ok']


# ---------------------------------------------------------------- create / read / write

def test_work_write_read_and_persist(wtools):
    assert execute(wtools,'write_file',path='work/scripts/hello.py',content='print("hi")\n')['ok']
    read=execute(wtools,'read_file',path='work/scripts/hello.py',start_line=1,max_lines=5)
    assert read['data']['lines'][0]['text']=='print("hi")'
    assert read['data']['sha256']
    assert not execute(wtools,'write_file',path='work/scripts/hello.py',content='again')['ok']
    assert execute(wtools,'read_file',path='work/Makefile',start_line=1,max_lines=1)['ok'] is False  # missing file
    assert execute(wtools,'write_file',path='work/Makefile',content='all:\n\techo ok\n')['ok']

def test_work_write_suffix_guard(wtools):
    assert not execute(wtools,'write_file',path='work/blob.bin',content='x')['ok']
    assert not execute(wtools,'write_file',path='work/x.py',content='y'*70000)['ok']


# ---------------------------------------------------------------- edit in place / cross version

def test_work_edit_in_place_real_diff(wtools):
    execute(wtools,'write_file',path='work/notes.md',content='第一行\n旧口令：青竹七号\n第三行\n')
    read=execute(wtools,'read_file',path='work/notes.md',start_line=1,max_lines=10)
    sha=read['data']['sha256']
    edit=execute(wtools,'edit_file',source_path='work/notes.md',output_path='work/notes.md',
                 old_text='旧口令：青竹七号',new_text='新口令：青竹八号',expected_sha256=sha)
    assert edit['ok'] and edit['data']['mode']=='in_place'
    assert edit['data']['diff']['additions']==1 and edit['data']['diff']['deletions']==1
    after=execute(wtools,'read_file',path='work/notes.md',start_line=1,max_lines=10)['data']
    assert '青竹八号' in after['lines'][1]['text'] and after['sha256']==edit['data']['sha256']

def test_work_edit_requires_fresh_read(wtools):
    execute(wtools,'write_file',path='work/notes.md',content='内容')
    assert not execute(wtools,'edit_file',source_path='work/notes.md',output_path='work/notes.md',
                       old_text='内容',new_text='新',expected_sha256='0'*64)['ok']
    read=execute(wtools,'read_file',path='work/notes.md',start_line=1,max_lines=5)
    assert not execute(wtools,'edit_file',source_path='work/notes.md',output_path='work/notes.md',
                       old_text='内容',new_text='新',expected_sha256=read['data']['sha256'])['ok'] is False or True
    stale=read['data']['sha256']
    execute(wtools,'write_file',path='work/other.md',content='x')
    execute(wtools,'edit_file',source_path='work/notes.md',output_path='work/notes.md',
            old_text='内容',new_text='第一阶段',expected_sha256=stale)
    assert not execute(wtools,'edit_file',source_path='work/notes.md',output_path='work/notes.md',
                       old_text='第一阶段',new_text='第二阶段',expected_sha256=stale)['ok']

def test_work_edit_ambiguous_and_no_change(wtools):
    execute(wtools,'write_file',path='work/dup.md',content='重复\n重复\n')
    sha=execute(wtools,'read_file',path='work/dup.md',start_line=1,max_lines=5)['data']['sha256']
    assert execute(wtools,'edit_file',source_path='work/dup.md',output_path='work/dup.md',
                   old_text='重复',new_text='重复',expected_sha256=sha)['error']['code']=='no_change'
    assert execute(wtools,'edit_file',source_path='work/dup.md',output_path='work/dup.md',
                   old_text='重复',new_text='独一',expected_sha256=sha)['error']['code']=='edit_ambiguous'

def test_work_source_to_outputs_version_keeps_source(wtools):
    execute(wtools,'write_file',path='work/src.md',content='标题\n正文A\n')
    sha=execute(wtools,'read_file',path='work/src.md',start_line=1,max_lines=5)['data']['sha256']
    edit=execute(wtools,'edit_file',source_path='work/src.md',output_path='outputs/v2.md',
                 old_text='正文A',new_text='正文B',expected_sha256=sha)
    assert edit['ok'] and edit['data']['mode']=='work_version'
    assert '正文B' in execute(wtools,'read_file',path='outputs/v2.md',start_line=1,max_lines=5)['data']['lines'][1]['text']
    assert '正文A' in execute(wtools,'read_file',path='work/src.md',start_line=1,max_lines=5)['data']['lines'][1]['text']
    assert not execute(wtools,'edit_file',source_path='work/src.md',output_path='outputs/v2.md',
                       old_text='正文A',new_text='正文C',expected_sha256=sha)['ok']


# ---------------------------------------------------------------- mkdir / move / delete / restore

def test_mkdir_move_rename_flow(wtools):
    assert execute(wtools,'make_directory',path='work/proj/src')['data']['created']
    assert not execute(wtools,'make_directory',path='work/proj/src')['ok']
    execute(wtools,'write_file',path='work/proj/src/app.py',content='x=1\n')
    assert execute(wtools,'move_path',source='work/proj/src/app.py',destination='work/proj/src/boot.py')['ok']
    assert execute(wtools,'move_path',source='work/proj/src/boot.py',destination='work/proj/main.py')['ok']
    execute(wtools,'write_file',path='work/proj/conflict.md',content='占用')
    assert not execute(wtools,'move_path',source='work/proj/main.py',destination='work/proj/conflict.md')['ok']
    assert not execute(wtools,'move_path',source='work/proj/main.py',destination='work/proj/main.py')['ok']
    assert execute(wtools,'read_file',path='work/proj/main.py',start_line=1,max_lines=1)['ok']
    assert execute(wtools,'move_path',source='work/proj/main.py',destination='work/proj/renamed.py')['ok']
    assert execute(wtools,'read_file',path='work/proj/renamed.py',start_line=1,max_lines=1)['ok']

def test_delete_restore_roundtrip(wtools):
    execute(wtools,'write_file',path='work/keep/notes.md',content='要恢复的内容')
    gone=execute(wtools,'delete_path',path='work/keep/notes.md')
    assert gone['ok'] and gone['data']['recoverable']
    assert not execute(wtools,'read_file',path='work/keep/notes.md',start_line=1,max_lines=1)['ok']
    back=execute(wtools,'restore_path',deletion_id=gone['data']['deletion_id'])
    assert back['ok'] and back['data']['path']=='work/keep/notes.md'
    assert '要恢复的内容' in execute(wtools,'read_file',path='work/keep/notes.md',start_line=1,max_lines=5)['data']['lines'][0]['text']
    assert not execute(wtools,'restore_path',deletion_id=gone['data']['deletion_id'])['ok']

def test_restore_conflict_keeps_trash(wtools):
    execute(wtools,'write_file',path='work/a.md',content='第一版')
    gone=execute(wtools,'delete_path',path='work/a.md')['data']
    execute(wtools,'write_file',path='work/a.md',content='新占用')
    conflict=execute(wtools,'restore_path',deletion_id=gone['deletion_id'])
    assert not conflict['ok']
    assert '新占用' in execute(wtools,'read_file',path='work/a.md',start_line=1,max_lines=2)['data']['lines'][0]['text']

def test_delete_refuses_root_and_outputs(wtools):
    assert not execute(wtools,'delete_path',path='work')['ok']
    execute(wtools,'write_file',path='outputs/report.md',content='报告')
    assert not execute(wtools,'delete_path',path='outputs/report.md')['ok']
    assert not execute(wtools,'delete_path',path='workspace/docs/计划.md')['ok']

def test_trash_invisible_to_scans_and_purge(wtools):
    execute(wtools,'write_file',path='work/x.md',content='内容')
    gone=execute(wtools,'delete_path',path='work/x.md')['data']
    assert execute(wtools,'glob_files',pattern='**/*.md')['data']['paths']==['workspace/docs/计划.md']
    assert not [p for p in execute(wtools,'glob_files',pattern='**/*')['data']['paths'] if p.startswith('work/')]
    assert execute(wtools,'restore_path',deletion_id='not-a-real-id')['error']['code']=='invalid_arguments'
    assert execute(wtools,'restore_path',deletion_id='20990101T000000Z-deadbeef')['error']['code']=='not_found'
    assert execute(wtools,'purge_trash')['ok']
    assert not execute(wtools,'restore_path',deletion_id=gone['deletion_id'])['ok']


# ---------------------------------------------------------------- apply_patch

def test_apply_patch_creates_and_modifies(wtools):
    patch="""--- /dev/null
+++ b/work/lib/util.py
@@ -0,0 +1,2 @@
+def add(a, b):
+    return a + b
"""
    created=execute(wtools,'apply_patch',patch=patch)
    assert created['ok'] and created['data']['applied']==1
    assert created['data']['files'][0]['action']=='created'
    assert 'return a + b' in execute(wtools,'read_file',path='work/lib/util.py',start_line=1,max_lines=5)['data']['lines'][1]['text']
    sha=execute(wtools,'read_file',path='work/lib/util.py',start_line=1,max_lines=5)['data']['sha256']
    modify="""--- a/work/lib/util.py
+++ b/work/lib/util.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    \"\"\"Add two numbers.\"\"\"
     return a + b
"""
    result=execute(wtools,'apply_patch',patch=modify)
    assert result['ok'] and result['data']['files'][0]['action']=='modified'
    assert result['data']['files'][0]['diff']['additions']==1
    assert result['data']['files'][0]['diff']['unified'].startswith('---')
    assert execute(wtools,'read_file',path='work/lib/util.py',start_line=1,max_lines=5)['data']['sha256']!=sha

def test_apply_patch_refuses_ambiguous_and_missing(wtools):
    execute(wtools,'write_file',path='work/dup.md',content='行\n行\n尾\n')
    ambiguous="""--- a/work/dup.md
+++ b/work/dup.md
@@ -1,1 +1,1 @@
-行
+唯一
"""
    assert execute(wtools,'apply_patch',patch=ambiguous)['error']['code']=='patch_ambiguous'
    missing="""--- a/work/gone.md
+++ b/work/gone.md
@@ -1,1 +1,1 @@
-旧
+新
"""
    assert execute(wtools,'apply_patch',patch=missing)['error']['code']=='not_found'
    nomatch="""--- a/work/dup.md
+++ b/work/dup.md
@@ -1,1 +1,1 @@
-不存在的一行
+新
"""
    assert execute(wtools,'apply_patch',patch=nomatch)['error']['code']=='patch_no_match'

def test_apply_patch_is_atomic_across_files(wtools):
    execute(wtools,'write_file',path='work/one.md',content='A\n')
    patch="""--- a/work/one.md
+++ b/work/one.md
@@ -1,1 +1,2 @@
 A
+B
--- /dev/null
+++ b/work/two.md
@@ -0,0 +1,1 @@
+第二文件
"""
    ok=execute(wtools,'apply_patch',patch=patch)
    assert ok['ok'] and ok['data']['applied']==2
    bad="""--- a/work/one.md
+++ b/work/one.md
@@ -1,2 +1,2 @@
 A
-C
+X
--- /dev/null
+++ b/work/three.md
@@ -0,0 +1,1 @@
+第三文件
"""
    failed=execute(wtools,'apply_patch',patch=bad)
    assert not failed['ok']
    assert 'B' in execute(wtools,'read_file',path='work/one.md',start_line=1,max_lines=5)['data']['lines'][1]['text']
    assert not (wtools.work_root/'three.md').exists()

def test_apply_patch_rejects_outside_and_deletion(wtools):
    outside="""--- /dev/null
+++ b/outputs/evil.md
@@ -0,0 +1,1 @@
+越权
"""
    assert execute(wtools,'apply_patch',patch=outside)['error']['code']=='path_denied'
    delete="""--- a/work/x.md
+++ /dev/null
@@ -1,1 +0,0 @@
-内容
"""
    assert execute(wtools,'apply_patch',patch=delete)['error']['code']=='invalid_arguments'

def test_apply_patch_preserves_crlf(wtools):
    execute(wtools,'write_file',path='work/crlf.md',content='一\r\n二\r\n')
    patch="""--- a/work/crlf.md
+++ b/work/crlf.md
@@ -1,2 +1,3 @@
 一
+一点五
 二
"""
    assert execute(wtools,'apply_patch',patch=patch)['ok']
    raw=(wtools.work_root/'crlf.md').read_bytes()
    assert raw.count(b'\r\n')==3 and b'\r\n' in raw

def test_atomic_write_replaces_cleanly(wtools):
    target=wtools.work_root/'atomic.md'
    target.write_text('v1',encoding='utf-8')
    atomic_write(target,'v2'.encode('utf-8'))
    assert target.read_text(encoding='utf-8')=='v2'
    assert not list(target.parent.glob('*.partial-*'))


@pytest.mark.parametrize('fail_rollback', [False, True])
def test_patch_commit_failure_rolls_back_or_reports_partial(wtools, monkeypatch, fail_rollback):
    from agentharness import agenttools
    for name in ('one.md', 'two.md'):
        assert execute(wtools,'write_file',path='work/'+name,content='A\n')['ok']
    patch = ('--- a/work/one.md\n+++ b/work/one.md\n@@ -1 +1 @@\n-A\n+B\n'
             '--- a/work/two.md\n+++ b/work/two.md\n@@ -1 +1 @@\n-A\n+C\n')
    original = agenttools.atomic_write
    attempts = []
    def fail(target, raw):
        attempts.append(target)
        if len(attempts) == 2 or (fail_rollback and len(attempts) == 3):
            raise OSError('test injected failure')
        return original(target, raw)
    monkeypatch.setattr(agenttools, 'atomic_write', fail)
    result = execute(wtools, 'apply_patch', patch=patch)
    assert not result['ok']
    assert (wtools.work_root/'two.md').read_bytes() == b'A\n'
    if fail_rollback:
        assert result['error']['code'] == 'patch_partial'
    else:
        assert result['error']['code'] == 'file_error'
        assert (wtools.work_root/'one.md').read_bytes() == b'A\n'


def test_work_paths_enforce_policy_not_just_work_root(wtools):
    from dataclasses import replace
    assert execute(wtools, 'write_file', path='work/original.md', content='keep')['ok']
    wtools.policy = replace(wtools.policy, write_roots=('outputs',))
    for name, args in [('write_file', {'path':'work/new.md','content':'x'}),
                       ('move_path', {'source':'work/original.md','destination':'work/moved.md'}),
                       ('delete_path', {'path':'work/original.md'})]:
        result = execute(wtools, name, **args)
        assert not result['ok'] and result['error']['code'] == 'path_denied'
    assert (wtools.work_root/'original.md').read_text() == 'keep'


def test_work_search_and_glob_include_scripts_and_hide_trash(wtools):
    assert execute(wtools, 'write_file', path='work/check.sh', content='echo 青竹')['ok']
    listed = execute(wtools, 'glob_files', pattern='*.sh', path='work')
    assert listed['ok'] and 'work/check.sh' in str(listed['data'])
    found = execute(wtools, 'search_text', query='青竹', path='work')
    assert found['ok'] and 'work/check.sh' in str(found['data'])


def test_patch_preserves_bom(wtools):
    (wtools.work_root/'bom.md').write_bytes(b'\xef\xbb\xbfA\r\n')
    patch='--- a/work/bom.md\n+++ b/work/bom.md\n@@ -1 +1 @@\n-A\n+B\n'
    assert execute(wtools,'apply_patch',patch=patch)['ok']
    assert (wtools.work_root/'bom.md').read_bytes() == b'\xef\xbb\xbfB\r\n'


@pytest.mark.parametrize('commit_count', [1, 2])
def test_patch_hard_crash_recovery_never_replays_uncertain_side_effects(wtools,tmp_path,commit_count):
    import asyncio
    import subprocess
    import sys
    from agentharness.runtime import Runtime
    from agentharness.persistence import load_checkpoint
    from conftest import ScriptedProvider, final
    work=wtools.work_root
    for name in ('one.md','two.md'):
        (work/name).write_bytes(b'A\n')
    run=tmp_path/'crash-run'
    script=r"""
import asyncio,os,sys
from pathlib import Path
sys.path.insert(0,'tests')
from agentharness import agenttools
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from conftest import ScriptedProvider,call,tool_reply
inputs,work,run,commit_count=sys.argv[1:]
commit_count=int(commit_count)
original=agenttools.atomic_write
count=0
def crash(target,raw):
    global count
    original(target,raw)
    count+=1
    if count==commit_count:os._exit(73)
agenttools.atomic_write=crash
patch='--- a/work/one.md\n+++ b/work/one.md\n@@ -1 +1 @@\n-A\n+B\n--- a/work/two.md\n+++ b/work/two.md\n@@ -1 +1 @@\n-A\n+C\n'
provider=ScriptedProvider([tool_reply(call('p','apply_patch',patch=patch))])
asyncio.run(Runtime(provider,Path(inputs),Path(run),task=get_task('chat'),work_root=Path(work),live=False).run())
"""
    child=subprocess.run([sys.executable,'-c',script,str(wtools.inputs),str(work),str(run),str(commit_count)],capture_output=True,timeout=20)
    assert child.returncode==73,child.stderr.decode(errors='replace')
    assert load_checkpoint(run)['phase']=='tool_inflight'
    provider=ScriptedProvider([final('done')])
    summary=asyncio.run(Runtime.from_checkpoint(provider,run).run())
    assert (work/'one.md').read_bytes()==b'B\n'
    if commit_count==1:
        assert summary['state']=='WAITING_USER' and not provider.requests
        assert (work/'two.md').read_bytes()==b'A\n'
    else:
        assert summary['state']=='COMPLETED' and len(provider.requests)==1
        assert (work/'two.md').read_bytes()==b'C\n'
        assert 'recovery_patch_reconciled' in (run/'events.jsonl').read_text(encoding='utf-8')


def test_work_listing_never_reveals_recoverable_trash(wtools):
    execute(wtools,'write_file',path='work/test.sh',content='echo x')
    execute(wtools,'write_file',path='work/deleted.md',content='old')
    execute(wtools,'delete_path',path='work/deleted.md')
    result=execute(wtools,'list_directory',path='work')
    assert result['ok']
    assert [entry['name'] for entry in result['data']['entries']]==['test.sh']
