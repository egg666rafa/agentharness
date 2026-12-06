"""Explicit structural/citation checks, NOT a semantic judge for arbitrary documents."""
import re
from .tools import snapshot, check_no_links

DOCUMENT_PROMPT = """阅读 inputs 中用户主动提供的文本，按用户自然语言要求完成文档分析。
如没有其他要求，给出中文摘要、重点与待确认问题。只能使用授权文件工具，不运行命令。
必须先读取资料再作答，引用使用 inputs/文件名:实际行号，不编造原文。
创建 outputs/report.md，第一行以 # 开头。最终简短说明产物位置和未解决问题。
输入只读，已有输出不得覆盖。用户补充要求若与已完成产物冲突，请说明并新建另一个 Markdown，
不要声称修改了不可覆盖的文件。验收程序仅检查文件/引用有效性，不能证明你的语义结论正确。
"""

def check_document(inputs, outputs, baseline):
    errors = []
    if snapshot(inputs) != baseline:
        errors.append('inputs_changed')
    report = outputs/'report.md'
    check_no_links(report)
    if not report.is_file():
        errors.append('missing_report_artifact')
    else:
        text = report.read_text(encoding='utf-8')
        if not text.startswith('# ') or len(text.strip()) < 20:
            errors.append('report_requires_heading_and_content')
        citations = re.findall(r'inputs/([^\s:`\[\]<>]+):(\d+)', text)
        if not citations:
            errors.append('missing_source_citation')
        for name, number in citations:
            if name not in baseline:
                errors.append('unknown_citation_file')
                continue
            lines = (inputs/name).read_text(encoding='utf-8').splitlines()
            if not 1 <= int(number) <= len(lines):
                errors.append('citation_line_out_of_range')
    return {'passed': not errors, 'errors': sorted(set(errors)),
            'scope': '结构/文件存在、输入未变、引用文件及行号有效；不验证摘要/观点语义正确性，需人工验收'}
