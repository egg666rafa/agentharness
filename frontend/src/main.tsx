import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {AlertCircle,ArrowDown,ArrowUp,Check,ChevronRight,Copy,FileText,Folder,FolderPlus,LoaderCircle,MessageSquare,PanelLeftClose,PanelRight,Square,X,Zap} from 'lucide-react';
import {DeliveryResult,AuxiliaryWarnings} from './Delivery';
import {ModeSettings,modeLabels} from './ModeSettings';
import {RunProgress} from './RunProgress';
import {Sidebar} from './Sidebar';
import {ToolTrace} from './ToolTrace';
import {AgentControl} from './AgentControl';
import {ObserverResult} from './ProcessObserver';
import {TaskActivity} from './TaskActivity';
import {SearchStatus} from './SearchStatus';
import {ResultPanel,type PanelTab} from './ResultPanel';
import {api,copyText,labels,settled,type Detail,type Index,type Preview,type ReadSource,type Session,type Turn,type Workspace} from './types';
import {TaskOptions,PersonalizationPanel,defaultOptions,type QuickOptions} from './TaskOptions';
import './style.css';
import './markdown.css';
function stored(key:string,fallback=''){try{return localStorage.getItem(key)??fallback}catch{return fallback}}
function textOf(node:React.ReactNode):string{if(typeof node==='string'||typeof node==='number')return String(node);if(Array.isArray(node))return node.map(textOf).join('');if(React.isValidElement<{children?:React.ReactNode}>(node))return textOf(node.props.children);return ''}
function App(){
 const [mode,setMode]=useState('general');const [preferencesOpen,setPreferencesOpen]=useState(false);
 const [index,setIndex]=useState<Index>({workspaces:[],sessions:[],profiles:[]});
 const selectionEpoch=useRef(0);
 const [selected,setSelected]=useState<string|null>(stored('ah-session')||null);const selectedRef=useRef(selected);selectedRef.current=selected;
 const [detail,setDetail]=useState<Detail|null>(null);const [profile,setProfile]=useState('deepseek');const [workspace,setWorkspace]=useState('');
 const [drafts,setDrafts]=useState<Record<string,string>>({});const draftKey=selected?'ah-draft-session-'+selected:'ah-draft-new-'+(workspace||'chat');
 const draft=drafts[draftKey]??stored(draftKey);const [sending,setSending]=useState(false);
 const [quick,setQuick]=useState<Record<string,QuickOptions>>({});const [personalizationOpen,setPersonalizationOpen]=useState(false);
 function readQuick(key:string):QuickOptions{try{return {...defaultOptions,...JSON.parse(stored('ah-options-'+key,'{}'))}}catch{return {...defaultOptions}}}
 const options=quick[draftKey]??readQuick(draftKey);
 function saveQuick(key:string,value:QuickOptions){setQuick(old=>({...old,[key]:value}));try{localStorage.setItem('ah-options-'+key,JSON.stringify(value))}catch{setError('选项仅在本页保留，请勿关闭。')}}
 const [forking,setForking]=useState<string|null>(null);const forkLock=useRef(false);

 const [error,setError]=useState('');const [connected,setConnected]=useState(false);const [bind,setBind]=useState(false);const [path,setPath]=useState('');
 const [sidebar,setSidebar]=useState(()=>innerWidth>=720);const [panel,setPanel]=useState(false);const [tab,setTab]=useState<PanelTab>('artifacts');
 const [preview,setPreview]=useState<Preview|null>(null);const [previewError,setPreviewError]=useState('');const [previewBusy,setPreviewBusy]=useState(false);const previewRequest=useRef(0);
 const [theme,setTheme]=useState(()=>stored('ah-theme','dark'));const [toast,setToast]=useState('');const toastTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const [loading,setLoading]=useState(false);const end=useRef<HTMLDivElement>(null);const scroller=useRef<HTMLDivElement>(null);const input=useRef<HTMLTextAreaElement>(null);const follow=useRef(true);const [atBottom,setAtBottom]=useState(true);
 const [messageMode,setMessageMode]=useState<'next'|'current'>('next');const [supplementTarget,setSupplementTarget]=useState<string|null>(null);
 const current=detail?.session.id===selected?detail:null;const active=current?.turns.find(t=>t.state==='RUNNING');const blocked=current?.turns.find(t=>['PAUSED','INTERRUPTED','WAITING_USER'].includes(t.state));
 const controlTurn=active||blocked;const targetTurn=current?.turns.find(t=>t.id===supplementTarget);const supplementAllowed=!!targetTurn?.progress?.can_supplement;
 const archived=!!current?.session.archived;const currentWorkspace=current?.session.workspace_name||index.workspaces.find(w=>w.id===workspace)?.name||'纯聊天';
 function saveDraft(key:string,text:string){setDrafts(old=>({...old,[key]:text}));try{if(text)localStorage.setItem(key,text);else localStorage.removeItem(key)}catch{setError('浏览器本地存储不可用；当前草稿仅暂存在页面，请勿关闭。')}}
 function setDraft(text:string){saveDraft(draftKey,text)}
 function applyDetail(value:Detail){if(selectedRef.current!==value.session.id)return;setDetail(old=>old?.session.id===value.session.id&&old.revision>value.revision?old:value)}
 async function refreshIndex(){const value=await api<Index>('index');setIndex(value);return value}
 function notice(message:string){setToast(message);if(toastTimer.current)clearTimeout(toastTimer.current);toastTimer.current=setTimeout(()=>setToast(''),2400)}
 async function copy(text:string){try{await copyText(text);notice('已复制')}catch{setError('无法访问剪贴板，请手动选择文本复制。')}}
 function invalidatePreview(){previewRequest.current++;setPreview(null);setPreviewError('');setPreviewBusy(false)}
 function choose(s:Session){selectionEpoch.current++;selectedRef.current=s.id;setSelected(s.id);setWorkspace(s.workspace_id||'');setMode(s.mode||'general');if(innerWidth<720)setSidebar(false)}
 function preferredProfile(i:Index){return i.profiles.find(p=>p.name===i.default_profile&&p.configured)?.name||i.profiles.find(p=>p.configured)?.name||i.default_profile||'deepseek'}
 function newChat(w:string){selectionEpoch.current++;selectedRef.current=null;setSelected(null);setDetail(null);setWorkspace(w);setProfile(preferredProfile(index));setMode('general');setError('');invalidatePreview();if(innerWidth<720)setSidebar(false);input.current?.focus()}
 useEffect(()=>{let live=true;const epoch=selectionEpoch.current;refreshIndex().then(i=>{if(!live||selectionEpoch.current!==epoch)return;const saved=stored('ah-session');const s=i.sessions.find(s=>s.id===saved&&!s.archived)||i.sessions.find(s=>!s.archived);selectedRef.current=s?.id||null;setSelected(s?.id||null);setWorkspace(s?.workspace_id||'');setMode(s?.mode||'general');setProfile(s?.profile||preferredProfile(i))}).catch(e=>setError(e.message));return()=>{live=false}},[]);
 useEffect(()=>{const timer=setInterval(()=>refreshIndex().catch(()=>{}),4000);return()=>clearInterval(timer)},[]);
 useEffect(()=>{
  invalidatePreview();setError('');follow.current=true;setAtBottom(true);setMessageMode('next');setSupplementTarget(null);setConnected(false);
  try{if(selected)localStorage.setItem('ah-session',selected);else localStorage.removeItem('ah-session')}catch{/* Draft write failures are surfaced by saveDraft. */}
  if(!selected){setDetail(null);setLoading(false);return}
  setLoading(true);let live=true;
  api<Detail>('sessions/'+selected).then(d=>{if(live){applyDetail(d);setProfile(d.session.profile);setMode(d.session.mode||'general');setLoading(false)}}).catch(e=>{if(live){setError(e.message);setLoading(false)}});
  const source=new EventSource('/api/sessions/'+selected+'/events');
  source.addEventListener('snapshot',event=>{if(live){setConnected(true);applyDetail(JSON.parse((event as MessageEvent).data));setLoading(false)}});
  source.onerror=()=>{if(live)setConnected(false)};
  return()=>{live=false;source.close()};
 },[selected]);
 useEffect(()=>{if(follow.current)end.current?.scrollIntoView({behavior:'instant'})},[detail]);
 useEffect(()=>{const el=input.current;if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,220)+'px'}},[draft]);
 useEffect(()=>()=>{if(toastTimer.current)clearTimeout(toastTimer.current)},[]);
 async function settings(id:string,data:Record<string,unknown>){await api<Session>('sessions/'+id+'/settings',data);await refreshIndex();if(selectedRef.current===id)applyDetail(await api<Detail>('sessions/'+id))}
 async function submit(event:React.FormEvent){
  event.preventDefault();if(!draft.trim()||sending||archived)return;
  selectionEpoch.current++;setSending(true);setError('');const text=draft.trim();const originKey=draftKey;const isSupplement=messageMode==='current';const target=supplementTarget;let key=selected;
  if(isSupplement&&(!target||!supplementAllowed)){setError('当前轮不能再接收补充，草稿已保留；请切换为下一条消息。');setSending(false);return}
  const {skills,knowledge,...legacyOptions}=options;
  const taskOptions=isSupplement?null:{...legacyOptions,...(index.learning_resources?{...(skills?{skills:true}:{}),...(knowledge?{knowledge:true}:{})}:{})};
  let requestKey=isSupplement?'ah-supplement-'+target:'ah-pending-'+(key||'new-'+(workspace||'chat'));
  try{
   let pending=null;try{pending=JSON.parse(sessionStorage.getItem(requestKey)||'null')}catch{/* A malformed stale key is replaced, not submitted. */}
   const requestId=pending?.message===text&&pending?.profile===profile&&pending?.mode===mode&&JSON.stringify(pending?.options??null)===JSON.stringify(taskOptions)?pending.id:crypto.randomUUID();
   sessionStorage.setItem(requestKey,JSON.stringify({id:requestId,message:text,profile,mode,options:taskOptions}));
   if(!key){const s=await api<Session>('sessions',{workspace_id:workspace||null,profile,mode});key=s.id;saveDraft('ah-draft-session-'+key,draft);saveQuick('ah-draft-session-'+key,options);selectedRef.current=key;setSelected(key);setDetail(null);const old=requestKey;requestKey='ah-pending-'+key;sessionStorage.setItem(requestKey,sessionStorage.getItem(old)!);sessionStorage.removeItem(old)}
   if(isSupplement)await api('turns/'+target+'/supplements',{text,request_id:requestId});else await api('sessions/'+key+'/messages',{message:text,request_id:requestId,profile,mode,options:taskOptions});
   sessionStorage.removeItem(requestKey);saveDraft(originKey,'');if(originKey!=='ah-draft-session-'+key)saveDraft('ah-draft-session-'+key,'');
   if(selectedRef.current===key){follow.current=true;setAtBottom(true);applyDetail(await api<Detail>('sessions/'+key));input.current?.focus()}
   await refreshIndex();
  }catch(e){setError((e as Error).message)}finally{setSending(false)}
 }
 async function forkTurn(turn:Turn){
  if(!selected||forkLock.current||turn.inherited)return;
  forkLock.current=true;setForking(turn.id);setError('');const origin=selected;const pendingKey='ah-fork-'+origin+'-'+turn.id;
  try{let id=sessionStorage.getItem(pendingKey);if(!id){id=crypto.randomUUID();sessionStorage.setItem(pendingKey,id)}
   const child=await api<Session>('sessions/'+origin+'/fork',{turn_id:turn.id,request_id:id});
   await refreshIndex();if(selectedRef.current===origin){choose(child);invalidatePreview();notice('已新建分支；工作目录独立，从空开始')}
  }catch(e){setError((e as Error).message)}finally{forkLock.current=false;setForking(null)}
 }
 function reuseSupplement(text:string){setMessageMode('next');setSupplementTarget(null);setDraft(text);input.current?.focus()}
 async function action(id:string,kind:'cancel'|'resume'|'extend-budget'|'replace-execution'){try{setError('');await api('turns/'+id+'/'+kind,(kind==='extend-budget'||kind==='replace-execution')?{request_id:kind==='replace-execution'?'replace-'+id+'-'+(detail?.turns.find(t=>t.id===id)?.progress?.execution?.generation??1):crypto.randomUUID()}:{} );const key=selectedRef.current;if(key)applyDetail(await api<Detail>('sessions/'+key));await refreshIndex()}catch(e){setError((e as Error).message)}}
 async function bindPath(event:React.FormEvent){event.preventDefault();try{setError('');const w=await api<Workspace>('workspaces',{path});await refreshIndex();newChat(w.id);setBind(false);setPath('')}catch(e){setError((e as Error).message)}}
 async function loadPreview(url:string,base:Pick<Preview,'title'|'path'|'start'|'kind'|'turn'|'downloadUrl'|'inherited'>){
  const seq=++previewRequest.current;const owner=selectedRef.current;setPanel(true);setPreview(null);setPreviewError('');setPreviewBusy(true);
  try{const data=await api<Omit<Preview,'title'|'start'|'kind'>>(url);if(seq===previewRequest.current&&owner===selectedRef.current)setPreview({...data,...base})}catch(e){if(seq===previewRequest.current)setPreviewError((e as Error).message)}finally{if(seq===previewRequest.current)setPreviewBusy(false)}
 }
 function openArtifact(file:string,turn:string,start=1){setTab('artifacts');const inherited=!!current?.turns.find(t=>t.id===turn)?.inherited;const base=inherited?'sessions/'+selected+'/inherited/'+turn+'/artifact':'turns/'+turn+'/artifact';const downloadUrl='/api/'+(inherited?base:'turns/'+turn+'/download')+'?'+new URLSearchParams({path:file,...(inherited?{download:'true'}:{})});void loadPreview(base+'?'+new URLSearchParams({path:file,start:String(start)}),{title:file,path:file,start,turn,kind:'artifact',downloadUrl,inherited})}
 function openCurrent(file:string,start=1){if(!selected)return;setTab('sources');void loadPreview('sessions/'+selected+'/file?'+new URLSearchParams({path:file,start:String(start)}),{title:file,path:file,start,kind:'current'})}
 async function openSource(source:ReadSource,turn:Turn){setTab('sources');await loadPreview((turn.inherited?'sessions/'+selected+'/inherited/'+turn.id+'/source?':'turns/'+turn.id+'/source?')+new URLSearchParams({record:source.id}),{title:source.path,path:source.path,start:source.start_line||1,turn:turn.id,kind:'recorded'})}
 function source(text:string,turn:Turn){const match=text.match(/^(workspace\/[^\n]+):(\d+)$/);if(!match)return;const line=Number(match[2]);const receipts=(turn.sources||[]).filter(s=>s.path===match[1]);const record=[...receipts].reverse().find(s=>s.start_line!==null&&s.start_line<=line&&s.end_line!==null&&s.end_line>=line);if(record)void openSource(record,turn);else{setPanel(true);setTab('sources');invalidatePreview();setPreviewError('此引用行没有对应的持久读取片段，不能当作当时的证据。来源列表可查看实际读取记录；需要时可明确打开当前磁盘版本。')}}
 function renderText(text:string,turn:Turn){const linked=text.replace(/(?<![`\w/])(workspace\/[^\s`<>\[\]()，。；]+):(\d+)(?![\w])/g,(_,file,line)=>`[${file}:${line}](#source=${encodeURIComponent(file+':'+line)})`);
  return <Markdown remarkPlugins={[remarkGfm]} components={{table:({children})=><div className="markdown-table"><div className="table-scroll" role="region" aria-label="数据表格，可横向滚动" tabIndex={0}><table>{children}</table></div><small className="table-scroll-hint">左右滑动查看完整表格</small></div>,a:({href,children})=>href?.startsWith('#source=')?<button className="source" onClick={()=>source(decodeURIComponent(href.slice(8)),turn)}>{children}</button>:<a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,code:({children,className})=>!className&&/^workspace\/[^\n]+:\d+$/.test(String(children))?<button className="source" onClick={()=>source(String(children),turn)}>{children}</button>:<code className={className}>{children}</code>,pre:({children})=><div className="code-block"><button aria-label="复制代码" onClick={()=>copy(textOf(children))}><Copy size={13}/>复制</button><pre>{children}</pre></div>,img:({alt})=><span>[图片未自动加载：{alt}]</span>}}>{linked}</Markdown>
 }
 const artifactCount=current?.turns.reduce((n,t)=>n+t.artifacts.length,0)||0;
 return <div className={'app '+(!sidebar?'compact ':'')+(panel?'with-preview':'')} data-theme={theme}>
 {sidebar&&<><button className="sidebar-scrim" aria-label="关闭移动端侧栏" onClick={()=>setSidebar(false)}/><Sidebar index={index} selected={selected} workspace={workspace} onSelect={choose} onNew={newChat} onBind={()=>setBind(true)} onClose={()=>setSidebar(false)} onSettings={settings} theme={theme} onTheme={()=>{const value=theme==='dark'?'light':'dark';setTheme(value);try{localStorage.setItem('ah-theme',value)}catch{notice('主题仅在本页生效')}}}/></>}
 <main><header>{!sidebar&&<button className="icon" aria-label="展开侧栏" onClick={()=>setSidebar(true)}><PanelLeftClose size={18}/></button>}<div className="breadcrumb"><span>{currentWorkspace}</span><ChevronRight size={13}/><strong>{current?.session.title||'新对话'}</strong></div><div className="header-actions"><TaskActivity index={index} onSelect={choose} onNew={()=>newChat(current?.session.workspace_id||workspace)}/><SearchStatus search={index.search}/><span className="local-badge"><span/>仅本机</span><button className={'panel-toggle '+(panel?'chosen':'')} aria-label="查看结果与来源" aria-expanded={panel} onClick={()=>setPanel(!panel)}><PanelRight size={16}/><span>结果{artifactCount?' · '+artifactCount:''}</span></button></div></header>
 <div className="chat-scroll" ref={scroller} onScroll={()=>{const el=scroller.current;if(el){const bottom=el.scrollHeight-el.scrollTop-el.clientHeight<100;follow.current=bottom;setAtBottom(bottom)}}}>
 {current?.session.fork&&<div className="fork-banner"><strong>这是新对话分支</strong><p>只继承选定位置之前的历史与只读产物。work/ 独立且从空开始，不是文件回滚。累计用量不重复计算继承历史。</p><button onClick={()=>{const parent=index.sessions.find(s=>s.id===current.session.fork!.source_session);if(parent)choose(parent)}}>查看来源对话</button></div>}
 {loading&&<div className="loading"><LoaderCircle size={18} className="spin"/>读取会话…</div>}
 {!current?.turns.length&&!loading?<section className="welcome"><div className="welcome-icon"><Zap size={27}/></div><h1>今天一起完成什么？</h1><p>持续对话，在工作区里找答案，让每一步都有据可查。</p><div className="suggestions"><button onClick={()=>setDraft('先查找工作区里的项目说明，读取相关内容，再告诉我当前项目在做什么。')}><Folder size={19}/><strong>了解这个项目</strong><span>查找文档，带来源回答</span></button><button onClick={()=>setDraft('帮我梳理接下来要做的事情，先问我最关键的一个问题。')}><MessageSquare size={19}/><strong>从一个问题开始</strong><span>连续追问，逐步推进</span></button></div><div className="workspace-note">{workspace?index.workspaces.find(w=>w.id===workspace)?.path:'纯聊天模式，不访问本地文件'}<button onClick={()=>setBind(true)}>绑定工作区</button></div></section>:<div className="messages">{current?.turns.map((turn,i)=><article className="turn" key={turn.id} data-turn-id={turn.id}>
 <div className="user-line"><div className="user-bubble">{turn.message}</div></div>
 <div className="assistant-line"><div className="assistant-avatar"><Zap size={15}/></div><div className="assistant-content"><div className="assistant-label">AgentHarness <span className={turn.state.toLowerCase()}>{labels[turn.state]||turn.state}</span></div>
 {turn.inherited&&<small className="inherited-tag">继承历史 · 不会重新执行</small>}<ToolTrace turn={turn}/>
 <div className="markdown">{turn.response?renderText(turn.response,turn):turn.partial?<>{renderText(turn.partial,turn)}<span className="typing"/></>:turn.state==='RUNNING'?<p className="thinking">正在处理…</p>:turn.state==='QUEUED'?<p className="thinking">已排队{blocked?'；前一轮需恢复或取消':'；等待当前任务结束'}。</p>:<p className="thinking">本轮未产生最终回复。</p>}</div>
 {(turn.artifacts.length>0||!!turn.edits?.length)&&<div className="artifacts">{turn.artifacts.map(p=><button key={p} onClick={()=>openArtifact(p,turn.id)}><FileText size={14}/>{p}<ChevronRight size={13}/></button>)}{!!turn.edits?.length&&<button onClick={()=>{setTab('changes');invalidatePreview();setPanel(true)}}>查看 {turn.edits.length} 处修改差异</button>}</div>}
 {turn.auto_contract&&<details className="auto-contract"><summary>本轮系统整理的基础条件 · 使用 {turn.memory_used?.length||0} 条记忆</summary><p>{turn.auto_contract.note}</p><p>用户原始需求：{turn.auto_contract.user_request}</p><ul>{turn.auto_contract.derived_criteria.map((c,i)=><li key={i}>{c}</li>)}</ul></details>}
 {turn.learning_resources_used&&<details><summary>本轮技能目录 {turn.learning_resources_used.skills.length} 项 · 相关语义知识 {turn.learning_resources_used.knowledge.length} 条</summary><p>目录不等于已采用；实际读取与检查结果见工具记录。</p>{turn.learning_resources_used.skills.map(s=><p key={s.id}>{s.id} · {s.version.slice(0,12)}</p>)}{turn.knowledge_result&&<p>任务后程序提取记录 {turn.knowledge_result.derived.derived} 条 · 导入规则候选 {turn.knowledge_result.proposals.imported} 条</p>}</details>}
 <AuxiliaryWarnings turn={turn}/>
 <DeliveryResult turn={turn}/>
 <AgentControl turn={turn}/><ObserverResult turn={turn}/>
 {turn.nodes&&turn.nodes.length>0&&<section aria-label="只读取证节点"><strong>只读取证节点</strong><ul>{turn.nodes.map(node=><li key={node.node_id}><code>{node.node_id}</code> · {node.state} · {node.goal}</li>)}</ul></section>}
 <RunProgress progress={turn.progress} stopped={settled(turn)} onReuse={reuseSupplement}/>
 {['FAILED','LIMITED','INTERRUPTED','PAUSED','WAITING_USER','CANCELLED'].includes(turn.state)&&<div className="run-notice"><AlertCircle size={15}/><div><span>{labels[turn.state]} · {turn.progress?.reason||turn.reason}</span><small className="reason-code">{turn.reason}</small>{['INTERRUPTED','PAUSED','WAITING_USER'].includes(turn.state)&&<><div><button disabled={turn.progress?.resume.available===false} onClick={()=>action(turn.id,turn.progress?.resume.budget_required?'extend-budget':'resume')}>{turn.progress?.resume.budget_required?'追加一份预算并继续':'恢复本轮'}</button>{turn.progress?.resume.can_replace_execution&&<button onClick={()=>action(turn.id,'replace-execution')}>替换执行环境（保留任务）</button>}<button onClick={()=>action(turn.id,'cancel')}>不再继续</button></div><small>{turn.progress?.resume.note}</small></>}</div></div>}
 <div className="turn-meta"><span>第 {i+1} 轮 · {modeLabels[turn.mode||'general']||'通用助手'} · {turn.model_calls} 次模型 · {turn.tool_calls} 次工具{turn.resume_count>0?` · 恢复 ${turn.resume_count} 次`:''}</span>{turn.response&&<button aria-label={'复制第'+(i+1)+'轮回复'} onClick={()=>copy(turn.response!)}><Copy size={12}/>复制</button>}{!turn.inherited&&settled(turn)&&<button disabled={forking!==null} title="从本轮结束处新建独立对话，不回滚文件" onClick={()=>void forkTurn(turn)}>{forking===turn.id?'创建分支…':'从这里新建对话'}</button>}{turn.state==='QUEUED'&&<button onClick={()=>action(turn.id,'cancel')}>取消排队</button>}</div>
 </div></div></article>)}<div ref={end}/></div>}
 </div>
 <div className="composer-area">{!atBottom&&!!current?.turns.length&&<button className="jump-latest" onClick={()=>{follow.current=true;setAtBottom(true);end.current?.scrollIntoView({behavior:'instant'})}}><ArrowDown size={14}/>回到最新</button>}
 {index.scheduler?.error&&<div className="error-banner" role="alert">调度已暂停：{index.scheduler.error}。已提交的主结果与产物保留，请处理异常后再继续。</div>}
 {error&&<div className="error-banner" role="alert"><AlertCircle size={15}/>{error}<button className="icon" aria-label="关闭错误" onClick={()=>setError('')}><X size={14}/></button></div>}
 {selected&&!connected&&!loading&&<div className="connection-note">连接正在重试；若服务已重启，请 <button onClick={()=>location.reload()}>刷新页面</button>。关闭页面不会取消任务。</div>}
 {archived?<div className="archived-banner"><span>此会话已归档，历史和产物仍保留。</span><button onClick={()=>settings(selected!,{archived:false}).catch(e=>setError(e.message))}>取消归档，继续聊天</button></div>:<>
 {(controlTurn||messageMode==='current')&&<div className="composer-mode"><label>消息用途 <select aria-label="消息用途" value={messageMode} onChange={e=>{const mode=e.target.value as 'next'|'current';setMessageMode(mode);setSupplementTarget(mode==='current'?(controlTurn?.id||null):null)}}><option value="next">{controlTurn?'下一轮消息（排队执行）':'下一条消息'}</option><option value="current" disabled={!controlTurn?.progress?.can_supplement}>补充当前任务</option></select></label><small>{messageMode==='current'?(supplementAllowed?'完整工具批次结束后接收，不撤销已完成动作。':'当前轮不能再接收补充，草稿已保留。'):'不改变当前任务，结束后执行新消息。'}</small></div>}
 {messageMode==='next'&&<TaskOptions learningResources={!!index.learning_resources} hasWorkspace={!!(current?.session.workspace_id||workspace)} value={options} disabled={sending} onChange={value=>saveQuick(draftKey,value)} onManage={()=>setPersonalizationOpen(true)}/>}
 <form className="composer" onSubmit={submit}><textarea ref={input} aria-label="消息" disabled={sending} placeholder={messageMode==='current'?'补充当前任务的要求…':active?'输入下一轮要求，当前任务结束后执行…':'发消息，或让 Agent 在工作区里找答案…'} value={draft} maxLength={4000} rows={2} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}/><div className="composer-bottom"><div className="composer-options"><span className="readonly" title={current?.session.workspace_path||index.workspaces.find(w=>w.id===workspace)?.path||'不访问本地文件'}><Folder size={13}/>{currentWorkspace}<small>{currentWorkspace==='纯聊天'?'':'原文件只读'}</small></span><select aria-label="工作模式" value={mode} disabled={messageMode==='current'||sending||loading} onChange={e=>setMode(e.target.value)}>{Object.entries(modeLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select><button type="button" className="preferences-button" onClick={()=>setPreferencesOpen(true)}>工作偏好</button><select aria-label="模型配置" disabled={messageMode==='current'||sending} value={profile} onChange={e=>setProfile(e.target.value)}>{index.profiles.map(p=><option key={p.name} value={p.name} disabled={!p.configured}>{p.name==='deepseek'?'DeepSeek 官方':'中转站'} · {p.model}{!p.configured?'（未配置）':''}</option>)}</select></div><div className="send-actions">{active&&<button type="button" className="stop" aria-label="停止当前轮" disabled={active.progress?.phase==='cancelling'} onClick={()=>action(active.id,'cancel')}><Square size={13}/>停止</button>}<button className="send" aria-label={messageMode==='current'?'提交补充':'发送'} disabled={!draft.trim()||sending||(messageMode==='current'&&!supplementAllowed)}>{sending?<LoaderCircle size={17} className="spin"/>:<ArrowUp size={18}/>}</button></div></div></form>
 <div className="composer-caption"><span>Enter 发送 · Shift + Enter 换行 · 草稿本机保存</span><span>{current?`累计 ${current.totals.model_calls} 次模型 · ${current.totals.tool_calls} 次工具`:'新消息独立预算 · 恢复同轮累计'}</span></div></>}
 </div></main>
 {panel&&<ResultPanel onFeedback={text=>{reuseSupplement(text);input.current?.focus()}} detail={current} tab={tab} onTab={t=>{setTab(t);invalidatePreview()}} preview={preview} busy={previewBusy} error={previewError} onBack={invalidatePreview} onClose={()=>{setPanel(false);invalidatePreview()}} onArtifact={openArtifact} onSource={openSource} onCurrent={openCurrent} onCopy={copy}/>}
 {personalizationOpen&&<PersonalizationPanel learningResources={!!index.learning_resources} session={selected} workspace={current?.session.workspace_id||workspace} onClose={()=>setPersonalizationOpen(false)}/>}
 {preferencesOpen&&<ModeSettings workspace={current?.session.workspace_id||workspace} profile={index.profiles.find(p=>p.name===profile)} mode={mode} onClose={()=>setPreferencesOpen(false)} onSaved={()=>notice('偏好已保存，将用于新提交的消息')}/>}
 {toast&&<div className="toast" role="status"><Check size={14}/>{toast}</div>}
 {bind&&<div className="modal-backdrop"><form className="modal" onSubmit={bindPath}><div className="modal-heading"><FolderPlus size={19}/><h2>绑定只读工作区</h2><button type="button" className="icon" aria-label="关闭绑定窗口" onClick={()=>setBind(false)}><X size={18}/></button></div><p>选择一个本机文件夹，新会话可自主查找和读取其中的文本文件。</p><label htmlFor="workspace-path">文件夹绝对路径</label><input id="workspace-path" autoFocus placeholder="D:\我的项目" value={path} onChange={e=>setPath(e.target.value)} required/><div className="permission-note">工作区原文件只读；不访问凭据、隐藏文件、依赖目录或链接。生成内容保存在本轮产物区。读取内容会发给所选模型服务商。</div>{error&&<p className="modal-error">{error}</p>}<footer><button type="button" onClick={()=>setBind(false)}>取消</button><button type="submit" className="primary">绑定并新建对话</button></footer></form></div>}
 </div>
}
createRoot(document.getElementById('root')!).render(<App/>);
