import {useEffect,useRef,useState} from 'react';
import {api,labels,type Index,type Session} from './types';
type Receipt={sequence:number;session_id:string;turn_id:string;kind:string;state:string;reason:string|null;created:string;title:string};
type Page={events:Receipt[];cursor:number;has_more:boolean};
export function TaskActivity({index,onSelect,onNew}:{index:Index;onSelect:(s:Session)=>void;onNew:()=>void}){
 const [open,setOpen]=useState(false);const [events,setEvents]=useState<Receipt[]>([]);const [error,setError]=useState('');
 const [ack,setAck]=useState(()=>{try{return Number(localStorage.getItem('ah-task-event-ack')||0)||0}catch{return 0}});
 const cursor=useRef<number|null>(null);const ready=!!index.scheduler;
 useEffect(()=>{
  if(!ready)return;let live=true;let busy=false;
  async function refresh(){if(busy)return;busy=true;try{
   const page=await api<Page>('task-events?limit=50&'+(cursor.current===null?'latest=true':'after='+cursor.current));
   if(!live)return;cursor.current=page.cursor;
   setEvents(old=>[...new Map([...old,...page.events].map(e=>[e.sequence,e])).values()].slice(-100));setError('');
  }catch(e){if(live)setError((e as Error).message)}finally{busy=false}}
  void refresh();const timer=setInterval(()=>void refresh(),2000);
  return()=>{live=false;clearInterval(timer)};
 },[ready]);
 if(!ready)return null;
 const receipts=events.filter(e=>e.kind==='finished'||e.kind==='interrupted');const unread=receipts.filter(e=>e.sequence>ack).length;
 const active=index.sessions.filter(s=>s.ui_state);const schedule=index.scheduler!;
 function acknowledge(){const n=cursor.current||0;setAck(n);try{localStorage.setItem('ah-task-event-ack',String(n))}catch{setError('已读状态仅保留在本页')}}
 function visit(id:string){const s=index.sessions.find(s=>s.id===id);if(s){onSelect(s);setOpen(false)}}
 return <div className="task-activity"><button className="panel-toggle" aria-label="查看后台任务" aria-expanded={open} onClick={()=>setOpen(!open)}>任务 · {schedule.running}/{schedule.max_concurrent_tasks}{unread>0&&<span className="task-unread">{unread}</span>}</button>
 {open&&<section className="task-popover" aria-label="后台任务与结果"><div className="task-popover-heading"><strong>后台任务与结果</strong><button aria-label="关闭后台任务" onClick={()=>setOpen(false)}>关闭</button></div>
 <p>不同对话最多 {schedule.max_concurrent_tasks} 个任务并行；同一对话按顺序执行，work 与结果不自动合并。</p>
 <button onClick={()=>{onNew();setOpen(false)}}>新建独立任务</button>
 {schedule.error&&<p role="alert">{schedule.error}</p>}<h3>当前任务</h3>{!active.length&&<small>没有排队或执行中的任务</small>}{active.map(s=><button className="task-receipt" key={s.id} onClick={()=>visit(s.id)}><span>{s.title}</span><small>{labels[s.ui_state!]||s.ui_state}</small></button>)}
 <div className="task-popover-heading"><h3>持久结果通知</h3><button onClick={acknowledge}>全部标为已读</button></div>
 {!receipts.length&&<small>暂无结果。完成、失败和中断会留在这里，刷新后可回看。</small>}
 {receipts.slice(-20).reverse().map(e=><button className={'task-receipt '+(e.sequence>ack?'unread':'')} key={e.sequence} onClick={()=>visit(e.session_id)}><span>{e.title}</span><small>{labels[e.state]||e.state} · {new Date(e.created).toLocaleTimeString()}</small></button>)}
 {error&&<p role="alert">任务通知读取失败：{error}</p>}</section>}</div>
}
