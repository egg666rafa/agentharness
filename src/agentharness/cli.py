import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import uuid
from .tasks import get_task, TASKS
from .control import request_cancel, RunPaused
from .context import ContextSettings
from .persistence import load_checkpoint
from .isolation import isolation_status
from .config import Limits, ModelConfig, PROFILE_DEFAULTS, save_profile, use_config_file
from .sandbox import DockerSandbox, DEFAULT_IMAGE
from .provider import ChatCompletionsProvider, ProviderFailure, make_provider
from .runtime import Runtime
from .tools import ToolFailure


def root_dir():
    return Path(__file__).resolve().parents[2]


def event_line(event):
    if event['type'] in {'model_request', 'model_retry_scheduled', 'sandbox_preparing', 'sandbox_ready', 'tool_started', 'state', 'run_finished'}:
        fields = [f"{k}={event[k]}" for k in ('state', 'call', 'tool', 'reason', 'retry', 'error') if k in event]
        print(f"[{event['seq']:03d}] {event['type']} " + ' '.join(fields), flush=True)


def progress_callback(pause_after=None):
    if pause_after is not None and pause_after<1:
        raise ValueError('Pause count must be positive')
    count=0
    def callback(event):
        nonlocal count
        event_line(event)
        if event['type']=='tool_result':
            count+=1
            if pause_after and count>=pause_after:
                raise RunPaused()
    return callback


async def resume_run(args):
    data=load_checkpoint(Path(args.run_dir))
    if not data['live']:
        raise ValueError('Offline test-double checkpoint cannot be resumed with a real provider')
    saved=data['model_config']
    profile=args.profile or next((name for name,value in PROFILE_DEFAULTS.items() if value['base_url']==saved.get('base_url')),None)
    if profile is None:
        raise ValueError('Checkpoint has no authorized provider profile')
    config=ModelConfig.from_environment(model=saved.get('model'),base_url=saved.get('base_url'),profile=profile)
    config=ModelConfig(**saved)
    if config.base_url!=PROFILE_DEFAULTS[profile]['base_url']:
        raise ValueError('Choose the original API profile for resume')
    provider=make_provider(config,config.key(profile=profile),chat_factory=ChatCompletionsProvider)
    try:
        runtime=Runtime.from_checkpoint(provider,Path(args.run_dir),model_config=asdict(config),
            on_event=progress_callback(args.pause_after_tools),retry_pending_write=args.retry_pending_write)
        result=await runtime.run()
    finally:
        await provider.close()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['state']=='COMPLETED' else 3 if result['state']=='PAUSED' else 1


async def execute(args):
    config = ModelConfig.from_environment(model=args.model, base_url=args.base_url, profile=args.profile)
    from dataclasses import replace
    config=replace(config, reasoning_effort=args.reasoning_effort if args.reasoning_effort is not None else config.reasoning_effort,
                   reasoning_protocol=args.reasoning_protocol if args.reasoning_protocol is not None else config.reasoning_protocol)
    key = config.key(profile=args.profile)  # Before creating a run; no pretend Live evidence without a key.
    limits = Limits(max_steps=args.max_calls, max_model_calls=args.max_calls, max_seconds=args.max_seconds,
                    request_timeout=args.request_timeout, max_output_tokens=args.max_output_tokens,
                    total_output_tokens=args.total_output_tokens, max_tool_calls=args.max_tool_calls,
                    max_context_estimated_tokens=args.context_tokens)
    inputs = (root_dir()/'demos'/args.case/'inputs') if args.command == 'demo' else Path(args.inputs)
    run_dir = Path(args.run_dir) if args.run_dir else root_dir()/'runs'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    task_name = ("release-audit" if args.case == "audit" else "inventory") if args.command == "demo" else args.task
    print(json.dumps({"run_dir": str(run_dir.absolute()), "task_id": task_name}, ensure_ascii=False), flush=True)
    provider = make_provider(config,key,chat_factory=ChatCompletionsProvider)
    try:
        result = await Runtime(provider, inputs, run_dir, limits, asdict(config), on_event=progress_callback(args.pause_after_tools), task=get_task(task_name),
                               sandbox=DockerSandbox(args.sandbox_image) if args.sandbox else None,
                               model_retries=args.model_retries, instruction=args.instruction,
                               repeat_tool_reminder=args.repeat_tool_reminder,
                               context_settings=ContextSettings(enabled=not args.no_compaction,
                                   spill_chars=args.spill_chars,trigger_tokens=args.compact_at,
                                   offload_tool_inputs=not args.no_tool_input_offload)).run()
    finally:
        await provider.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['state'] == 'COMPLETED' else 3 if result['state']=='PAUSED' else 1


async def show_models(profile=None):
    config = ModelConfig.from_environment(profile=profile)
    provider = make_provider(config,config.key(profile=profile),chat_factory=ChatCompletionsProvider)
    try:
        ids = await asyncio.wait_for(provider.list_models(timeout=15), timeout=15)
    except asyncio.TimeoutError:
        raise ProviderFailure("provider_timeout") from None
    finally:
        await provider.close()
    print(json.dumps({"base_url": config.base_url, "configured_model": config.model,
                      "configured_model_in_list": config.model in ids, "models": ids,
                      "note": "Model listing is metadata, not proof of tool calling support; no completion requested"},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='AgentHarness S3: bounded file tasks, context and checkpoint recovery')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('demo', 'run'):
        p = commands.add_parser(name)
        if name == 'demo':
            p.add_argument('--case', choices=('a', 'b', 'audit'), required=True)
        else:
            p.add_argument('--inputs', required=True, help='Dedicated input directory matching the selected task format')
            p.add_argument('--task', choices=tuple(TASKS), default='inventory')
        p.add_argument('--config',help='Explicit read-only private model configuration for this invocation')
        p.add_argument('--model', help='Exact provider model ID; defaults to AGENTHARNESS_MODEL')
        p.add_argument('--base-url', help='Authorized endpoint; defaults to AGENTHARNESS_BASE_URL')
        p.add_argument('--profile', choices=tuple(PROFILE_DEFAULTS), help='Explicit endpoint/model/key profile; never fallback to the other provider')
        p.add_argument('--reasoning-effort',choices=('off','low','high','max'),default=None)
        p.add_argument('--reasoning-protocol',choices=('none','deepseek','responses'),default=None,help='Explicit provider protocol')
        p.add_argument('--repeat-tool-reminder',action='store_true',help='Advisory identical-call and unchanged-observation detection')
        p.add_argument('--sandbox', action='store_true', help='Enable run_command ONLY after a real container probe')
        p.add_argument('--sandbox-image', default=DEFAULT_IMAGE, help='Existing local Python image; never pulled implicitly')
        p.add_argument('--model-retries', type=int, choices=range(4), default=3, help='Retries of the same transiently failed model request; all attempts count toward budgets')
        p.add_argument('--run-dir')
        p.add_argument('--instruction', help='Additional operator constraint, preserved verbatim across compaction/resume')
        p.add_argument('--no-compaction',action='store_true',help='Baseline: send full history and stop at context budget')
        p.add_argument('--no-tool-input-offload', action='store_true', help='Keep full historical tool inputs in model requests')
        p.add_argument('--context-tokens',type=int,default=24000,help='Estimated input + reserved output budget')
        p.add_argument('--compact-at',type=int,default=12000,help='Estimated compaction trigger; not exact tokenization')
        p.add_argument('--spill-chars',type=int,default=4000)
        p.add_argument('--pause-after-tools',type=int,help='Operator demo: pause after N durable tool results')
        p.add_argument('--max-calls', type=int, default=12)
        p.add_argument('--max-tool-calls', type=int, default=40)
        p.add_argument('--max-seconds', type=float, default=180)
        p.add_argument('--request-timeout', type=float, default=45)
        p.add_argument('--max-output-tokens', type=int, default=4000)
        p.add_argument('--total-output-tokens', type=int, default=16000)
    p = commands.add_parser('web',help='Loopback-only local task workbench; no Docker or hosted service')
    p.add_argument('--port',type=int,default=8765)
    p.add_argument('--legacy',action='store_true',help='Deprecated upload/task workbench; retained for existing workflows, not extended')
    p.add_argument('--max-concurrent-tasks',type=int,choices=range(1,5),default=2,help='Independent session slots (1-4); each session stays serial')
    p.add_argument('--config',help='Explicit read-only private model configuration; never copied to storage or sent to the browser')
    p.add_argument('--storage',help='Explicit chat state directory; use a separate D/E-drive directory for isolated feature trials')
    p.add_argument('--workbench-config',help='Opt in to Vue model orchestration with a host-owned model/channel configuration; requires --storage')
    p.add_argument('--learning-resources',action='store_true',help='Enable opt-in skills and project semantic knowledge; no automatic model calls')
    p.add_argument('--execution-image',help='Explicitly validate an existing local Docker image for session work commands; no pull or host fallback')
    p = commands.add_parser('doctor')
    p.add_argument('--config',help='Check an explicit private model configuration without a model call')
    p.add_argument('--profile', choices=tuple(PROFILE_DEFAULTS))
    p = commands.add_parser('configure', help='Save a named project-only key with hidden input; preserve the other profile')
    p.add_argument('--profile', choices=tuple(PROFILE_DEFAULTS), required=True)
    p.add_argument('--model')
    p.add_argument('--default', action='store_true', help='Make this the default profile')
    p = commands.add_parser('sandbox-check', help='Run an actual isolated boundary self-test; no model API call or image pull')
    p.add_argument('--image', default=DEFAULT_IMAGE)
    commands.add_parser('isolation', help='Read-only isolation preflight; does not enable commands')
    p = commands.add_parser('work-check', help='Validate the real local work-copy container boundary; no API calls, pulls or server changes')
    p.add_argument('--image', default=DEFAULT_IMAGE, help='Existing local Python image; never downloaded automatically')
    p = commands.add_parser('cancel', help='Request cancellation; terminal summary acknowledges it')
    p.add_argument('--run-dir', required=True)
    p = commands.add_parser('models', help='Query available model IDs using the dedicated key; no completion')
    p.add_argument('--config',help='Explicit read-only private model configuration')
    p.add_argument('--profile', choices=tuple(PROFILE_DEFAULTS))
    p = commands.add_parser('resume',help='Continue the same file-only run using its S3 checkpoint')
    p.add_argument('--config',help='Credential source only; frozen endpoint/model/reasoning remain unchanged')
    p.add_argument('--run-dir',required=True)
    p.add_argument('--profile',choices=tuple(PROFILE_DEFAULTS))
    p.add_argument('--retry-pending-write',action='store_true',help='Explicitly authorize retry ONLY if pending create target is absent; never overwrite partial files')
    p.add_argument('--pause-after-tools',type=int)
    p = commands.add_parser('chat',help='Interactive terminal chat; existing batch commands are unchanged')
    p.add_argument('--profile',choices=('daily','eval'),help='New sessions default to daily; resumed sessions keep their profile')
    p.add_argument('--resume',nargs='?',const='',metavar='SESSION_ID',help='Continue last session if no ID is supplied')
    p.add_argument('--storage',help='Session ledger directory (default: runs/chat-cli)')
    p.add_argument('--workspace',help='Explicit workspace binding for a new session')
    p.add_argument('--execution-image',help='Opt in to the existing isolated work-copy backend after self-check')
    p.add_argument('--config',help='Explicit read-only private model configuration for this invocation')
    p = commands.add_parser('dual-chat', help='Read-only Planner followed by a fixed-model terminal Executor')
    p.add_argument('--run-dir', required=True, help='New isolated run directory, or existing one with --resume')
    p.add_argument('--task', required=True, help='Initial task, or a new user message when resuming')
    p.add_argument('--budget-usd', help='Shared estimated USD ceiling, at most 0.35; no budgeted resume')
    p.add_argument('--observer', action='store_true', help='One read-only correction attempt; requires a new budgeted dual trial')
    p.add_argument('--executor-only', action='store_true', help='Single official-model comparison without Planner')
    p.add_argument('--planner-profile', choices=('daily','eval'))
    p.add_argument('--executor-profile', choices=('daily','eval'))
    p.add_argument('--planner-config', help='Explicit private configuration for the Planner')
    p.add_argument('--executor-config', help='Explicit private configuration for the Executor')
    p.add_argument('--workspace', help='Authorized source to copy into the Executor work copy only')
    p.add_argument('--execution-image', help='Enable sandboxed commands with terminal approval for the Executor')
    p.add_argument('--resume', action='store_true', help='Continue the existing Executor session, without re-planning')
    p = commands.add_parser('chat-api',help='Loopback-only read-only-tool SSE chat API')
    p.add_argument('--profile', choices=('daily','eval'), default='daily')
    p.add_argument('--port', type=int, default=8781)
    p.add_argument('--storage', help='Separate API ledger (default: runs/chat-api)')
    p.add_argument('--config', help='Explicit read-only private model configuration')
    p = commands.add_parser('status',help='Read checkpoint state/counters without a model request')
    p.add_argument('--run-dir',required=True)
    p = commands.add_parser('check')
    p.add_argument('--run-dir', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'chat':
            from .chat_cli import run_chat
            with use_config_file(args.config):
                return asyncio.run(run_chat(args,root_dir()/'runs'/'chat-cli'))
        if args.command == 'dual-chat':
            from .dual_chat import main as run_dual_chat
            return run_dual_chat(args)
        if args.command == 'chat-api':
            from .chat_api import serve
            with use_config_file(args.config):
                return serve(Path(args.storage) if args.storage else root_dir()/'runs'/'chat-api',
                             profile=args.profile, port=args.port)
        if args.command == 'web':
            if args.legacy:
                if args.execution_image or args.max_concurrent_tasks!=2 or args.learning_resources or args.storage or args.config or args.workbench_config:raise ValueError('execution/concurrency options are only supported by the chat workbench')
                from .web import serve
            else:
                from .chat_web import serve
                if args.workbench_config and not args.storage:raise ValueError('Explicit --storage is required with --workbench-config')
                with use_config_file(args.config):
                    return serve(args.port,execution_image=args.execution_image,max_concurrent_tasks=args.max_concurrent_tasks,learning_resources_enabled=args.learning_resources,storage=args.storage,**({'workbench_config':args.workbench_config} if args.workbench_config else {}))
            return serve(args.port)
        if args.command == 'status':
            data=load_checkpoint(Path(args.run_dir))
            summary_path=Path(args.run_dir)/'summary.json'
            summary=json.loads(summary_path.read_text(encoding='utf-8')) if summary_path.is_file() else {}
            print(json.dumps({'checkpoint_phase':data['phase'],'checkpoint_state':data['state'],
                'last_summary_state':summary.get('state'),'task_id':data['task_id'],
                'model_calls':data['calls'],'tool_calls':data['tool_calls'],
                'resume_count':data['resume_count'],'note':'A RUNNING checkpoint can outlive its process; not a liveness assertion'},ensure_ascii=False,indent=2))
            return 0
        if args.command == 'resume':
            with use_config_file(args.config):
                return asyncio.run(resume_run(args))
        if args.command == 'configure':
            import getpass
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                try:
                    key = getpass.getpass('API key (hidden input): ')
                except getpass.GetPassWarning:
                    raise ValueError('Hidden key input unavailable; use your own interactive terminal or a dedicated provider environment key') from None
            result = save_profile(args.profile, key, model=args.model, make_default=args.default)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'sandbox-check':
            sandbox = DockerSandbox(args.image)
            result = asyncio.run(sandbox.prepare())
            print(json.dumps({'status':'PASS', **result, 'model_api':'NOT_RUN'}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'work-check':
            from .isolation import check_work_execution
            result = asyncio.run(check_work_execution(root_dir(), args.image))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['status'] == 'PASS' else 2
        if args.command == 'isolation':
            print(json.dumps(isolation_status(), ensure_ascii=False, indent=2))
            return 2  # Metadata alone does not validate container execution; use sandbox-check.
        if args.command == 'cancel':
            print(json.dumps(request_cancel(args.run_dir), ensure_ascii=False, indent=2))
            return 0
        if args.command == 'doctor':
            with use_config_file(args.config):
                config = ModelConfig.from_environment(profile=args.profile)
                try:
                    config.key(profile=args.profile)
                    configured = True
                except ValueError:
                    configured = False
            print(json.dumps({"python": sys.version.split()[0], "key_configured": configured,
                              "live": "NOT_RUN", "reason": "Doctor does not call the model", "provider": asdict(config)}, ensure_ascii=False, indent=2))
            return 0 if configured else 2
        if args.command == 'models':
            with use_config_file(args.config):
                return asyncio.run(show_models(args.profile))
        if args.command == 'check':
            run_dir = Path(args.run_dir)
            summary = json.loads((run_dir/'summary.json').read_text(encoding='utf-8'))
            baseline = json.loads((run_dir/'input_hashes.json').read_text(encoding='utf-8'))
            result = get_task(summary.get('task_id', 'inventory')).checker(Path(summary['inputs']), run_dir/'artifacts', baseline)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result['passed'] else 1
        with use_config_file(args.config):
            return asyncio.run(execute(args))
    except ProviderFailure as exc:
        print("Provider request failed: " + exc.code + "; check endpoint, exact model ID, and token permissions", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('Interrupted; inspect status/checkpoint before explicitly resuming a file-only S3 run.', file=sys.stderr)
        return 130
    except (ValueError, OSError, ToolFailure) as exc:
        # Only explicit local validation messages; never format provider exceptions.
        message = str(exc) if isinstance(exc, (ValueError, ToolFailure)) else 'Local file operation failed; inspect input/run paths'
        print(message, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
