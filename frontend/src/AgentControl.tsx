import {useEffect,useState} from 'react';
import {api,type Turn} from './types';
export function AgentControl({turn}:{turn:Turn}){
 const [text,setText]=useState('');const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [sent,setSent]=useState(false);
 const state=turn.agent_controls;const question=state?.questions.find(q=>q.status==='pending');
 useEffect(()=>{setText('');setSent(false);setError('')},[question?.id]);
 if(!state||(!state.plan.length&&!state.questions.length))return null;
 async function answer(){if(!question||busy||sent||!text.trim())return;setBusy(true);setError('');try{await api('turns/'+turn.id+'/answer',{question_id:question.id,answer:text,request_id:'answer-'+question.id});setSent(true)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <section className="agent-control" aria-label="任务计划与用户确认">
 {!!state.plan.length&&<details open={turn.state==='RUNNING'||turn.state==='WAITING_USER'}><summary>任务计划（不是验收结果）</summary><ol>{state.plan.map((s,i)=><li key={i}><span>{s.status==='completed'?'✓':s.status==='in_progress'?'→':'○'} </span>{s.step}</li>)}</ol></details>}
 {state.questions.filter(q=>q.status==='answered').map(q=><details key={q.id}><summary>已回答：{q.question}</summary><p>{q.answer}</p></details>)}
 {question&&<div className="agent-question"><strong>{question.question}</strong><p>本轮已持久暂停；回答后沿用剩余预算。回答不会扩大文件、网络或命令权限。</p>
 {['WAITING_USER','PAUSED','INTERRUPTED'].includes(turn.state)?<><div>{question.choices.map(c=><button disabled={busy||sent} key={c} onClick={()=>setText(c)}>{c}</button>)}</div><label>你的回答<textarea value={text} maxLength={2000} disabled={busy||sent} onChange={e=>setText(e.target.value)}/></label><button disabled={busy||sent||!text.trim()} onClick={()=>void answer()}>{sent?'回答已保存，正在恢复':busy?'保存中…':'保存回答并恢复本轮'}</button></>:<p>当前状态：{turn.state}。不会自动重启已取消或已结束的任务。</p>}</div>}
 {error&&<p role="alert">{error}</p>}
 </section>
}