"""One shared provider-error taxonomy for evaluation, never exception bodies."""
PROVIDER_ERROR_REASONS = frozenset({
    'connection', 'provider_timeout', 'authentication', 'authorization',
    'endpoint_or_model_not_found', 'rate_limit', 'http_error',
    'provider_protocol_or_client_error', 'malformed_response', 'returned_model_changed',
    'malformed_responses_reply', 'responses_request_not_completed', 'responses_expected_stream', 'responses_stream_error',
    'provider_returned_unselected_model', 'provider_returned_unselected_reasoning_effort',
    'request_rejected',
})

EVAL_BUDGET_REASONS = frozenset({'eval_cost_cap', 'eval_cost_wait_timeout'})

def execution_status(status, reason):
    if reason == 'eval_cost_wait_timeout':
        return 'BUDGET_STOP'
    return 'PROVIDER_ERROR' if reason == 'returned_model_changed' or status == 'AGENT_FAIL' and reason in PROVIDER_ERROR_REASONS else status
