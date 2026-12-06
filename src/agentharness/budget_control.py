"""Explicit operator grants, never model-controlled budget expansion."""
from dataclasses import asdict
from .config import Limits

BUDGET_REASONS = {'step_budget', 'model_call_budget', 'tool_call_budget',
                  'wall_time_budget', 'output_token_budget', 'recovery_budget'}
EXTEND_FIELDS = ('max_steps', 'max_model_calls', 'max_tool_calls', 'max_seconds', 'total_output_tokens')
MAX_GRANTS = 3


def eligible(checkpoint):
    return (checkpoint.get('pause_on_budget') is True and checkpoint.get('state') == 'PAUSED'
            and checkpoint.get('reason') in BUDGET_REASONS
            and checkpoint.get('phase') in {'ready', 'model_received'}
            and checkpoint.get('task_id') == 'chat' and not checkpoint.get('delivery'))


def make_grant(checkpoint, initial_limits, request_id):
    if not eligible(checkpoint):raise ValueError('当前不是可追加预算的安全暂停点')
    saved = checkpoint.get('budget_grants', [])
    if len(saved) >= MAX_GRANTS:raise ValueError('本轮已用完3次显式追加，请另开任务')
    current = asdict(Limits(**checkpoint['limits']))
    base = asdict(Limits(**initial_limits))
    increased = dict(current)
    for field in EXTEND_FIELDS:increased[field] += base[field]
    return {'request_id': request_id, 'checkpoint_saved_at': checkpoint['saved_at'],
            'from_limits': current, 'to_limits': increased}


def apply_grants(checkpoint, requested):
    saved = checkpoint.get('budget_grants', [])
    if requested is None:return Limits(**checkpoint['limits']), saved, []
    if not isinstance(requested, list) or len(requested)>MAX_GRANTS or requested[:len(saved)]!=saved:
        raise ValueError('追加预算收据链不一致')
    pending = requested[len(saved):]
    if len(pending)>1:raise ValueError('每个暂停检查点只能有一次未消费的预算授权')
    current = asdict(Limits(**checkpoint['limits']))
    for grant in pending:
        if (not eligible(checkpoint) or grant.get('checkpoint_saved_at')!=checkpoint['saved_at']
                or grant.get('from_limits')!=current):
            raise ValueError('预算授权对应的检查点已改变')
        increased = asdict(Limits(**grant['to_limits']))
        if any((increased[k]<=current[k] if k in EXTEND_FIELDS else increased[k]!=current[k]) for k in current):
            raise ValueError('追加预算不能改变单次限制或修复/权限边界')
        current = increased
    return Limits(**current), list(requested), pending
