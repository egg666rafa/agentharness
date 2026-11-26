"""Opt-in, bounded deterministic checks; no model judge or command execution."""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
from .tools import check_no_links, ToolFailure

MAX_BYTES = 262144
SCOPE = '仅检查本轮 Markdown 文件、可读性和 ATX 标题；不判断事实、写作质量或业务正确性，不运行命令'


def validate(value):
    if value is None:
        return None
    from .review import enabled as review_enabled, validate as validate_review
    if review_enabled(value):
        return validate_review(value)
    if isinstance(value,dict) and value.get('kind')=='learning':
        from .learning import validate_spec
        return validate_spec(value)
    if isinstance(value,dict) and value.get('kind')=='python_unittest':
        if set(value)-{'kind','test_dir','repair_attempts'} or 'test_dir' not in value:
            raise ValueError('Python 验收只接受 test_dir 和 repair_attempts，不接受模型命令')
        from .agenttools import valid_segments
        directory=value['test_dir']
        if not isinstance(directory,str) or len(directory)>180:raise ValueError('测试目录必须是 work 下的相对目录')
        try:valid_segments('work/'+directory,'work/')
        except ToolFailure:raise ValueError('测试目录必须是 work 下的安全相对目录') from None
        attempts=value.get('repair_attempts',2)
        if type(attempts) is not int or not 0<=attempts<=3:raise ValueError('修复次数需为 0–3')
        return {'kind':'python_unittest','test_dir':directory,'repair_attempts':attempts}
    if not isinstance(value, dict) or set(value)-{'path','headings','repair_attempts'} or not {'path','headings'}<=set(value):
        raise ValueError('交付检查需要 path 和 headings')
    path, headings = value['path'], value['headings']
    if not isinstance(path, str) or len(path) > 240 or (any(c in path for c in ('\\', ':', '\x00', '*', '?', '<', '>', '|', '"')) or any(ord(c)<32 for c in path)):
        raise ValueError('交付路径必须是 outputs/ 下的 Markdown 文件')
    parts = path.split('/')
    if len(parts) < 2 or parts[0] != 'outputs' or not path.endswith('.md') or any(
        not p or p in {'.', '..'} or p.startswith('.') or p.endswith((' ', '.')) or PureWindowsPath(p).is_reserved() for p in parts):
        raise ValueError('交付路径必须是 outputs/ 下的 Markdown 文件')
    if not isinstance(headings, list) or len(headings) > 20 or any(
        not isinstance(h, str) or len(h) > 160 or not re.fullmatch(r'#{1,6} [^\r\n]+', h) or h != h.strip() for h in headings):
        raise ValueError('最多 20 个标题，每行如 # 总结 或 ## 下一步')
    if len(set(headings)) != len(headings):
        raise ValueError('交付标题不能重复')
    result={'path': path, 'headings': list(headings)}
    if 'repair_attempts' in value:
        count=value['repair_attempts']
        if type(count) is not int or not 0<=count<=3:raise ValueError('修复次数需为 0–3')
        result['repair_attempts']=count
    return result


def prompt(spec):
    if spec.get('kind')=='reviewed_markdown':
        return ('\n[宿主冻结的独立评审契约，不授予新权限]\n'+json.dumps(spec,ensure_ascii=False)+
                '\n请实际创建文件，再提交候选。程序检查后由独立上下文按固定标准评分，每项0–4分，均需≥3；'
                '未通过时可在原预算与限定次数内修复。评审调用同样消耗本轮模型次数、时间和输出预算，'
                '不要耗尽预算后才提交。现有 outputs 文件不允许覆盖，修复时按宿主反馈的 next_candidate_path 创建修订版本。'
                '评审员不能修改文件、不能替代外部事实核验。')
    if spec.get('kind')=='learning':
        from .learning import prompt as learning_prompt
        return learning_prompt(spec)
    if spec.get('kind')=='python_unittest':
        return ('\n[宿主冻结的 Python unittest 验收契约，不授予新权限]\n'+json.dumps(spec,ensure_ascii=False)+
                '\n宿主在本轮开始冻结测试目录，模型不能更换验收测试。正常结束后宿主在隔离副本运行冻结测试，零测试不通过。'
                '可自行选择工具解决问题，失败有程序反馈并可在原预算内修复。测试通过后才保存验证版本；没有自动 Git 提交/推送。')
    return '\n[本轮可选交付要求，仅本轮有效，不授予新权限]\n' + json.dumps(spec, ensure_ascii=False) + '\n请实际创建指定 Markdown 文件。宿主将独立检查文件和标题；模型口头确认不算通过。'


def check(spec, outputs):
    spec = validate(spec)
    if spec.get('kind')=='reviewed_markdown':raise ValueError('独立评审须由异步评审器执行')
    if spec.get('kind')=='learning':
        from .learning import check as learning_check
        return learning_check(spec,outputs)
    if spec.get('kind')=='python_unittest':raise ValueError('Python 验收须由异步隔离验证器执行')
    errors = []; checks = []; raw = None
    target = Path(outputs).joinpath(*spec['path'].split('/')[1:])
    try:
        check_no_links(target)
        if not target.is_file():
            raise ValueError('指定文件不存在')
        if target.stat().st_size > MAX_BYTES:
            raise ValueError('文件超过 256 KiB 检查上限')
        raw = target.read_bytes()
        if len(raw) > MAX_BYTES:
            raise ValueError('文件超过 256 KiB 检查上限')
        text = raw.decode('utf-8-sig')
        if not text.strip():
            raise ValueError('文件为空')
        checks.append({'name': '文件存在且为非空 UTF-8', 'status': 'PASS'})
        found = set(); fence = None
        for line in text.splitlines():
            match = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
            if match:
                run, tail = match.groups()
                if fence is None:
                    fence = run
                elif run[0] == fence[0] and len(run) >= len(fence) and not tail.strip():
                    fence = None
                continue
            if fence is not None:
                continue
            heading = re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)\s*$', line)
            if heading:
                title = re.sub(r'[ \t]+#+[ \t]*$', '', heading[2])
                found.add(heading[1] + ' ' + title)
        for heading in spec['headings']:
            ok = heading in found
            checks.append({'name': heading, 'status': 'PASS' if ok else 'FAIL'})
            if not ok:
                errors.append('缺少标题：' + heading)
    except (OSError, UnicodeError, ValueError, ToolFailure) as exc:
        # No arbitrary filesystem exception strings or file contents enter the UI.
        message = str(exc) if type(exc) is ValueError else '文件无法安全读取或不是 UTF-8'
        errors.append(message)
        checks.append({'name': '文件存在且为非空 UTF-8', 'status': 'FAIL'})
    return {'passed': not errors, 'status': 'FAIL' if errors else 'PASS', 'errors': errors, 'checks': checks,
            'scope': SCOPE, 'spec': spec, 'sha256': hashlib.sha256(raw).hexdigest() if raw is not None else None}


def not_run(spec):
    if spec.get('kind')=='reviewed_markdown':
        from .review import not_run as review_not_run
        return review_not_run(spec,'本轮尚未正常完成独立评审，不认证通过')
    if spec.get('kind')=='learning':
        from .learning import SCOPE as learning_scope
        return {'passed':False,'status':'NOT_RUN','errors':[],'checks':[],'scope':learning_scope,
                'reason':'学习轮未正常结束，不提交评分或通过记录'}
    return {'passed': False, 'status': 'NOT_RUN', 'errors': [], 'checks': [], 'scope': ('隔离副本中的冻结 Python unittest，不代表通用业务正确性' if spec.get('kind')=='python_unittest' else SCOPE),
            'spec': spec, 'reason': '模型尚未正常结束；不将取消、暂停或执行失败标成验收通过'}


def chat_task(spec=None):
    from dataclasses import replace
    from .tasks import get_task
    spec = validate(spec)
    base = get_task('chat')
    if spec is None:
        return base
    if spec.get('kind') in {'python_unittest','reviewed_markdown'}:return replace(base,delivery=spec)
    return replace(base, delivery=spec, checker=lambda inputs, outputs, baseline: check(spec, outputs))
