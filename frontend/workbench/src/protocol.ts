export type Channel = {id:string; label:string; state:'unknown'|'healthy'|'degraded'|'open'|'half_open'; retry_after_seconds?:number};
export type Handle = {id:string; label:string; channels:string[]; families?:string[]};
export type Controller = {profile:string; label:string; family?:string};
export type Context = {used:number; limit:number; archives:number; archive_state?:'queued'|'applied'|'failed'; can_archive:boolean};
export type Worktree = {node_id:string; branch:string; baseline:string; state:'active'|'retained'|'released'};
export type Change = {planned:string[]; actual:string[]; status:'pending'|'passed'|'failed'|'blocked'|'not_checked'; plan_ref?:string; diff_ref?:string; receipt_ref?:string; reason_code?:string};
export type Entry = {kind:string; channel_id?:string; reason_code?:string; from_channel_id?:string};
export type Attachment = {name:string; text:string};
export type Continuation = {turn_id:string; node_id?:string};
export type Node = {id:string; handle:string; goal:string; access:'read'|'write'; state:string; attempt:number; step_count:number; channel_id?:string; reason_code?:string; allowed_actions:string[]; timeline:Entry[]; summary?:string; partial_output?:string; output_mode?:'standard'|'normalized'|'plain_text'; delivery?:Change};
export type Session = {id:string; title:string; profile:string; archived?:number; ui_state?:string|null; workspace_id?:string|null; workspace_name?:string|null};
export type Workspace = {id:string; name:string};
export type Index = {sessions:Session[]; profiles:{name:string;model?:string}[]; workspaces:Workspace[]; default_profile?:string; workbench?:{version:1;controller:Controller;daily?:Controller;handles:Handle[];channels:Channel[];file_delivery_gate:boolean;file_delivery_gate_workspace_ids?:string[];text_attachments?:boolean}};
export type Turn = {id:string; message:string; response:string|null; partial?:string; attachment_names?:string[]; state:string; model_family?:string; reason?:string|null; artifacts?:string[]; workbench?:{delegations:Node[]; controller?:Controller}};
export type Detail = {revision:number;session:Session;turns:Turn[]; active:string|null;workbench?:{version:1;controller:Controller;context?:Context;channels:Channel[];worktrees:Worktree[]}};
export type Metric = {turn_id:string;output_tps:number|null;window_ms:number;source:'reported'|'estimated'|'unavailable'};
export const stateLabels:Record<string,string> = {QUEUED:'排队中',RUNNING:'执行中',COMPLETED:'已完成',FAILED:'失败',LIMITED:'预算已达上限',CANCELLED:'已取消',INTERRUPTED:'已中断',PAUSED:'暂停',WAITING_USER:'待确认',SKIPPED:'未执行'};
export const channelLabels:Record<Channel['state'],string> = {unknown:'未验证',healthy:'正常',degraded:'不稳定',open:'冷却中',half_open:'试探中'};
export const changeLabels:Record<Change['status'],string> = {pending:'待检查',passed:'检查通过',failed:'检查失败',blocked:'已拦截',not_checked:'未检查'};
export const eventLabels:Record<string,string> = {channel_changed:'切换渠道',channel_open:'熔断冷却',attempt_retry:'退避重试',started:'开始执行',failed:'节点失败',completed:'节点完成',worktree_created:'已创建独立 Worktree',retry_node:'重新执行',takeover_node:'换模型接管',cancelled:'已取消'};
export const endStates = new Set(['COMPLETED','FAILED','LIMITED','CANCELLED']);
export type PrefixProof = [string|null,string,string[]];
export function prefixProof(lead:Controller, handles:Handle[], mentions:string[], last?:Turn):PrefixProof|null {
  if(!lead.family)return null;
  const families=[...new Set(handles.filter(h=>mentions.includes(h.id)).flatMap(h=>h.families??[]))].sort();
  if(!(last && (last.model_family??'legacy')!==lead.family) && families.every(f=>f===lead.family))return null;
  return [last?.id??null,lead.family,families];
}
export function mentioned(text:string,known:string[]) {
  const seen=new Set<string>();
  for(const hit of text.matchAll(/(?<![\w.@/-])@([a-z0-9][a-z0-9._-]{0,39})(?![\w.-])/gi)) {
    const id=hit[1]!.toLowerCase(); if(known.includes(id))seen.add(id);
  }
  return [...seen];
}
export function mentionAt(text:string,caret:number) {
  const hit=/(?<![\w.@/-])@([a-z0-9][a-z0-9._-]{0,39})?$/i.exec(text.slice(0,caret));
  return hit?{start:hit.index,end:caret+(/^[a-z0-9._-]*/i.exec(text.slice(caret))?.[0].length??0),query:hit[1]?.toLowerCase()??''}:null;
}
export async function api<T>(path:string,data?:unknown):Promise<T>{
  const response=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-AgentHarness':'local'},body:JSON.stringify(data)});
  const value=await response.json(); if(!response.ok) throw new Error(value.error||`请求失败（${response.status}）`);return value;
}
// Quote is inert text: it cannot create mentions or a leading /research command.
export function quoteDraft(handle:string,summary:string):string {
 const plain=(s:string)=>s.replaceAll('@','＠').replace(/[\r\n\u2028\u2029]+/g,' ').trim();
 return `引用节点 ${plain(handle).slice(0,40)}：${plain(summary).slice(0,500)}\n追问：`;
}
