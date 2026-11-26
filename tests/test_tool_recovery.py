"""Observable recovery/diagnosis contracts; ScriptedProvider is not live-model evidence."""
import asyncio
import json
from pathlib import Path
from zipfile import ZipFile
import pytest
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.config import Limits
from agentharness.tools import ToolFailure
from agentharness.capabilities import CapabilityAdapters
from agentharness.provider import ProviderFailure,Reply
from conftest import ScriptedProvider,call,tool_reply,final


def run(tmp_path,provider,limits=None):
    inputs=tmp_path/'inputs';inputs.mkdir()
    return asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),instruction='整理可下载文档，遇到错误请自行修正并给出结果',live=False,limits=limits).run())


def test_exact_report_filename_error_is_repaired_and_actual_docx_created(tmp_path):
    filename='AI应用开发_求职城市建议_工科二本_20261104.docx'
    provider=ScriptedProvider([
        tool_reply(call('wrong','export_document',path=filename,title='求职城市建议',paragraphs=['真实导出测试内容'])),
        tool_reply(call('fixed','export_document',path='outputs/'+filename,title='求职城市建议',paragraphs=['真实导出测试内容'])),
        final('已生成可下载文档。')])
    result=run(tmp_path,provider)
    assert result['state']=='COMPLETED' and result['model_calls']==3 and result['tool_calls']==2
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='wrong'))
    assert error['error']['code']=='invalid_arguments' and 'recovery_hint' in error['error']
    with ZipFile(tmp_path/'run/artifacts'/filename) as doc:
        assert '真实导出测试内容' in doc.read('word/document.xml').decode()


def test_unsupported_export_format_can_switch_to_markdown(tmp_path):
    provider=ScriptedProvider([
        tool_reply(call('pdf','export_document',path='outputs/report.pdf',title='报告',paragraphs=['正文'])),
        tool_reply(call('md','write_file',path='outputs/report.md',content='# 报告\n正文')),
        final('当前导出器支持 Word；已改为 Markdown 文件。')])
    result=run(tmp_path,provider)
    assert result['state']=='COMPLETED' and (tmp_path/'run/artifacts/report.md').is_file()
    assert not (tmp_path/'run/artifacts/report.pdf').exists()


def test_returned_document_failure_allows_model_to_select_another_tool(tmp_path,monkeypatch):
    original=CapabilityAdapters.execute
    async def execute(self,name,args):
        if name=='export_document':raise ToolFailure('invalid_document','Export worker rejected the document; nothing published')
        return await original(self,name,args)
    monkeypatch.setattr(CapabilityAdapters,'execute',execute)
    provider=ScriptedProvider([
        tool_reply(call('word','export_document',path='outputs/report.docx',title='报告',paragraphs=['正文'])),
        tool_reply(call('fallback','write_file',path='outputs/report.md',content='可检查的正文')),
        final('Word 导出器失败，已改用文本工具生成 Markdown。')])
    result=run(tmp_path,provider)
    assert result['state']=='COMPLETED' and result['tool_calls']==2
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='word'))['error']
    assert error['code']=='invalid_document' and error['action']=='repair'


class RecordingProvider(ScriptedProvider):
    def __init__(self,replies):super().__init__(replies);self.tools=[];self.budgets=[]
    async def complete(self,messages,tools,max_tokens,timeout):
        self.tools.append(tools);self.budgets.append((max_tokens,timeout))
        return await super().complete(messages,tools,max_tokens,timeout)


def test_repeated_failures_get_model_diagnosis_without_marking_success(tmp_path):
    provider=RecordingProvider([
        tool_reply(call('a','unknown_a')),tool_reply(call('b','unknown_b')),tool_reply(call('c','unknown_c')),
        final('我尝试了三个不可用的工具。失败位置是工具名称；应改用实际提供的 export_document。')])
    result=run(tmp_path,provider)
    assert result['state']=='FAILED' and result['reason']=='repeated_tool_errors'
    assert result['failure_report']['source']=='model' and result['model_calls']==4
    assert provider.tools[-1]==[] and '本轮任务未完成' in result['model_final']
    report=json.loads((tmp_path/'run/attempts.json').read_text(encoding='utf-8'))
    assert len(report['attempts'])==3 and all(not a['ok'] for a in report['attempts'])


def test_auth_failure_gets_explanation_but_diagnostic_tool_calls_never_execute(tmp_path):
    provider=RecordingProvider([
        tool_reply(call('denied','write_file',path='inputs/forbidden.txt',content='bad')),
        tool_reply(call('in_diagnosis','write_file',path='outputs/should-not-exist.txt',content='bad'))])
    result=run(tmp_path,provider)
    assert result['state']=='FAILED' and result['reason']=='tool_path_denied'
    assert result['failure_report']['source']=='host' and provider.tools[-1]==[]
    assert result['tool_calls']==1 and not (tmp_path/'run/artifacts/should-not-exist.txt').exists()
    assert '程序根据执行记录' in result['model_final']


def test_exhausted_call_budget_still_gives_honest_program_report(tmp_path):
    provider=RecordingProvider([tool_reply(call('denied','write_file',path='inputs/a.txt',content='bad'))])
    result=run(tmp_path,provider,Limits(max_model_calls=1))
    assert result['model_calls']==1 and result['failure_report']['source']=='host'
    assert 'path_denied' in result['model_final'] and '不将程序汇总冒称为模型' in result['model_final']


class SlowWorkingProvider(RecordingProvider):
    async def complete(self,messages,tools,max_tokens,timeout):
        if len(self.requests)==1 and tools:
            self.requests.append(messages);self.tools.append(tools)
            await asyncio.sleep(3)
        return await super().complete(messages,tools,max_tokens,timeout)


def test_wall_timeout_reserves_a_real_model_diagnosis_within_original_budget(tmp_path):
    provider=SlowWorkingProvider([
        tool_reply(call('missing','read_file',path='outputs/missing.md',start_line=1,max_lines=10)),
        final('文档未完成。我读取文件失败后准备更换方法，但执行阶段达到程序超时。')])
    # Real disk checkpoints need a meaningful IO margin on Windows. Preserve
    # the original contract: provider outlasts the SAME total budget, diagnosis
    # uses its reserved 15%, and the total measured time stays bounded.
    result=run(tmp_path,provider,Limits(max_seconds=2,request_timeout=3))
    assert result['state']=='LIMITED' and result['reason']=='wall_time_budget'
    assert result['model_calls']==3 and result['tool_calls']==1 and result['failure_report']['source']=='model'
    assert result['elapsed_seconds']<2.3 and provider.tools[-1]==[]
    usage=json.loads((tmp_path/'run/usage.json').read_text(encoding='utf-8'))
    assert usage['calls'][1]['error']=='provider_timeout' and usage['output_budget_charged']<=16000


def test_diagnostic_provider_failure_falls_back_once_without_tool_replay(tmp_path):
    provider=RecordingProvider([
        tool_reply(call('denied','write_file',path='inputs/a.txt',content='bad')),
        ProviderFailure('connection')])
    result=run(tmp_path,provider)
    assert result['model_calls']==2 and result['tool_calls']==1
    assert result['failure_report']['source']=='host' and 'connection' in result['model_final']
    assert not (tmp_path/'inputs/a.txt').exists()


def test_remote_url_in_local_document_reader_returns_correctable_guidance(tmp_path):
    provider=ScriptedProvider([
        tool_reply(call('wrong','read_document',path='https://example.com/report.pdf')),
        final('应改用 web_fetch；本轮尚未读取来源。')])
    result=run(tmp_path,provider)
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='wrong'))['error']
    assert error['code']=='invalid_arguments' and 'web_fetch' in error['message']


def test_tool_budget_pairs_skipped_batch_calls_before_diagnosis(tmp_path):
    provider=RecordingProvider([
        tool_reply(call('first','unknown_tool'),call('skip','write_file',path='outputs/skipped.md',content='not executed')),
        final('工具名称不正确，且本轮工具预算已经用尽；第二个写入未执行。')])
    result=run(tmp_path,provider,Limits(max_tool_calls=1))
    assert result['state']=='LIMITED' and result['reason']=='tool_call_budget'
    assert result['model_calls']==2 and result['tool_calls']==1 and result['failure_report']['source']=='model'
    assert not (tmp_path/'run/artifacts/skipped.md').exists()
    records=json.loads((tmp_path/'run/attempts.json').read_text(encoding='utf-8'))['attempts']
    assert records[-1]['error']['code']=='not_started' and provider.tools[-1]==[]


def test_confirmed_command_timeout_can_inspect_partial_file_and_continue(tmp_path):
    class Backend:
        ready=True
        last_cleanup_confirmed=True
        async def run(self,command,work_root,timeout):
            (work_root/'partial.md').write_text('Actual partial state',encoding='utf-8')
            raise TimeoutError()
    provider=RecordingProvider([
        tool_reply(call('timeout','run_command',command='slow_command',timeout_seconds=1)),
        tool_reply(call('inspect','read_file',path='work/partial.md',start_line=1,max_lines=10)),
        tool_reply(call('deliver','write_file',path='outputs/report.md',content='Recovered after inspecting partial state')),
        final('命令超时后已检查部分产物，并使用文件工具完成报告。')])
    inp=tmp_path/'inputs';inp.mkdir()
    result=asyncio.run(Runtime(provider,inp,tmp_path/'run',task=get_task('chat'),instruction='完成文件任务',
        execution=Backend(),work_root=tmp_path/'work',live=False).run())
    assert result['state']=='COMPLETED' and result['tool_calls']==3
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='timeout'))
    assert error['error']['cause']=='tool_timeout' and error['container_cleanup_confirmed'] is True
    assert (tmp_path/'run/artifacts/report.md').is_file()


def test_missing_chat_text_file_is_a_correctable_missing_file(tmp_path):
    provider=RecordingProvider([
        tool_reply(call('missing','read_file',path='outputs/missing.md',start_line=1,max_lines=5)),
        tool_reply(call('fixed','write_file',path='outputs/report.md',content='New actual report')),
        final('文件不存在，已创建新报告。')])
    result=run(tmp_path,provider)
    assert result['state']=='COMPLETED' and result['tool_calls']==2
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='missing'))['error']
    assert error['code']=='not_found' and error['action']=='repair'


def test_command_error_output_and_location_reach_model_diagnosis(tmp_path):
    class Backend:
        ready=True
        last_cleanup_confirmed=True
        async def run(self,*args):return {'exit_code':1,'output':'analysis.py:7: ModuleNotFoundError: missing_package'}
    provider=RecordingProvider([
        tool_reply(call('first','run_command',command='python analysis.py',timeout_seconds=1),
                   call('second','run_command',command='python analysis.py',timeout_seconds=1),
                   call('third','run_command',command='python analysis.py',timeout_seconds=1)),
        final('失败位置是 analysis.py 第 7 行，实际错误为 ModuleNotFoundError；未完成任务。')])
    inp=tmp_path/'inputs';inp.mkdir()
    result=asyncio.run(Runtime(provider,inp,tmp_path/'run',task=get_task('chat'),instruction='执行分析',execution=Backend(),
        work_root=tmp_path/'work',live=False).run())
    assert result['state']=='FAILED' and result['failure_report']['source']=='model'
    assert 'analysis.py:7: ModuleNotFoundError' in provider.requests[-1][-1]['content']
    assert provider.tools[-1]==[] and result['tool_calls']==3


@pytest.mark.parametrize('max_output,total_output,diagnostic_cap',[(4000,16000,1200),(16384,65536,4096)])
def test_diagnostic_allowance_scales_but_stays_inside_run_budget(tmp_path,max_output,total_output,diagnostic_cap):
    provider=RecordingProvider([
        tool_reply(call('denied','write_file',path='inputs/forbidden.txt',content='not allowed')),
        final('The denied write was not performed; the failure is the destination path.')])
    limits=Limits(max_output_tokens=max_output,total_output_tokens=total_output,max_seconds=600,request_timeout=120)
    result=run(tmp_path,provider,limits)
    assert result['state']=='FAILED' and result['failure_report']['source']=='model'
    assert provider.budgets==[(max_output,120),(diagnostic_cap,120)]
    assert provider.tools[-1]==[] and result['model_calls']==2
    context=json.loads((tmp_path/'run/request_contexts/0002.json').read_text(encoding='utf-8'))
    assert context['max_output_tokens']==diagnostic_cap and context['tools']==[]
    usage=json.loads((tmp_path/'run/usage.json').read_text(encoding='utf-8'))
    assert usage['output_budget_charged']<=total_output
    assert result['tool_calls']==1 and not (tmp_path/'inputs/forbidden.txt').exists()


def test_chat_long_reply_with_reasoning_can_exceed_old_single_response_cap(tmp_path):
    # These token counts reproduce the observed shape, not real model generation.
    reply=Reply({'role':'assistant','content':'Complete report. '*800,'reasoning_content':'hidden protocol reasoning'},
                'stop','offline-scripted-model',{'completion_tokens':6000,'prompt_tokens':200,'total_tokens':6200,
                                               'completion_tokens_details':{'reasoning_tokens':2884}})
    provider=RecordingProvider([reply])
    limits=Limits(max_output_tokens=16384,total_output_tokens=65536)
    result=run(tmp_path,provider,limits)
    assert result['state']=='COMPLETED' and result['model_final']==reply.message['content']
    assert provider.budgets[0][0]==16384 and result['model_calls']==1
    usage=json.loads((tmp_path/'run/usage.json').read_text(encoding='utf-8'))
    assert usage['output_budget_charged']==6000


def test_larger_allowance_still_rejects_truncated_tool_parameters(tmp_path):
    incomplete=tool_reply(call('partial','write_file',path='outputs/should-not-exist.md',content='do not publish'))
    incomplete.finish_reason='length'
    incomplete.usage={'completion_tokens':16384,'prompt_tokens':100,'total_tokens':16484}
    provider=RecordingProvider([incomplete])
    result=run(tmp_path,provider,Limits(max_output_tokens=16384,total_output_tokens=65536))
    assert result['state']=='LIMITED' and result['reason']=='model_output_truncated'
    assert result['tool_calls']==0 and result['model_calls']==1
    assert not (tmp_path/'run/artifacts/should-not-exist.md').exists()
