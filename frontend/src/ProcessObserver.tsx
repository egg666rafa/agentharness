import type {ObserverContract,Turn} from './types';
export function ObserverOptions({value,onChange,disabled}:{value:ObserverContract|null;onChange:(v:ObserverContract|null)=>void;disabled:boolean}){
 return <section className="delivery-options" aria-label="过程观察设置"><label className="delivery-toggle"><input type="checkbox" aria-label="过程观察员" checked={!!value} disabled={disabled} onChange={e=>onChange(e.target.checked?{goal:'',criteria:[''],non_goals:''}:null)}/>过程观察员 <small>运行中反馈 · 可选 · 仅下一条任务</small></label>{value&&<div className="delivery-fields">
 <p>固定结果，不固定实现路线。开发过程中可更新阶段计划；程序在计划变化、首次产物、连续失败或积累新观察时触发只读检查。</p>
 <label>任务目标<textarea aria-label="观察任务目标" rows={2} maxLength={2000} disabled={disabled} value={value.goal} placeholder="例如：实现可暂停、可恢复的文件处理流程" onChange={e=>onChange({...value,goal:e.target.value})}/></label>
 <label>可观察完成条件（每行一条，1–6 条）<textarea aria-label="观察完成条件" rows={3} maxLength={2406} disabled={disabled} value={value.criteria.join('\n')} placeholder={'正常输入产生预期文件\n中断恢复后不重复写入，保留验证记录'} onChange={e=>onChange({...value,criteria:e.target.value.split('\n')})}/></label>
 <label>明确不做（选填）<textarea aria-label="观察不做事项" rows={2} maxLength={1000} disabled={disabled} value={value.non_goals} placeholder="例如：不增加云服务；技术选型由探索结果决定" onChange={e=>onChange({...value,non_goals:e.target.value})}/></label>
 <small>同一模型配置的独立轻量角色（关闭思考），不更改主开发设置。最多 3 次检查、每次最多 2 次模型请求和 1 次只读证据查询；共用本轮预算。不阻塞开发，不代替最终验收。</small>
 </div>}</section>
}
export function ObserverResult({turn}:{turn:Turn}){
 const o=turn.observer;if(!o)return null;
 const statuses:Record<string,string>={pending:'待送达',delivered:'已送达，未回应',responded:'已回应',expired:'已过期，不再投递'};
 const dispositions:Record<string,string>={adopt:'采纳',defer:'延后',reject:'不采纳'};
 const unavailable=turn.events.filter(e=>['observer_unavailable','observer_skipped','observer_stale','observer_closed'].includes(e.type));
 return <section className="agent-control observer-result" aria-label="过程观察反馈"><details open={!!o.feedback.length}><summary>过程观察 · {o.checks} 次检查 / {o.requests} 次请求{o.inflight?' · 观察中，开发继续':''}</summary>
 <p><strong>目标：</strong>{o.contract.goal}</p><ol>{o.contract.criteria.map((c,i)=><li key={i}>C{i+1}：{c}</li>)}</ol><small>条件固定；技术路线与阶段计划可调整。建议不是用户命令，也不是通过认证。</small>
 {!o.feedback.length&&<p>暂无已记录建议。可能尚未触发、无明确问题、观察尚未完成或结果已过期；不等于任务已通过。</p>}
 {o.feedback.map(f=><article key={f.id}><strong>{f.id} · {f.criterion_id} · {statuses[f.status]||f.status}</strong><p>{f.observation}</p><p>建议：{f.suggestion}</p><small>依据：{f.evidence_ids.join('、')} · 快照事件 {f.snapshot_seq}</small>{f.evidence.map(e=><p key={e.id}><code>{e.id}</code> {e.tool} · {e.ok?'工具成功':'工具失败'}{Object.values(e.arguments).map(v=><code key={v}> {v}</code>)} · 回执 {e.result_sha256.slice(0,12)}</p>)}{f.response&&<p><strong>主开发：{dispositions[f.response.disposition]}</strong> — {f.response.reason}<br/><small>这是处理决定，不是修复成功证据。</small></p>}</article>)}
 {!!unavailable.length&&<p>另有 {unavailable.length} 条跳过／过期／不可用记录，见运行事件；不会据此中止主开发。</p>}
 </details></section>
}
