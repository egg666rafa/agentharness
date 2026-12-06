"""Deterministic disposition, not model-selected retries. No automatic side-effect retries."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorDecision:
    category: str
    action: str  # repair | stop


def classify_error(code):
    if code in {'search_unavailable','web_source_unavailable'}:
        return ErrorDecision('availability', 'repair')
    if code in {'invalid_arguments', 'unknown_tool', 'not_found', 'already_exists', 'result_limit', 'output_limit', 'command_failed', 'source_not_read', 'stale_file', 'edit_no_match', 'edit_ambiguous', 'no_change', 'patch_no_match', 'patch_ambiguous', 'trash_full', 'stale_snapshot', 'browser_session_lost', 'vision_unavailable'}:
        return ErrorDecision('correctable', 'repair')
    if code in {'path_denied', 'permission_denied'}:
        return ErrorDecision('authorization', 'stop')
    if code in {'input_limit', 'tool_timeout'}:
        return ErrorDecision('resource', 'stop')
    if code in {'cancelled', 'not_started'}:
        return ErrorDecision('cancellation', 'stop')
    # Unknown failures fail closed, rather than looping on a new unclassified error.
    return ErrorDecision('execution', 'stop')


def recovery_scope(code, category, action):
    """Who may act next, not a claim that the model knows how to fix it."""
    if code in {'tool_timeout', 'command_failed'}:
        return 'inspect_actual_result' if action=='repair' else 'operator_or_diagnosis'
    if category=='availability' or code in {'vision_unavailable', 'browser_session_lost'}:
        return 'authorized_alternative_or_operator'
    if action=='stop':return 'operator_or_diagnosis'
    return 'model_correct_input_or_strategy'
