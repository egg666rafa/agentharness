"""Read-only, bounded UI projection of checkpoints/events. No model calls or execution."""
import json
from .control import instruction_records

TERMINAL = {'COMPLETED', 'FAILED', 'LIMITED', 'CANCELLED'}
BLOCKED = {'PAUSED', 'INTERRUPTED', 'WAITING_USER'}
REASONS = {
    'execution_cleanup_required':'旧执行环境结果或清理尚未确认；任务与文件保留，请替换执行环境后恢复，不会自动重跑命令。',
    'execution_receipt_unavailable':'执行结果收据未能完整落盘；保留原在途检查点，恢复先核对持久证据，不自动重放。',
    'tool_verification_unavailable': '独立验收前提不满足：请检查已有文本工作副本、测试目录和后台进程；没有运行验收或伪造通过。',
    'artifact_verification_failed': '模型结束，但独立产物检查没有通过；查看程序输出和失败项。',
    'tool_document_no_text': '公开来源未提取到可读正文；这是旧版停止记录，不是 Docker 故障。新版可继续其他来源或说明证据不足，请发送新一轮消息。',
    'tool_web_source_unavailable': '公开来源未能读取；不能作为已核实资料，可换来源或明确证据缺口。',
    'tool_service_unavailable': '本轮调用的外部服务未配置或不可用，未完成联网检索；不是 Docker 执行故障。请检查工具记录和搜索状态，配置后新建一轮。',
    'tool_search_unavailable': '联网搜索不可用，未完成检索。请检查搜索状态；不要将未运行的搜索当作事实依据。',
    'user_cancelled': '你取消了本轮；已完成的操作和产物保留。',
    'user_cancel_requested': '已收到停止请求，正在等待当前操作退出；不会因此撤销已完成操作。',
    'model_finished_and_verified': '回复与执行链路已结束；验证结论及范围见交付检查，不代表内容事实已核实。',
    'checkpoint_pause_requested': '已在检查点暂停；恢复继续使用本轮累计预算。',
    'server_shutdown_explicit_resume_required': '服务关闭导致中断，需要明确恢复，不会自动重发。',
    'server_restarted_explicit_resume_required': '服务已重启，任务没有自动续跑；请明确恢复。',
    'process_interrupt_checkpoint_available': '进程中断，已保留检查点；恢复前会核对实际文件。',
    'server_restarted_without_valid_checkpoint': '服务重启，但没有可验证检查点；请新建一轮。',
    'awaiting_user_answer': '必要问题已持久保存，本轮暂停；请先回答问题，恢复继续使用剩余预算。',
    'uncertain_tool_outcome': '无法确认工具是否生效，已停止；请核对结果，不会自动重复执行。',
    'provider_timeout': '模型请求超时；远端用量可能未知，不等同于未计费。',
    'connection': '连接模型服务失败。',
    'request_rejected':'供应商拒绝请求；请核对该端点、准确模型和已选工具／推理协议。没有自动切换供应商。',
    'rate_limit': '模型服务限流，有限重试后停止。',
    'authentication': '模型服务认证失败，请核对所选配置。',
    'model_output_truncated': '模型输出被截断，未将不完整工具参数执行或标为完成。',
    'wall_time_budget': '本轮累计运行时间达到上限。',
    'step_budget': '本轮累计步骤达到上限。',
    'model_call_budget': '本轮累计模型调用达到上限。',
    'tool_call_budget': '本轮累计工具调用达到上限。',
    'output_token_budget': '本轮累计输出预算达到上限；未知用量按预留量计入。',
    'context_budget': '当前上下文估算超过预算，已停止继续请求。',
    'context_archive_budget_exceeded': '上下文归档超过存储预算，未继续请求模型。可开启新会话，仅带入必要约束和产物。',
    'repeated_tool_errors': '同类工具失败反复出现，已停止；成功轮询或更新计划不会清零。',
    'repair_attempt_budget':'本轮可修复失败已达到累计上限，停止无效换参；查看真实回执和诊断。',
    'recovery_budget':'修复剩余预算不足，已保留当前进度。',
    'internal_error': '执行发生内部错误，请查看本轮记录。',
    'post_run_verification_failed': '执行结束后的独立产物检查没有通过。',
    'chat_worker_failed_inspect_checkpoint': '会话执行器失败，请核对本轮检查点。',
}


def reason_text(reason):
    if reason in REASONS:return REASONS[reason]
    if (reason or '').startswith('tool_'):return '工具执行失败，已停止；具体错误见工具记录。'
    return '本轮未成功结束，请核对停止代码与工具记录。'


def _tool_results(messages, events):
    functions = {c['id']:c['function'] for m in messages for c in m.get('tool_calls', [])}
    results = {}
    for event in events:
        if event['type'] == 'tool_result':
            results[event.get('call_id')] = (event.get('tool'), event.get('result', {}))
    for m in messages:
        if m.get('role') != 'tool':continue
        try:value = json.loads(m['content'])
        except (ValueError, TypeError):continue
        results[m.get('tool_call_id')] = (functions.get(m.get('tool_call_id'), {}).get('name'), value)
    return results


def result_view(turn):
    """Describe existing receipts, never promote a reply/tool success to acceptance."""
    spec = turn.get('delivery') or {}
    kind = spec.get('kind', 'markdown') if spec else 'none'
    definitions = {
        'none': ('未独立验证', '仅完成回复链路；未独立验证内容或业务结果。'),
        'markdown': ('指定文件格式检查', '仅检查指定 Markdown 文件、可读性与标题；不核验事实或内容质量。'),
        'python_unittest': ('指定程序测试验收', '仅验收隔离副本中的冻结 Python unittest；不代表通用业务或安全正确性。'),
        'reviewed_markdown': ('格式检查＋模型评审', '程序格式检查与冻结标准下的模型评审；不是外部事实核验或通用业务验收。'),
        'learning': ('学习记录检查', '仅检查学习记录结构与程序计分；不认证教学事实、学习效果或用户已实操。'),
    }
    prefix, scope = definitions.get(kind, ('未知类型检查', '未识别验证类型；不能据此认证通过。'))
    receipt = turn.get('verification') or {}
    status = receipt.get('status', 'NOT_RUN')
    if kind == 'none':
        status = 'NOT_RUN'
    elif kind not in definitions or status not in {'PASS', 'FAIL', 'NOT_RUN'}:
        status = 'UNKNOWN'
    review = receipt.get('review') or {}
    if kind == 'reviewed_markdown':
        if review.get('status') == 'STALE':
            status = 'STALE'
        elif status == 'PASS' and review.get('status') != 'PASS':
            status = 'FAIL' if review.get('status') == 'FAIL' else 'NOT_RUN'
    suffix = {'PASS': '通过', 'FAIL': '未通过', 'NOT_RUN': '未执行',
              'STALE': '已失效', 'UNKNOWN': '状态未知'}[status]
    return {'kind': kind, 'status': status,
            'label': prefix if kind == 'none' else prefix + suffix,
            'scope': scope,
            'target': review.get('candidate_path') or spec.get('path') or spec.get('test_dir'),
            'review_status': review.get('status') if kind == 'reviewed_markdown' else None}


def turn_progress(turn, events, checkpoint, folder, cancelling=False):
    state = turn['state']
    messages = checkpoint.get('messages', [])[checkpoint.get('turn_start', 0):]
    results = _tool_results(messages, events)
    counts = {'succeeded': 0, 'failed': 0, 'not_started': 0}
    skill_checks = []
    reads, writes, failures = [], [], []
    for call_id, (name, value) in results.items():
        if not isinstance(value, dict):continue
        if name == 'check_skill_output':
            data = value.get('data') or {}
            status = ('PASS' if data.get('passed') is True else 'FAIL') if value.get('ok') else 'ERROR'
            skill_checks.append({'call_id': call_id, 'status': status, 'path': data.get('path'),
                                 'scope': '仅检查技能输出结构与精确来源引用；不认证事实正确性或整个任务通过，旧检查不认证后续改写。'})
        error = value.get('error', {})
        code = error.get('code')
        if value.get('ok'):
            counts['succeeded'] += 1
            data = value.get('data', {})
            if not isinstance(data, dict):continue
            virtual = data.get('path')
            if name in {'read_file', 'read_artifact'} and virtual and virtual not in reads:reads.append(virtual)
            if name in {'write_file', 'edit_file', 'apply_patch', 'manage_files'}:
                for item in [data, *(data.get('files', []) if isinstance(data.get('files'), list) else [])]:
                    path = item.get('path') if isinstance(item, dict) else None
                    if path and path not in writes:writes.append(path)
        elif code in {'not_started', 'cancelled'}:
            counts['not_started'] += 1
        else:
            counts['failed'] += 1
            failures.append({'tool': name or 'unknown', 'code': code or 'unknown'})
    result = result_view(turn)
    phase, label, tool = 'ready', '准备下一步', None
    if state == 'QUEUED':phase, label = 'queued', '等待执行；不会因刷新重复提交'
    elif state in BLOCKED:
        phase, label = state.lower(), {'PAUSED':'检查点已暂停','INTERRUPTED':'已中断，等待明确恢复','WAITING_USER':'等待人工处理'}[state]
    elif state in TERMINAL:phase, label = 'stopped', '本轮已结束'
    elif cancelling or turn.get('reason') == 'user_cancel_requested':phase, label = 'cancelling', '停止请求已接收，等待当前操作退出'
    else:
        for event in reversed(events):
            kind = event['type']
            if kind=='delivery_transition':
                phase = 'verification'
                checking = {'markdown': '检查指定文件格式', 'python_unittest': '运行指定程序测试',
                            'reviewed_markdown': '执行格式检查与模型评审', 'learning': '检查学习记录'}.get(result['kind'], '处理交付检查')
                label = {'verifying': checking, 'repairing': '检查未通过，模型可自主修复',
                         'committed': result['label'] if result['status'] != 'NOT_RUN' else '交付检查收尾完成；等待最终验证记录', 'failed': '交付检查未通过'}.get(event.get('stage'), '准备交付')
                break
            if kind == 'text_delta':phase, label = 'model_stream', '模型正在输出（工具参数完整后才执行）';break
            if kind == 'model_retry_scheduled':phase, label = 'retry_wait', '等待有限重试';break
            if kind == 'model_request':phase, label = 'model_wait', '等待模型服务返回';break
            if kind == 'tool_started':phase, label, tool = 'tool_running', '正在执行工具', event.get('tool');break
            if kind == 'tool_result':phase, label = 'ready', '工具返回，准备下一步';break
            if kind in {'model_response', 'assistant_message'}:phase, label = 'processing', '处理模型回复';break
            if kind == 'model_error':phase, label = 'model_error', '模型请求出错，正在处理';break
            if kind == 'state' and event.get('state') in TERMINAL:phase, label = 'saving', '执行已结束，正在保存';break
    applied = set(checkpoint.get('applied_instructions', []))
    supplements = []
    for record in instruction_records(folder):
        identifier = record['id']
        calls = [e['call'] for e in events if e['type'] == 'model_request' and identifier in e.get('instruction_ids', [])]
        if calls:status, status_label = 'in_request', f'已纳入第 {min(calls)} 次请求上下文'
        elif identifier in applied:
            status = 'received_not_sent' if state in TERMINAL else 'received'
            status_label = '已接收，但本轮未再发起模型请求' if state in TERMINAL else '已接收，等待下一次模型请求'
        elif state in TERMINAL:status, status_label = 'not_applied', '本轮已结束，未接收；可改为下一条消息'
        elif state in BLOCKED:status, status_label = 'queued', '待接收；明确恢复后才继续'
        else:status, status_label = 'queued', '待接收：完整工具批次结束后处理'
        supplements.append({'id': identifier, 'text': record['text'], 'status': status, 'label': status_label,
                            'queued_at':record.get('queued_at'), 'first_call':min(calls) if calls else None})
    estimates = [e for e in events if e['type'] == 'context_estimate']
    latest = estimates[-1] if estimates else None
    context = None if latest is None else {
        'before':latest.get('before'), 'after':latest.get('after',latest.get('tokens')),
        'method':'JSON 字符数 / 3' + (f" + 图片保守预留 {latest['image_token_reserve']}" if latest.get('image_token_reserve') else '') + '，估算值，不是精确 tokenizer',
        'compactions':sum(bool(e.get('compacted')) for e in estimates),
        'archives':len(checkpoint.get('context_refs', {})),
        'spilled':len(set(ref for e in estimates for ref in e.get('spilled', [])))}
    resume = {'available':False, 'note':None}
    if state in BLOCKED:
        from .runtime import source_version
        if not checkpoint:resume['note'] = '没有可验证的检查点，请新建一轮。'
        elif checkpoint.get('source_sha256') != source_version():resume['note'] = '源码已更新，此旧检查点不能自动恢复；历史产物仍保留，请新建一轮。'
        elif checkpoint.get('phase') == 'stopped' and checkpoint.get('state') != 'INTERRUPTED':resume['note'] = '检查点已经终止，不能继续；请新建一轮。'
        else:resume = {'available':True, 'note':'恢复同一轮，预算不清零；先核对已完成写入，不自动重复未知副作用。'}
    if resume['available']:
        from .budget_control import eligible,MAX_GRANTS
        if eligible(checkpoint):
            left=MAX_GRANTS-len(checkpoint.get('budget_grants',[]))
            resume={'available':left>0,'budget_required':True,'note':f'已安全暂停；显式追加一份初始运行预算后继续，原用量和失败账本不清零。剩余{left}次。'}
    if resume['available']:
        from .agent_control import AgentControls
        if any(q['status']=='pending' for q in AgentControls(folder).view()['questions']):
            resume={'available':False,'note':'请在问题卡片中保存回答后恢复；不会自动跨过未回答的问题。'}
    last_retry = next((e for e in reversed(events) if e['type'] == 'model_retry_scheduled'), None)
    return {'phase':phase,'label':label,'tool':tool,'reason':reason_text(turn.get('reason')) if state in TERMINAL|BLOCKED or cancelling else None,
            'result':result,'skill_checks':skill_checks[-10:],'skill_checks_total':len(skill_checks),
            'counts':counts,'reads':reads[:30],'writes':writes[:30],'failures':failures[-10:],
            'reads_total':len(reads),'writes_total':len(writes),'supplements':supplements,
            'can_supplement':state in {'RUNNING',*BLOCKED} and not cancelling and turn.get('reason')!='user_cancel_requested'
                and bool(checkpoint) and checkpoint.get('phase') not in {'final_received','stopped'},
            'context':context,'resume':resume,'limits':checkpoint.get('limits',{}),
            'elapsed_seconds':round(checkpoint.get('elapsed_seconds',0),1),
            'output_charged':checkpoint.get('output_charged',turn.get('output_charged',0)),
            'model_calls':max(turn.get('model_calls',0),checkpoint.get('calls',0)),
            'tool_calls':max(turn.get('tool_calls',0),checkpoint.get('tool_calls',0)),
            'resume_count':checkpoint.get('resume_count',turn.get('resume_count',0)),
            'last_retry':None if last_retry is None else {k:last_retry.get(k) for k in ('error','retry','max_retries','delay_seconds')}}
