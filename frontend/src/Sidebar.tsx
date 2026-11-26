import {useState} from 'react';
import {Archive,ArchiveRestore,ChevronDown,ChevronRight,Folder,FolderPlus,MessageSquare,MoreHorizontal,PanelLeftClose,Pencil,Pin,Plus,Search,Sun,Moon,X,Zap} from 'lucide-react';
import {labels,type Index,type Session} from './types';
type Props={index:Index;selected:string|null;workspace:string;onSelect:(s:Session)=>void;onNew:(workspace:string)=>void;onBind:()=>void;onClose:()=>void;onSettings:(id:string,data:Record<string,unknown>)=>Promise<void>;theme:string;onTheme:()=>void};
export function Sidebar(p:Props){
 const [query,setQuery]=useState('');const [archives,setArchives]=useState(false);const [closed,setClosed]=useState<Set<string>>(new Set());
 const [rename,setRename]=useState<Session|null>(null);const [title,setTitle]=useState('');const [saving,setSaving]=useState(false);const [error,setError]=useState('');
 const visible=p.index.sessions.filter(s=>!!s.archived===archives&&(!query||`${s.title} ${s.workspace_name||'纯聊天'}`.toLocaleLowerCase().includes(query.toLocaleLowerCase())));
 async function change(s:Session,data:Record<string,unknown>){try{setError('');await p.onSettings(s.id,data)}catch(e){setError((e as Error).message)}}
 function row(s:Session){return <div className={'session-row '+(s.id===p.selected?'selected':'')} key={s.id} data-session-id={s.id}>
  <button className="session" title={s.title} onClick={()=>p.onSelect(s)}><MessageSquare size={14}/><span>{s.title}{s.ui_state&&<small className={'session-state '+s.ui_state.toLowerCase()}>{labels[s.ui_state]||s.ui_state}</small>}</span>{!!s.pinned&&<Pin size={11}/>}</button>
  <details className="session-menu"><summary aria-label={'管理会话：'+s.title}><MoreHorizontal size={16}/></summary><div role="menu" onClick={e=>{const menu=e.currentTarget.closest("details");if(menu)menu.open=false}}>
   <button role="menuitem" onClick={()=>{setRename(s);setTitle(s.title);setError('')}}><Pencil size={14}/>重命名</button>
   <button role="menuitem" onClick={()=>change(s,{pinned:!s.pinned})}><Pin size={14}/>{s.pinned?'取消置顶':'置顶'}</button>
   <button role="menuitem" disabled={!!s.ui_state&&!s.archived} title={s.ui_state?'请先完成或取消未结束任务':''} onClick={()=>change(s,{archived:!s.archived})}>{s.archived?<ArchiveRestore size={14}/>:<Archive size={14}/>} {s.archived?'取消归档':'归档'}</button>
  </div></details>
 </div>}
 function group(id:string,name:string){const sessions=visible.filter(s=>(s.workspace_id||'chat')===id&&!s.pinned);const collapsed=!query&&closed.has(id);return <section className="session-group" key={id}>
  <div className="group-heading"><button aria-expanded={!collapsed} onClick={()=>setClosed(old=>{const n=new Set(old);n.has(id)?n.delete(id):n.add(id);return n})}>{collapsed?<ChevronRight size={13}/>:<ChevronDown size={13}/>} {id==='chat'?<MessageSquare size={14}/>:<Folder size={14}/>}<span>{name}</span><small>{sessions.length}</small></button>{!archives&&<button className="icon" aria-label={'在'+name+'新建对话'} onClick={()=>p.onNew(id==='chat'?'':id)}><Plus size={14}/></button>}</div>
  {!collapsed&&<div className="group-sessions">{sessions.map(row)}{!sessions.length&&!query&&<button className="empty-group" onClick={()=>p.onNew(id==='chat'?'':id)}>新建一个对话</button>}</div>}
 </section>}
 return <><aside className="sidebar" aria-label="项目与会话">
  <div className="brand"><span className="brand-icon"><Zap size={17}/></span><strong>AgentHarness</strong><button className="icon" aria-label="收起侧栏" onClick={p.onClose}><PanelLeftClose size={17}/></button></div>
  <button className="new-chat" onClick={()=>p.onNew(p.workspace)}><Plus size={17}/>新对话</button>
  <label className="session-search"><Search size={15}/><input aria-label="搜索会话" placeholder="搜索会话或项目" value={query} onChange={e=>setQuery(e.target.value)}/>{query&&<button className="icon" aria-label="清除搜索" onClick={()=>setQuery('')}><X size={13}/></button>}</label>
  <div className="section-label"><span>{archives?'已归档':'项目与会话'}</span><button className="icon" aria-label="绑定工作区" title="绑定工作区" onClick={p.onBind}><FolderPlus size={15}/></button></div>
  <nav className="session-nav" aria-label="会话列表">{!!visible.filter(s=>s.pinned).length&&<section className="pinned-sessions"><div className="section-label"><Pin size={12}/>置顶</div>{visible.filter(s=>s.pinned).map(row)}</section>}
   {p.index.workspaces.filter(w=>!query||visible.some(s=>s.workspace_id===w.id)).map(w=>group(w.id,w.name))}{(!query||visible.some(s=>!s.workspace_id))&&group('chat','纯聊天')}
   {!visible.length&&<p className="empty-sidebar">{query?'没有匹配的会话':archives?'没有已归档会话':'会话保存在这台电脑。'}</p>}
  </nav>
  {error&&!rename&&<p className="sidebar-error" role="alert">{error}<button onClick={()=>setError('')}>关闭</button></p>}
  <footer className="sidebar-footer"><button className={archives?'chosen':''} onClick={()=>setArchives(!archives)}><Archive size={15}/>{archives?'返回全部会话':'已归档'}<small>{p.index.sessions.filter(s=>s.archived).length}</small></button><button onClick={p.onTheme}>{p.theme==='dark'?<Sun size={15}/>:<Moon size={15}/>}切换{p.theme==='dark'?'浅色':'深色'}</button><small className="local-status"><span/>本机工作台 · 工作区原文件只读</small></footer>
 </aside>
 {rename&&<div className="modal-backdrop"><form className="modal" onSubmit={async e=>{e.preventDefault();setSaving(true);try{await p.onSettings(rename.id,{title});setRename(null);setError('')}catch(e){setError((e as Error).message)}finally{setSaving(false)}}}><div className="modal-heading"><h2>重命名会话</h2><button type="button" className="icon" aria-label="关闭重命名" onClick={()=>{setRename(null);setError('')}}><X size={17}/></button></div><label htmlFor="session-title">会话标题</label><input id="session-title" value={title} onChange={e=>setTitle(e.target.value)} maxLength={120} required autoFocus/>{error&&<p role="alert" className="modal-error">{error}</p>}<footer><button type="button" onClick={()=>setRename(null)}>取消</button><button className="primary" disabled={saving||!title.trim()}>保存</button></footer></form></div>}
 </>
}
