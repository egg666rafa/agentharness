import './run-progress.css';
export type Supplement={id:string;text:string;status:string;label:string;queued_at?:string;first_call:number|null};
export type ResultView={kind:string;status:string;label:string;scope:string;target:string|null;review_status:string|null};
export type Progress={result?:ResultView;skill_checks?:{call_id:string;status:string;path:string|null;scope:string}[];skill_checks_total?:number;phase:string;label:string;tool:string|null;reason:string|null;
 counts:{succeeded:number;failed:number;not_started:number};reads:string[];writes:string[];reads_total:number;writes_total:number;
 failures:{tool:string;code:string}[];supplements:Supplement[];can_supplement:boolean;
 context:null|{before:number;after:number;method:string;compactions:number;archives:number;spilled:number};
 execution?:null|{generation:number;status:string;image_id:string;work_preserved:boolean;replacements:number};
 resume:{available:boolean;note:string|null;budget_required?:boolean;can_replace_execution?:boolean};limits:{max_model_calls?:number;max_tool_calls?:number;max_seconds?:number;total_output_tokens?:number};
 elapsed_seconds:number;output_charged:number;model_calls:number;tool_calls:number;resume_count:number;
 last_retry:null|{error:string;retry:number;max_retries:number;delay_seconds:number}};
export function RunProgress({progress,stopped,onReuse}:{progress?:Progress;stopped:boolean;onReuse:(text:string)=>void}){
 if(!progress)return null;
 const p=progress;
 return <section className={'run-progress '+(stopped?'settled':'ongoing')} aria-label="运行过程">
  {!stopped&&<div className="progress-now" role="status"><span className="progress-dot"/>{p.label}{p.tool&&<code>{p.tool}</code>}</div>}
  {p.supplements.length>0&&<div className="supplement-list" aria-label="本轮补充要求">{p.supplements.map(s=><div className={'supplement '+s.status} key={s.id}><strong>补充当前任务 · {s.label}</strong><p>{s.text}</p>{['not_applied','received_not_sent'].includes(s.status)&&<button type="button" onClick={()=>onReuse(s.text)}>放入下一条消息草稿</button>}</div>)}<small>接收不撤销已完成操作；纳入请求不等于模型一定遵守，请核对实际结果。</small></div>}
  <details className="execution-detail"><summary>执行概况 · {p.counts.succeeded} 成功 · {p.counts.failed} 失败{p.counts.not_started>0?` · ${p.counts.not_started} 未完成/未启动`:''}</summary><div className="execution-body">
   <dl><div><dt>模型调用</dt><dd>{p.model_calls} / {p.limits.max_model_calls??'—'}</dd></div><div><dt>工具尝试</dt><dd>{p.tool_calls} / {p.limits.max_tool_calls??'—'}</dd></div><div><dt>累计时间快照</dt><dd>{p.elapsed_seconds} 秒 / {p.limits.max_seconds??'—'} 秒</dd></div><div><dt>输出预算计入</dt><dd>{p.output_charged} / {p.limits.total_output_tokens??'—'}</dd></div></dl>
   <p className="progress-explain">新消息有新预算；恢复同一轮继续累计；预算暂停需显式追加，不自动加时。输出用量未知时按预留量计入，不代表实际收费或精确 token 数。</p>
   {p.reads.length>0&&<div className="path-group"><strong>实际读过 {p.reads_total} 个文件</strong>{p.reads.map(x=><code key={x}>{x}</code>)}{p.reads_total>p.reads.length&&<small>仅展示前 {p.reads.length} 个，完整记录在工具轨迹中。</small>}</div>}
   {p.writes.length>0&&<div className="path-group"><strong>成功写入/变更 {p.writes_total} 个路径</strong>{p.writes.map(x=><code key={x}>{x}</code>)}</div>}
   {!!p.skill_checks?.length&&<div className="path-group"><strong>技能结构检查 · {p.skill_checks_total??p.skill_checks.length} 次</strong>{p.skill_checks.map((c,i)=><p key={c.call_id||i}>{c.path&&<code>{c.path}</code>} · {c.status==='PASS'?'结构与引用检查通过':c.status==='FAIL'?'结构与引用检查未通过':'检查调用失败'}<small>{c.scope}</small></p>)}{(p.skill_checks_total??0)>p.skill_checks.length&&<small>仅显示最近 {p.skill_checks.length} 次，完整记录见工具轨迹。</small>}</div>}
   {p.failures.length>0&&<div className="progress-failures">{p.failures.map((f,i)=><p key={i}>工具 {f.tool}：<code>{f.code}</code>（失败不会计入成功）</p>)}</div>}
   {p.context?<div className="context-status"><strong>上下文</strong><p>最近一次组装：{p.context.before} → {p.context.after} token（估算）</p><small>{p.context.method}</small><p>本轮压缩组装 {p.context.compactions} 次 · 可读归档 {p.context.archives} 份 · 本轮长结果转存 {p.context.spilled} 份</p><small>完整历史仍保留；归档可通过 read_context 读回，不是语义记忆库。</small></div>:<p className="progress-explain">尚无本轮上下文组装记录。</p>}
   {p.last_retry&&<p>最近重试记录：{p.last_retry.error} · {p.last_retry.retry}/{p.last_retry.max_retries}，等待 {p.last_retry.delay_seconds} 秒；不重放已完成工具。</p>}
   {p.execution&&<p>执行环境第 {p.execution.generation} 代 · {p.execution.status} · 已替换 {p.execution.replacements} 次；任务状态与 work 文件在环境外持久保存。</p>}
   {p.resume_count>0&&<p>本轮已恢复 {p.resume_count} 次，以上次数包含恢复前的使用量。</p>}
  </div></details>
 </section>
}
