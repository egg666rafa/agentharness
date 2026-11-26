"""One tool boundary: cancel -> allowlist -> arguments/paths -> execute -> error decision."""
from dataclasses import dataclass
import json
from .context import CONTEXT_SPEC
from .control import RunCancelled
from .execution import EXECUTION_SPECS
from .execution_contract import CommandExecutor
from .agent_control import CONTROL_SPECS,NAMES as CONTROL_NAMES
from .sandbox import COMMAND_SPEC, COMMAND_VALIDATOR
from .tools import ToolFailure
from .errors import classify_error, ErrorDecision, recovery_scope
from .tools import SPECS, StrictValidator, argument_feedback
from .policy import SUPPORTED_TOOLS
from .tool_contract import SOFT_PATH_RULES, correction
from .capabilities import CapabilityAdapters, CAPABILITY_SPECS, NAMES as CAPABILITY_NAMES


EXECUTION_VALIDATORS = {s['function']['name']: StrictValidator(s['function']['parameters']) for s in EXECUTION_SPECS}


@dataclass(frozen=True)
class DispatchOutcome:
    result: dict
    dispatched: bool
    error_action: str | None = None


class ToolDispatcher:
    def __init__(self, tools, policy, control, sandbox=None, context=None, execution: CommandExecutor | None=None, processes=None, agent_control=None):
        self.tools, self.policy, self.control = tools, policy, control
        self.sandbox = sandbox
        self.context = context
        self.execution = execution
        self.agent_control = agent_control
        self.execution_journal = None
        self.execution_operation = None
        self.observer = None
        self.processes = processes
        self.session_id = None
        self.capabilities = CapabilityAdapters(tools) if hasattr(tools, "hidden") else None

    @property
    def specs(self):
        specs = [s for s in getattr(self.tools,'specs',SPECS) if s['function']['name'] in self.policy.allowed_tools]
        # Keep advertisement aligned with execute_async: configured work-copy
        # execution owns run_command even if it is temporarily unavailable.
        if self.execution is None and self.sandbox and self.sandbox.ready and 'run_command' in self.policy.allowed_tools:
            specs.append(COMMAND_SPEC)
        if self.context and 'read_context' in self.policy.allowed_tools:
            specs.append(CONTEXT_SPEC)
        if self.execution and self.execution.ready and getattr(self.tools,'work_root',None):
            specs.extend(s for s in EXECUTION_SPECS if s['function']['name'] in self.policy.allowed_tools
                         and s['function']['name'] not in {item['function']['name'] for item in specs}
                         and (self.processes is not None or s['function']['name']=='run_command'))
        if self.observer:
            from .observer import RESPONSE_SPEC
            specs.append(RESPONSE_SPEC)
        if self.agent_control:
            specs.extend(s for s in CONTROL_SPECS if s['function']['name'] in self.policy.allowed_tools)
        if self.capabilities:
            specs.extend(s for s in CAPABILITY_SPECS if s["function"]["name"] in self.policy.allowed_tools
                         and (s["function"]["name"] != 'read_image' or self.capabilities.vision_available)
                         and (s["function"]["name"] != 'web_search' or self.capabilities.search.available))
        return [self._with_file_path_hint(item) for item in specs]

    def _with_file_path_hint(self, item):
        function = item['function']
        name = function['name']
        if name not in {'read_file', 'write_file'}:
            return item
        write = name == 'write_file'
        roots = self.policy.write_roots if write else self.policy.read_roots
        # Publish bounded, turn-specific file scopes, not physical mount paths.
        # Hints describe existing grants; execution still resolves and validates paths.
        scoped = (0 < len(roots) <= 8 and all(
            p.startswith(('inputs/', 'outputs/')) and len(p) <= 200 for p in roots))
        if not scoped and not write:
            return item
        hint = ' Use a full virtual path including its namespace, never a bare filename.'
        if scoped:
            granted = [p for p in roots if self.policy.allows_path(p, write=write)]
            hint += ' This run only grants these virtual path prefixes: ' + json.dumps(granted, ensure_ascii=False) + '.'
        else:
            hint += ' For example: outputs/report.md.'
        return {**item, 'function': {**function, 'description': function['description'] + hint}}

    @staticmethod
    def _outcome(result, dispatched, *, repair=False):
        if result['ok']:
            return DispatchOutcome(result, dispatched)
        error = result['error']
        local_preflight = error['code']=='path_denied' and error.get('rule') in SOFT_PATH_RULES
        decision = ErrorDecision('correctable','repair') if repair or local_preflight else classify_error(error['code'])
        result['error'] |= {'category': decision.category, 'action': decision.action, 'automatic_retry': False,
                           'recovery_scope':recovery_scope(result['error']['code'],decision.category,decision.action)}
        error['correction'] = correction(error, decision.action)
        return DispatchOutcome(result, dispatched, decision.action)

    @staticmethod
    def _execution_args(name, arguments):
        if not isinstance(arguments, str) or len(arguments) > 10000:
            raise ToolFailure('invalid_arguments', 'Expected bounded JSON arguments')
        try:
            args = json.loads(arguments)
        except (ValueError, RecursionError):
            raise ToolFailure('invalid_arguments', 'Arguments are not valid JSON') from None
        validator = EXECUTION_VALIDATORS[name]
        if not validator.is_valid(args):
            raise ToolFailure('invalid_arguments', argument_feedback(validator,args))
        return args

    def execute(self, name, arguments):
        if self.control.requested():
            return self._outcome({'ok':False,'error':{'code':'cancelled','message':'Not started: cancellation requested'}},False)
        if name not in self.policy.allowed_tools:
            code = 'permission_denied' if name in SUPPORTED_TOOLS else 'unknown_tool'
            return self._outcome({'ok':False,'error':{'code':code,'message':'Tool is not authorized'}},False)
        if name=='respond_to_observation' and self.observer:
            try:
                if not isinstance(arguments,str) or len(arguments)>2000:raise ValueError('Invalid observation response')
                data=self.observer.respond(json.loads(arguments))
                return self._outcome({'ok':True,'data':data},True)
            except (ValueError,RecursionError) as exc:
                return self._outcome({'ok':False,'error':{'code':'invalid_arguments','message':str(exc)[:240]}},False,repair=True)
        if name in CONTROL_NAMES and self.agent_control:
            try:
                if not isinstance(arguments,str) or len(arguments)>10000:raise ValueError('Expected bounded JSON control arguments')
                data=self.agent_control.execute(name,json.loads(arguments),self.agent_control.call_id)
                result={'ok':True,'data':data}
            except (ValueError,RecursionError) as exc:
                result={'ok':False,'error':{'code':'invalid_arguments','message':str(exc)[:240]}}
            except OSError:
                result={'ok':False,'error':{'code':'file_error','message':'Control record could not be persisted; no automatic retry'}}
            return self._outcome(result,True)
        if name in CAPABILITY_NAMES:
            return self._outcome({"ok":False,"error":{"code":"async_required","message":"Use the asynchronous Dispatcher boundary"}},False)
        if name=='read_context' and self.context:
            return self._outcome(self.context.read(arguments),True)
        if name in {'list_processes','process_status','read_process_output'}:
            dispatched = False
            try:
                args = self._execution_args(name, arguments)
                if self.processes is None:
                    raise ToolFailure('isolation_unavailable','Process registry unavailable; no action started')
                dispatched = True
                if name=='list_processes':
                    data = {'processes':self.processes.list(self.session_id)}
                elif name=='process_status':
                    data = self.processes.status(self.session_id,args['process_id'])
                else:
                    data = self.processes.read_output(self.session_id,args['process_id'],args['offset'],args['max_chars'])
                result = {'ok':True,'data':data}
            except ToolFailure as exc:
                result = {'ok':False,'error':exc.receipt()}
            return self._outcome(result,dispatched)
        result=self.tools.execute(name, arguments)
        repair=(hasattr(self.tools,'hidden') and name in {'read_file','read_artifact','glob_files','search_text'}
                and not result['ok'] and result['error']['code']=='input_limit')
        if repair:
            result['error']['message']+='；检查文件类型或缩小读取范围，也可改用已授权的文档/表格工具。'
        return self._outcome(result,True,repair=repair)

    async def execute_async(self, name, arguments, remaining):
        if name in CAPABILITY_NAMES:
            return await self._capability(name, arguments, remaining)
        if name in {'run_command','start_process'} and name in self.policy.allowed_tools and (self.execution is not None or name=='start_process'):
            return await self._run_isolated(name, arguments, remaining)
        if name=='stop_process' and name in self.policy.allowed_tools:
            return await self._process_async(name, arguments, remaining)
        if name != 'run_command' or name not in self.policy.allowed_tools:
            return self.execute(name, arguments)
        if self.control.requested():
            return self._outcome({'ok':False,'error':{'code':'cancelled','message':'Cancellation requested'}},False)
        dispatched = False
        try:
            if not self.sandbox or not self.sandbox.ready:
                raise ToolFailure('isolation_unavailable','No validated sandbox; no command started')
            if not isinstance(arguments,str) or len(arguments) > 10000:
                raise ToolFailure('invalid_arguments','Expected bounded JSON arguments')
            try:
                args = json.loads(arguments)
            except (ValueError,RecursionError):
                raise ToolFailure('invalid_arguments','Arguments are not valid JSON') from None
            if not COMMAND_VALIDATOR.is_valid(args):
                raise ToolFailure('invalid_arguments',argument_feedback(COMMAND_VALIDATOR,args))
            dispatched = True
            result = await self.control.wait(lambda:self.sandbox.execute(args,self.tools,remaining),
                                             min(args['timeout_seconds'],remaining))
        except RunCancelled:
            result = {'ok':False,'error':{'code':'cancelled','message':'Command cancelled; container cleanup attempted'}}
        except TimeoutError:
            result = {'ok':False,'error':{'code':'tool_timeout','message':'Command deadline reached; no new command started'}}
        except ToolFailure as exc:
            result = {'ok':False,'error':exc.receipt()}
        if self.sandbox is not None and self.sandbox.last_cleanup_confirmed is not None:
            result['container_cleanup_confirmed'] = self.sandbox.last_cleanup_confirmed
        return self._outcome(result,dispatched)

    async def _run_isolated(self, name, arguments, remaining):
        if self.control.requested():
            return self._outcome({'ok':False,'error':{'code':'cancelled','message':'Cancellation requested'}},False)
        dispatched = False
        try:
            args = self._execution_args(name, arguments)
            if not self.execution or not self.execution.ready or not getattr(self.tools,'work_root',None):
                raise ToolFailure('isolation_unavailable','No validated isolated work backend; no command started')
            if remaining <= 0:
                raise ToolFailure('tool_timeout','Run budget exhausted; no command started')
            if name=='start_process' and self.processes is None:
                raise ToolFailure('isolation_unavailable','Process registry unavailable; no process started')
            if self.execution_journal and self.execution_operation:
                self.execution_journal.running(self.execution_operation,min(args['timeout_seconds'],remaining) if name=='run_command' else 0)
            dispatched = True
            if name=='run_command':
                data = await self.control.wait(
                    lambda:(self.execution_journal.run(self.execution_operation,self.execution,args)
                            if self.execution_journal and self.execution_operation else
                            self.execution.run(args['command'],self.tools.work_root,args['timeout_seconds'])),
                    min(args['timeout_seconds'],remaining))
                confirmed = getattr(self.execution,'last_cleanup_confirmed',None)
                data['container_cleanup_confirmed'] = confirmed
                if confirmed is not True:
                    self.execution.ready = False
                    raise ToolFailure('sandbox_cleanup_failed','Container termination not confirmed; commands disabled')
                if data.get('exit_code') != 0:
                    result = {'ok':False,'error':{'code':'command_failed','message':'Isolated command exited nonzero'},'data':data}
                else:
                    result = {'ok':True,'data':data}
            else:
                result = {'ok':True,'data':await self.control.wait(lambda:self._start_process(args),min(30,remaining))}
        except RunCancelled:
            result = {'ok':False,'error':{'code':'cancelled','message':'Command cancelled; container cleanup attempted'}}
        except TimeoutError:
            result = {'ok':False,'error':{'code':'tool_timeout','message':'Command deadline reached; no new command started'}}
        except ToolFailure as exc:
            result = {'ok':False,'error':exc.receipt()}
        if name=='run_command' and dispatched:
            confirmed=getattr(self.execution,'last_cleanup_confirmed',None)
            result['container_cleanup_confirmed'] = confirmed
            if not result['ok'] and result['error']['code']=='tool_timeout' and confirmed is True:
                result['error']={'code':'command_failed','cause':'tool_timeout','message':'隔离命令超时，容器终止已确认；work 可能有部分改动。先检查当前文件，再自主选择修复方法，不会自动重放命令。'}
        outcome=self._outcome(result,dispatched)
        if self.execution_journal and self.execution_operation:
            self.execution_journal.complete(self.execution_operation,outcome.result,dispatched)
        return outcome

    async def _start_process(self,args):
        self.control.raise_if_requested()
        ownership=None
        if self.execution_journal and self.execution_operation:
            ownership={**self.execution_operation,'turn_id':self.execution_journal.turn}
        if ownership:
            return self.processes.start(self.session_id,args['command'],self.tools.work_root,args.get('timeout_seconds'),ownership=ownership)
        return self.processes.start(self.session_id,args['command'],self.tools.work_root,args.get('timeout_seconds'))

    async def _process_async(self,name,arguments,remaining):
        if self.control.requested():
            return self._outcome({'ok':False,'error':{'code':'cancelled','message':'Cancellation requested'}},False)
        dispatched = False
        try:
            args = self._execution_args(name,arguments)
            if self.processes is None:
                raise ToolFailure('isolation_unavailable','Process registry unavailable; no action started')
            if remaining <= 0:
                raise ToolFailure('tool_timeout','Run budget exhausted; stop not started')
            dispatched = True
            result = {'ok':True,'data':await self.control.wait(lambda:self.processes.stop(self.session_id,args['process_id']),min(15,remaining))}
        except RunCancelled:
            result = {'ok':False,'error':{'code':'cancelled','message':'Stop cancelled; cleanup may be uncertain'}}
        except TimeoutError:
            result = {'ok':False,'error':{'code':'tool_timeout','message':'Stop deadline reached; inspect process state'}}
        except ToolFailure as exc:
            result = {'ok':False,'error':exc.receipt()}
        return self._outcome(result,dispatched)


    async def _capability(self, name, arguments, remaining):
        if self.control.requested():
            return self._outcome({'ok':False,'error':{'code':'cancelled','message':'Not started: cancellation requested'}},False)
        if name not in self.policy.allowed_tools:
            return self._outcome({'ok':False,'error':{'code':'permission_denied','message':'Tool is not authorized'}},False)
        dispatched=False
        try:
            if not self.capabilities:
                raise ToolFailure('feature_unavailable','Capability requires scoped workspace tools')
            args=self.capabilities.parse(name,arguments)
            if remaining<=0:
                raise ToolFailure('tool_timeout','Run budget exhausted; tool not started')
            dispatched=True
            data=await self.control.wait(lambda:self.capabilities.execute(name,args),min(30,remaining))
            result={'ok':True,'data':data}
        except RunCancelled:
            result={'ok':False,'error':{'code':'cancelled','message':'Capability cancelled; active request/parser closed'}}
        except TimeoutError:
            if name=='browser_navigate' and self.capabilities:
                # Only navigation is read-only. Await cleanup before allowing a different tool.
                await self.capabilities.close()
                result={'ok':False,'error':{'code':'web_source_unavailable','message':'浏览器导航超时，浏览器已关闭；没有自动重放。可选择其他已授权工具/来源，或说明证据缺口。'}}
            elif name=='web_fetch':
                if self.capabilities:
                    from .public_web import public_url
                    self.capabilities.web_failures[str(public_url(args['url']))]='tool_timeout'
                result={'ok':False,'error':{'code':'web_source_unavailable','message':'公开来源读取超时，网络/解析工作已停止；不要重复此来源，可换来源或解释证据不足。'}}
            else:
                result={'ok':False,'error':{'code':'tool_timeout','message':'Capability deadline reached; parser/network work stopped'}}
        except ToolFailure as exc:
            if name=='browser_navigate' and exc.code in {'browser_unavailable','browser_sandbox_unavailable'}:
                await self.capabilities.close()
                result={'ok':False,'error':{'code':'web_source_unavailable','cause':exc.code,'message':exc.message+'；没有不安全浏览器回退。可选择其他已授权工具。'}}
            else:result={'ok':False,'error':exc.receipt()}
        except (OSError,ValueError,KeyError,TypeError,RecursionError):
            result={'ok':False,'error':{'code':'capability_failed','message':'Capability failed safely; raw internal/network details suppressed'}}
        if name.startswith('browser_') and not result['ok'] and result['error']['code'] in {'cancelled','tool_timeout'}:
            await self.capabilities.close()
        repair=(not result['ok'] and result['error']['code'] in {
                'tool_timeout','input_limit','unsupported_format','document_no_text','invalid_document',
                'capability_failed','feature_unavailable'} and not (
                    name in {'browser_click','browser_fill','browser_screenshot'} and result['error']['code']=='tool_timeout'))
        if repair:
            # Keep the original failure code; only its disposition changes after teardown.
            result['error']['message']+='；当前操作已返回。检查现有结果，修正参数、缩小输入或改用其他已授权工具；不要原样重复或声称完成。'
        return self._outcome(result,dispatched,repair=repair)
