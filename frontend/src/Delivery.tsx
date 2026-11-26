import type {Turn,AuxiliaryError} from './types';
const defaultCriteria=['结论明确，关键判断有文内依据，不把推测写成已经验证的事实。','给出具体可执行的下一步，以及可观察的完成标准。'];
export function DeliveryOptions({value,onChange,disabled}:{value:any;onChange:(value:any)=>void;disabled:boolean}){
 const reviewed=value?.kind==='reviewed_markdown';
 return <section className="delivery-options" aria-label="可选交付检查"><label className="delivery-toggle"><input type="checkbox" checked={!!value} disabled={disabled} onChange={e=>onChange(e.target.checked?{path:'outputs/report.md',headings:[]}:null)}/>交付检查 <small>可选 · 仅下一条消息</small></label>{value&&value.kind!=='python_unittest'&&<div className="delivery-fields"><label>Markdown 产物路径<input aria-label="交付文件路径" disabled={disabled} value={value.path} maxLength={240} onChange={e=>onChange({...value,path:e.target.value})}/></label><label>必须包含的标题（每行一个，保留 # 级别）<textarea aria-label="必须包含的标题" disabled={disabled} rows={3} maxLength={3300} placeholder={'# 总结\n## 下一步'} value={value.headings.join('\n')} onChange={e=>onChange({...value,headings:e.target.value.split('\n')})}/></label><label className="delivery-toggle"><input aria-label="独立内容评审" type="checkbox" checked={reviewed} disabled={disabled} onChange={e=>{const {kind,criteria,...base}=value;onChange(e.target.checked?{...base,kind:'reviewed_markdown',criteria:defaultCriteria,repair_attempts:1}:base)}}/>模型内容评审（开发／评审上下文分离）</label>{reviewed&&<><label>评分标准（每行一条，1–6 条；提交后冻结）<textarea aria-label="独立评审标准" disabled={disabled} rows={4} maxLength={2406} value={value.criteria.join('\n')} onChange={e=>onChange({...value,criteria:e.target.value.split('\n')})}/></label><label>评审未通过后的修复次数<select aria-label="评审修复次数" disabled={disabled} value={value.repair_attempts??1} onChange={e=>onChange({...value,repair_attempts:Number(e.target.value)})}>{[0,1,2,3].map(n=><option key={n} value={n}>{n}</option>)}</select></label></>}<small>{reviewed?'先程序硬检查，再由无工具的独立评审上下文对完整文件评分并引用原文；每项 0–4 分，均需≥3。修订另存新版本，不覆盖原候选。与开发共用本轮预算；最多 64 KiB／2000 行，不截断评分，不核验外部事实。':'实际读取本轮文件，不以模型说“完成”为准。只检查格式与文件，不判断内容质量，不运行测试命令。'}</small></div>}</section>
}
// New DB receipts take precedence per component; old on-disk receipts remain readable.
export function auxiliaryWarnings(turn:Turn){
 const legacy:Partial<Record<'versions'|'project_memory'|'knowledge',AuxiliaryError|null>>={
  versions:turn.git_capture_error?{code:turn.git_capture_error.code||'git_capture_failed',note:turn.git_capture_error.note||turn.git_capture_error.error||'版本收尾未确认完成。',error_type:turn.git_capture_error.error_type}:null,
  project_memory:turn.project_memory_error,
  knowledge:turn.knowledge_error,
 };
 const labels={versions:'结果版本未确认保存',project_memory:'项目经验未确认保存',knowledge:'语义知识未确认保存'};
 return (Object.keys(labels) as (keyof typeof labels)[]).flatMap(component=>{
  const error=turn.auxiliary_errors?.[component]??legacy[component];
  return error?[{component,label:labels[component],...error}]:[];
 });
}
export function AuxiliaryWarnings({turn}:{turn:Turn}){
 const warnings=auxiliaryWarnings(turn);
 if(!warnings.length)return null;
 return <section aria-label="附属动作警告">{warnings.map(w=><p role="alert" key={w.component}><strong>{w.label}：</strong>{w.note} <code>{w.code}</code>{w.error_type&&<code>{w.error_type}</code>}</p>)}<small>以上是附属记录警告；不改变主任务的执行状态、原始停止原因或已有验证结论。</small></section>;
}
const statusLabel=(status?:string)=>({PASS:'通过',FAIL:'未通过',NOT_RUN:'未执行',STALE:'已失效'}[status||'NOT_RUN']||'状态未知');
export function DeliveryResult({turn}:{turn:Turn}){
 const spec=turn.delivery;
 if(!spec&&turn.state!=='COMPLETED')return null;
 const result=turn.verification;
 const view=turn.progress?.result;
 const reviewed=spec?.kind==='reviewed_markdown';
 const review=result?.review;
 const status=view?.status||'NOT_RUN';
 const title=view?.label||(spec?'检查结论尚未投影':'未独立验证');
 const scope=view?.scope||(spec?'原始检查记录如下；不据此认证内容事实。':'仅完成回复链路；未独立验证内容或业务结果。');
 const target=view?.target||review?.candidate_path||(spec&&('path' in spec?spec.path:spec.test_dir));
 return <section className={'delivery-result '+status.toLowerCase()} aria-label="交付验证范围">
  <strong>{title}</strong>{target&&<code>{target}</code>}
  {reviewed&&<p>模型评审：{statusLabel(view?.review_status||review?.status)}（分数来自模型，不是程序事实验收）</p>}
  {reviewed&&!!result?.checks?.length&&<p>原始组合检查项（包含文件格式项与模型评分项）：</p>}
  {result?.checks?.map((c,i)=><div key={i}>{c.status==='PASS'?'✓':c.status==='FAIL'?'×':'—'} {c.name} · {statusLabel(c.status)}</div>)}
  {result?.errors?.map((e,i)=><p key={i}>{e}</p>)}
  {review?.summary&&<p>{review.summary}</p>}
  {review?.criteria?.map(c=><div key={c.id}><strong>{c.id} · {c.score}/4</strong><p>{c.feedback}</p><blockquote>第 {c.evidence.start_line}–{c.evidence.end_line} 行：{c.evidence.quote}</blockquote></div>)}
  {(view?.review_status||review?.status)==='STALE'&&<p>候选文件或标准已变化，以上旧评分不可用于放行。</p>}
  {spec&&status==='NOT_RUN'&&<p>{result?.reason||(['QUEUED','RUNNING'].includes(turn.state)?'等待本轮正常结束后检查；当前不算通过。':'没有已完成的独立检查记录；取消、暂停或执行失败不算通过。')}</p>}
  {spec?.kind==='python_unittest'&&result&&<>
   <p>冻结测试目录：<code>{spec.test_dir}</code> · 实际测试数：{result.tests??'未记录'} · 退出码：{result.exit_code??'未记录'}</p>
   {result.output&&<details><summary>查看程序验收输出{result.output_truncated?'（已截断）':''}</summary><pre>{result.output}</pre></details>}
   {result.candidate_version&&<code>验证版本：{result.candidate_version}</code>}
  </>}
  <small>{scope}{result?.sha256&&' 文件 SHA256：'+result.sha256.slice(0,16)+'…'}{review?.rubric_sha256&&' · 标准 SHA256：'+review.rubric_sha256.slice(0,16)+'…'}</small>
  {result?.scope&&<details><summary>原始验证范围</summary><p>{result.scope}</p></details>}
 </section>;
}
