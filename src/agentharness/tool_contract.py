"""Model-facing tool contracts. This module grants no capabilities."""
import re

PATH_GUIDE = ('Use a granted virtual root and forward slashes; no absolute paths, links, reserved/private names, '
              'empty segments, trailing slash/space/dot, or `.`/`..` segments. No dot-prefixed names; '
              'use a visible name such as `tmp_draft.txt`.')
DELIVERY_GUIDE = ('New `outputs` files only (.txt/.md/.json, up to 64 KiB UTF-8): never overwrite. '
                  'Use a fresh visible draft name; submit complete content once at the exact declared deliverable path.')
PATH_SCHEMA_GUIDE = 'Virtual relative paths only: no dot-prefixed names (use tmp_), traversal, trailing slashes, or links.'
READONLY_GUIDE = ('For a readable input, call `read_file`, then `write_file` to a new writable draft. '
                  'Read that draft in this turn before using `edit_file`.')

CORE_FILES = frozenset(('list_directory','read_file','write_file','edit_file','glob_files','search_text','read_context'))
DEFAULT_CHAT = CORE_FILES | {'run_command','ask_user','web_fetch','web_search','respond_to_observation','check_skill_output'}
# Only routes already-authorized tools into a request. Never inspect tool output or attached data for selection.
PACKS = (
    (r'\bgit\b|版本差异|提交历史', {'git_status','git_diff','git_log'}),
    (r'浏览器|\bbrowser\b|网页截图|browser_', {'browser_navigate','browser_snapshot','browser_click','browser_fill','browser_screenshot','browser_close'}),
    (r'图片|图像|照片|截图|\b(?:image|photo|screenshot|png|jpe?g|webp)\b|read_image', {'read_image'}),
    (r'\b(?:docx|pdf|word)\b|文档导出|read_document|export_document', {'read_document','export_document'}),
    (r'\b(?:xlsx|csv|excel|spreadsheet)\b|表格|read_table|write_table', {'read_table','write_table'}),
    (r'后台|进程|\b(?:background|process)\b|_process', {'start_process','process_status','read_process_output','stop_process','list_processes'}),
    (r'移动文件|重命名文件|删除文件|恢复文件|回收站|创建目录|(?:move|delete|restore|rename) (?:the )?(?:file|folder)|(?:move|delete|restore)_path|make_directory|purge_trash',
     {'make_directory','move_path','delete_path','restore_path','purge_trash'}),
    (r'补丁|批量修改|\bpatch\b|apply_patch', {'apply_patch'}),
    (r'制定计划|跟踪计划|\bplan\b|update_plan', {'update_plan'}),
)


def default_chat_tools(request, *, historical_artifacts=False):
    names = set(DEFAULT_CHAT)
    if historical_artifacts:
        names.add('list_artifacts')  # read_file already reads a granted artifact handle
    for pattern, pack in PACKS:
        if re.search(pattern, request, re.IGNORECASE):
            names.update(pack)
    return names


EXTRA = {
    'list_directory': 'Pass a granted directory path explicitly.',
    'read_file': 'UTF-8 text only, at most 256 KiB per file. Page by next_line; a single oversized line is not silently truncated.',
    'write_file': DELIVERY_GUIDE + ' On a granted `work` mount choose a new path; use edit_file for an intentional in-place edit.',
    'edit_file': READONLY_GUIDE,
    'search_text': 'Use a relative file pattern. Narrow path/pattern if incomplete (Workspace scan: 5,000 entries/2s; up to 300 text files).',
    'glob_files': 'Use a relative pattern, not an absolute path or `..`. Narrow the path on a partial scan; paginate via next_offset.',
    'read_context': 'Use a context reference already returned by the host; page rather than guessing a reference.',
    'start_process': 'Omitting timeout_seconds sets no process deadline. Use run_command for a bounded foreground command.',
}


def model_specs(specs, *, compact=False, request='', file_only=False, historical_artifacts=False):
    if compact:
        names = CORE_FILES if file_only else default_chat_tools(request, historical_artifacts=historical_artifacts)
        specs = [item for item in specs if item['function']['name'] in names]
    return [describe(item) for item in specs]


def describe(item, *, file_only=False):
    fn = item['function']
    name = fn['name']
    extra = EXTRA.get(name, '')
    props = fn['parameters']['properties']
    if name == 'search_text' and 'path' not in props:  # legacy FileTools accepts only a literal query
        return item
    if name == 'run_command':
        deadline = fn['parameters']['properties']['timeout_seconds']['maximum']
        extra = ('Combined stdout/stderr prefix only (64 KiB); inspect truncation and use bounded command output.'
                 if deadline == 120 else 'Combined stdout/stderr prefix only (12,000 bytes); only validated text outputs sync back.')
        extra += ' No host fallback; do not replay an uncertain command.'
    if file_only and name in {'list_directory','write_file','edit_file'}:
        extra = 'Output: .txt/.md/.json, at most 64 KiB UTF-8.' if name in {'write_file','edit_file'} else ''
    if name in {'list_directory','read_file','write_file','edit_file','glob_files','search_text',
                'read_document','export_document','read_table','write_table','browser_screenshot',
                'make_directory','move_path','delete_path'}:
        extra = f'{extra} {PATH_SCHEMA_GUIDE}'.strip()
    if not extra:
        return item
    return {**item, 'function': {**fn, 'description': f"{fn['description']} {extra}"}}


# Rules here are issued ONLY by pre-effect validators, never inferred from message text.
LOCAL_CORRECTIONS = {
    'dot_path_segment': 'Remove the standalone `.` segment; use a granted path like `outputs/report.txt`.',
    'dot_prefixed_output': 'Choose a fresh visible output name, e.g. `outputs/tmp_draft.txt`; do not use a leading dot.',
    'readonly_edit_source': READONLY_GUIDE,
    'readonly_write_target': 'Leave the read-only source intact; create a fresh file in a granted writable directory.',
    'path_shape': 'Use a granted virtual root/name with forward slashes; do not send an OS path or bare filename.',
    'unsafe_path_segment': 'Use a fresh ordinary name within the grant. No traversal, hidden directories, empty or reserved segments.',
    'path_scope': 'Select a path shown in this request’s grants, or request operator help. Do not try another spelling or tool for the denied target.',
    'link_path': 'Choose a regular file in the grant or ask the operator. Do not follow the link by another path.',
    'search_scope': 'Search a granted workspace/work/outputs folder. For authorized inputs, list_directory and read_file are the direct readers.',
    'search_pattern': 'Use a relative file glob such as *.txt without a drive, leading slash, backslash or `..`.',
    'no_search_default': 'Supply a path to the authorized work/output/workspace directory shown by the host. For inputs use list_directory/read_file.',
}
SOFT_PATH_RULES = frozenset({'dot_path_segment','dot_prefixed_output','readonly_edit_source'})

NEXT = {
    'invalid_arguments': 'Use the advertised schema and fix the indicated field, type, range or required parameter. Do not repeat the same arguments.',
    'unknown_tool': 'Choose a tool in this request’s available definitions; do not invent names.',
    'not_found': 'List the authorized parent or use the reference from a current receipt; correct spelling or pagination.',
    'already_exists': 'Use a fresh, allowed filename. If the exact final path is already occupied, do not claim a different path as final: report the conflict or use the supplied revision path.',
    'input_limit': 'Use a supported smaller input or a narrower authorized scope. Do not retry the same bytes.',
    'result_limit': 'Use a smaller page or a scoped search; an individual overlong line may require a different authorized reader.',
    'output_limit': 'Use a permitted suffix, fewer files or a smaller payload. Do not delete existing deliverables to bypass the limit.',
    'source_not_read': 'Use read_file on the exact source in this turn, then use the returned SHA-256 in the edit.',
    'stale_file': 'Read the current authorized source again; refresh the SHA-256 and exact old text before editing.',
    'edit_no_match': 'Read the exact lines and preserve whitespace and newline style in old_text.',
    'edit_ambiguous': 'Include more unchanged surrounding lines so old_text matches exactly once.',
    'no_change': 'Submit a real change, or stop without duplicating the current version.',
    'patch_no_match': 'Read the current work copy and rebuild the patch against actual lines.',
    'patch_ambiguous': 'Add unambiguous context from the currently read file.',
    'path_denied': 'Use only a granted path/source and the advertised virtual syntax. Do not try aliases, traversal, hidden directories, or another tool to access the denied target.',
    'permission_denied': 'Use an available, authorized capability for a different operation, or ask the operator. Do not bypass the grant.',
    'command_failed': 'Inspect the actual exit status and captured output before changing the command. Do not replay side effects.',
    'tool_timeout': 'Inspect the receipt or process status first. After confirmed cleanup use a narrower command or valid deadline; never replay an uncertain effect.',
    'unsupported_format': 'Choose a supported format from the current tool schema or an explicitly available reader; do not relabel invalid bytes.',
    'document_no_text': 'Use another authorized text source; do not invent OCR or content.',
    'invalid_document': 'Use an intact supported document or ask for a new copy.',
    'context_changed': 'Use the retained original history or request the source again; do not manufacture an archive reference.',
    'feature_unavailable': 'Use an available, authorized tool or ask the operator to enable the required mount/adapter.',
    'vision_unavailable': 'Ask for a textual description or use an explicitly available vision-capable workflow.',
    'browser_session_lost': 'Navigate again only to an authorized URL and obtain a fresh snapshot; never replay clicks.',
    'stale_snapshot': 'Take a fresh browser_snapshot and act only on a current reference.',
    'search_unavailable': 'Use another authorized source or report the evidence gap.',
    'web_source_unavailable': 'Use another authorized public source; do not retry the blocked URL.',
    'isolation_unavailable': 'Report that execution is unavailable; an operator must restore a validated sandbox. Never fall back to a host shell.',
    'sandbox_cleanup_failed': 'Stop. An operator must verify cleanup; do not start or replay commands.',
    'cancelled': 'Do not retry in this turn. Check the recorded outcome before requesting any new action.',
    'not_started': 'No action was started. If the turn stopped, do not retry in it.',
}


def correction(error, action):
    code = error['code']
    rule = error.get('rule', code)
    next_step = LOCAL_CORRECTIONS.get(rule) or NEXT.get(code)
    if not next_step:
        next_step = ('Inspect the returned result and choose a different allowed operation or ask the operator; do not repeat blindly.'
                     if action == 'repair' else 'Stop this operation and inspect its receipt or ask the operator; no replay or fallback.')
    return {'rule': rule, 'next_step': next_step, 'may_correct_in_turn': action == 'repair'}
