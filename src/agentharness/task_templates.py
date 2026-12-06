"""Business task templates for the workbench.

Templates are product metadata (label/goal hint/artifact hint). They do not
change the capability policy or the model loop; tool-layer work stays separate.
"""

TEMPLATES = {
    'solution-scout': {
        'label': 'AI 方案评估与 PoC',
        'description': '调研业务问题、评估方案、读资料、做可运行 PoC，并输出决策报告。',
        'goal_hint': '例如：评估跨境电商客服是否适合引入 AI，比较方案并做一个可运行原型。',
        'artifact_hint': '建议交付 decision.md、poc/、sources.md；未验证项必须列出。',
    },
    'free-task': {
        'label': '通用任务',
        'description': '不限定业务的本地研究/文件任务；仍使用同一套 Harness 边界。',
        'goal_hint': '描述你要完成的结果、可用资料和验收标准。',
        'artifact_hint': '按任务需要创建产物；不要虚构未运行的结果。',
    },
}


def template_spec(name):
    if not isinstance(name, str) or name not in TEMPLATES:
        raise ValueError('Unknown task template')
    return {'id': name, **TEMPLATES[name]}


def template_list():
    return [{'id': key, **value} for key, value in TEMPLATES.items()]
