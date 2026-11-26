"""Lexical retrieval regression fixtures, not public model-evaluation scores."""
import pytest
from agentharness.project_memory import ProjectMemory
from test_project_memory import manager,session,seed,freeze


@pytest.mark.parametrize('query',[
 '读取文件内容，使用工具给出结果','workspace read_file null true sha256',
 'read file output result please','生成 JSON 文件并说明结果','读取文件内容',''])
def test_generic_or_protocol_only_queries_do_not_select_memories(manager,tmp_path,query):
    s=session(manager,tmp_path)
    seed(manager,s,text='用read_file读取workspace/state.txt，简述植物记录内容',claim='结果已生成')
    assert freeze(manager,s,query)['entries']==[]


def test_source_metadata_and_assistant_claim_are_not_relevance_evidence(manager,tmp_path):
    s=session(manager,tmp_path)
    _,row=seed(manager,s,text='植物养护 orchid',claim='SQLite WAL 模式已修复')
    for query in ('SQLite WAL',row['source_turn'],row['source_sha256'],'runtime_state model_calls'):
        assert freeze(manager,s,query)['entries']==[]


@pytest.mark.parametrize('query',['SQLITE_BUSY','磁盘空间不足'])
def test_receipt_only_evidence_remains_retrievable(manager,tmp_path,query):
    s=session(manager,tmp_path)
    _,row=seed(manager,s,text='检查运行日志',observations=[(False,query)])
    assert [e['id'] for e in freeze(manager,s,query)['entries']]==[row['id']]


def test_user_note_can_supply_relevance_without_rewriting_source(manager,tmp_path):
    s=session(manager,tmp_path);_,row=seed(manager,s,text='维护历史摘要',observations=[(True,'ok')])
    updated=manager.project_memory.update(row['id'],{'revision':1,'status':'active','note':'SQLite journal_mode WAL'})
    snap=freeze(manager,s,'SQLite WAL')
    assert snap['entries'][0]['id']==row['id'] and snap['entries'][0]['source_sha256']==updated['source_sha256']


def test_specific_argument_path_is_searchable_but_workspace_wrapper_is_not(manager,tmp_path):
    s=session(manager,tmp_path);_,row=seed(manager,s,text='维护记录',observations=[(True,'ok')])
    # Captured arguments already include workspace/state.txt; the actual filename is useful.
    assert freeze(manager,s,'state.txt')['entries'][0]['id']==row['id']
    assert not freeze(manager,s,'workspace')['entries']


def test_unrelated_common_tool_receipts_do_not_enter_top_three(manager,tmp_path):
    s=session(manager,tmp_path)
    _,related=seed(manager,s,text='SQLite WAL 恢复',observations=[(True,'journal_mode=wal')])
    for title in ('orchid photosynthesis','invoice rounding','CSS typography'):
        seed(manager,s,text=title+' 用read_file读取workspace/state.txt，说明结果',observations=[(True,'unrelated output null')])
    snap=freeze(manager,s,'读取文件内容，查 SQLite WAL，使用工具给出结果')
    assert [e['id'] for e in snap['entries']]==[related['id']]


def test_english_stop_words_do_not_damage_identifiers(manager,tmp_path):
    s=session(manager,tmp_path);_,row=seed(manager,s,text='Android woodland parser')
    assert freeze(manager,s,'Android woodland')['entries'][0]['id']==row['id']


@pytest.mark.parametrize('suffix',['md','txt','json','yaml','csv','py','pdf','docx'])
def test_file_suffix_is_not_a_relevance_signal(suffix):
    from agentharness.project_memory import memory_terms
    assert not memory_terms('workspace/unknown.'+suffix) & memory_terms('workspace/elsewhere.'+suffix)
    assert 'elsewhere' in memory_terms('workspace/elsewhere.'+suffix)


def test_suffix_removal_preserves_domain_words_and_filename_stem():
    from agentharness.project_memory import memory_terms
    assert {'md','md5','pdf','csv','state'} <= memory_terms('md MD5 PDF CSV workspace/state.txt')


