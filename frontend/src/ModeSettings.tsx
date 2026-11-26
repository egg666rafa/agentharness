import {useEffect,useRef,useState} from 'react';
import {Settings2,X,RotateCw} from 'lucide-react';
import {api,type Profile} from './types';

export const modeLabels:Record<string,string>={general:'通用助手',creator:'个人创作者',developer:'程序员开发'};
type Budget={context_window:number;keep_recent_tokens:number;compact_tokens?:number};
type Data={version:number;general:string;modes:Record<string,string>;projects:Record<string,{instructions:string;load_agents:boolean}>;models:Record<string,Budget>};
type Document={data:Data;revision:string;path:string;modes:Record<string,string>};
export function ModeSettings({workspace,profile,mode,onClose,onSaved}:{workspace:string;profile:Profile|undefined;mode:string;onClose:()=>void;onSaved:()=>void}){
 const [doc,setDoc]=useState<Document|null>(null);const [data,setData]=useState<Data|null>(null);const [tab,setTab]=useState('mode');const [editMode,setEditMode]=useState(mode);
 const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const close=useRef<HTMLButtonElement>(null);
 const dirty=!!doc&&JSON.stringify(data)!==JSON.stringify(doc.data);
 const modelKey=profile?(profile.name==='deepseek'?'https://api.deepseek.com':'https://api.yunsuisui.top/v1')+'|'+profile.model:'';
 const project=data?.projects[workspace]||{instructions:'',load_agents:false};const budget=data?.models[modelKey];
 async function load(){setLoading(true);setError('');try{const value=await api<Document>('preferences');setDoc(value);setData(structuredClone(value.data))}catch(e){setError((e as Error).message)}finally{setLoading(false)}}
 function dismiss(){if(!dirty||confirm('还有未保存的修改，确定关闭吗？'))onClose()}
 useEffect(()=>{void load();close.current?.focus()},[]);
 useEffect(()=>{const key=(event:KeyboardEvent)=>{if(event.key==='Escape'){event.stopPropagation();if(!busy)dismiss()}};document.addEventListener('keydown',key);return()=>document.removeEventListener('keydown',key)},[dirty,busy]);
 function projectUpdate(change:Partial<typeof project>){if(data)setData({...data,projects:{...data.projects,[workspace]:{...project,...change}}})}
 function budgetUpdate(change:Partial<Budget>){if(data)setData({...data,models:{...data.models,[modelKey]:{context_window:24000,keep_recent_tokens:6000,...budget,...change}}})}
 async function save(){if(!doc||!data)return;setBusy(true);setError('');try{const value=await api<Document>('preferences',{data,revision:doc.revision});setDoc(value);setData(structuredClone(value.data));onSaved()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <div className="modal-backdrop"><section className="modal behavior-modal" onKeyDown={e=>{if(e.key!=='Tab')return;const nodes=Array.from(e.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),textarea,select:not(:disabled)'));const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}}} role="dialog" aria-modal="true" aria-labelledby="behavior-heading">
  <div className="modal-heading"><Settings2 size={19}/><h2 id="behavior-heading">工作偏好</h2><button ref={close} type="button" className="icon" aria-label="关闭工作偏好" disabled={busy} onClick={dismiss}><X size={18}/></button></div>
  <p>保存到本地文件；下一次提交消息时生效。已排队、执行中和恢复中的任务保留提交时配置。</p><p>当前模型：{profile?.model||'未选择'} · 新任务推理强度：{profile?.reasoning_effort||'未记录'} · 协议：{profile?.reasoning_protocol||'未记录'}。观察与评审使用提交时冻结的角色配置。</p>
  <nav className="behavior-tabs" aria-label="偏好分类">{[['mode','模式要求'],['general','通用偏好'],['project','项目约定'],['budget','模型预算']].map(([key,label])=><button key={key} type="button" aria-pressed={tab===key} onClick={()=>setTab(key)}>{label}</button>)}</nav>
  {loading?<p>正在读取偏好文件…</p>:data&&<div className="behavior-body">
   {tab==='mode'&&<><label>编辑模式<select aria-label="编辑模式" value={editMode} onChange={e=>setEditMode(e.target.value)}>{Object.entries(modeLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><label>模式工作要求<textarea aria-label="模式工作要求" maxLength={6000} value={data.modes[editMode]} onChange={e=>setData({...data,modes:{...data.modes,[editMode]:e.target.value}})}/></label><small>编辑这里不会切换当前模式；发送框旁可选择。模式不改变工具授权或模型供应商。</small></>}
   {tab==='general'&&<label>所有模式通用的个人偏好<textarea aria-label="通用偏好" placeholder="例如：用中文直接回答；不要每次先列提纲…" maxLength={6000} value={data.general} onChange={e=>setData({...data,general:e.target.value})}/></label>}
   {tab==='project'&&(workspace?<><label>当前工作区的项目约定<textarea aria-label="项目约定" placeholder="例如：正式资料位置、写作风格、验证习惯…" maxLength={6000} value={project.instructions} onChange={e=>projectUpdate({instructions:e.target.value})}/></label><label className="behavior-check"><input type="checkbox" checked={project.load_agents} onChange={e=>projectUpdate({load_agents:e.target.checked})}/>提交时读取工作区根目录 AGENTS.md</label><small>仅根目录，最多 8000 字符 / 400 行，不搜索父目录。无法完整读取时拒绝提交，不偷偷忽略。这里的编辑保存为本地侧置约定，不覆盖原项目文件。</small></>:<p>先绑定工作区，才可编辑该项目的约定。纯聊天仍可使用模式与通用偏好。</p>)}
   {tab==='budget'&&<><p>当前模型：<strong>{profile?.model||'尚未选择'}</strong></p><small>这是本地请求预算，不是已确认的供应商容量。请按准确端点和模型 ID 配置；中转站限制可能不同。会扣除输出预留与约 10% 估算余量。</small><label className="behavior-check"><input type="checkbox" disabled={!modelKey} checked={!!budget} onChange={e=>{if(e.target.checked)budgetUpdate({});else if(data){const models={...data.models};delete models[modelKey];setData({...data,models})}}}/>为此模型单独配置</label>{budget?<><label>上下文总预算（tokens）<input aria-label="上下文总预算" type="number" min={8192} max={2000000} step={1} value={budget.context_window} onChange={e=>budgetUpdate({context_window:Number(e.target.value)})}/></label><label>自动压缩阈值（tokens，0 表示按容量推算）<input aria-label="自动压缩阈值" type="number" min={0} step={1} value={budget.compact_tokens??0} onChange={e=>{const n=Number(e.target.value);if(!n&&data){const next={...budget};delete next.compact_tokens;setData({...data,models:{...data.models,[modelKey]:next}})}else budgetUpdate({compact_tokens:n})}}/></label><small>容量是硬上限，压缩阈值可以更低；建议先按实际任务比较 128K / 256K，不把 1M 容量当成必须填满的目标。</small><label>近期历史保留预算（tokens）<input aria-label="近期历史保留预算" type="number" min={100} step={1} value={budget.keep_recent_tokens} onChange={e=>budgetUpdate({keep_recent_tokens:Number(e.target.value)})}/></label></>:<p>未配置时使用当前运行实例的本地预算，不代表模型官方容量；近期历史保留量也受可用预算约束。保留工具调用完整配对，不做 LLM 摘要。</p>}</>}
  </div>}
  {doc&&<div className="behavior-path">实际文件：<code>{doc.path}</code><br/>也可本地编辑 UTF-8 JSON，再点“重新加载”。不要在这里填写 API Key。</div>}
  {error&&<p className="modal-error" role="alert">{error}</p>}
  <footer><button type="button" disabled={busy||loading} onClick={()=>{if(!dirty||confirm('重新加载会丢弃未保存修改，继续吗？'))void load()}}><RotateCw size={13}/>重新加载</button><button type="button" className="primary" disabled={busy||loading||!data||!dirty} onClick={()=>void save()}>{busy?'保存中…':'保存偏好'}</button></footer>
 </section></div>
}
