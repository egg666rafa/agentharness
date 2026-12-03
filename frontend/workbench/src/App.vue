<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue';
import {Activity, Archive, ArrowUpRight, Boxes, ChevronLeft, CircleHelp, Folder, GitBranch, Layers3, Menu, Monitor, PanelRight, Plus, Radio, Search, X} from 'lucide-vue-next';
import Composer from './Composer.vue';
import NodeCard from './NodeCard.vue';
import {api,channelLabels,stateLabels,type Attachment,type Continuation,type Change,type Detail,type Index,type Metric,type Node,type Turn} from './protocol';
import * as fixture from './demo';
const demo=new URLSearchParams(location.search).get('demo')==='1';
const index=ref<Index>(demo?structuredClone(fixture.index):{sessions:[],profiles:[],workspaces:[]});
const detail=ref<Detail|null>(demo?structuredClone(fixture.detail):null), selected=ref(demo?'demo':''), workspace=ref(''), filter=ref('all'), query=ref(''), showSearch=ref(false), hideInspector=ref(false), busy=ref(false), fault=ref(''), connection=ref(demo?'demo':'idle'), metric=ref<Metric|null>(null), left=ref(false), right=ref(false), composer=ref<InstanceType<typeof Composer>>(), take=ref<{turn:Turn;node:Node;handle:string}|null>(null), preview=ref<{title:string;text:string}|null>(null);
const rows=computed(()=>index.value.sessions.filter(s=>(filter.value==='archive'?s.archived:!s.archived)&&s.title.toLowerCase().includes(query.value.trim().toLowerCase())));
const openSessions=computed(()=>rows.value.filter(s=>s.ui_state)), endedSessions=computed(()=>rows.value.filter(s=>!s.ui_state));
const handles=computed(()=>index.value.workbench?.handles??[]), channels=computed(()=>detail.value?.workbench?.channels??index.value.workbench?.channels??[]);
const controller=computed(()=>detail.value?.workbench?.controller.label??index.value.workbench?.controller.label??index.value.profiles.find(p=>p.name===(detail.value?.session.profile??index.value.default_profile))?.model??detail.value?.session.profile??'从宿主配置读取');
const context=computed(()=>detail.value?.workbench?.context), percent=computed(()=>context.value?.limit?Math.floor(100*context.value.used/context.value.limit):0);
const workspaceName=computed(()=>detail.value?.session.workspace_name??index.value.workspaces.find(w=>w.id===workspace.value)?.name??'纯聊天');
const tps=computed(()=>metric.value?.turn_id===detail.value?.active&&metric.value?.output_tps!=null?`${metric.value.output_tps.toFixed(1)} Token/s${metric.value.source==='estimated'?'（估算）':''}`:'— Token/s');
const last=computed(()=>detail.value?.turns.find(t=>t.id===detail.value?.active)??detail.value?.turns.at(-1));
const gateAvailable=computed(()=>!!index.value.workbench?.file_delivery_gate&&(demo||!!index.value.workbench?.file_delivery_gate_workspace_ids?.includes(detail.value?.session.workspace_id??workspace.value)));
let source:EventSource|undefined, generation=0, reconcileTimer:ReturnType<typeof setTimeout>|undefined;
const list=ref<HTMLElement>();
function error(e:unknown){fault.value=e instanceof Error?e.message:'操作失败';}
async function refresh(){if(demo)return;index.value=await api<Index>('index');}
function reconcile(){if(reconcileTimer)return;reconcileTimer=setTimeout(()=>{reconcileTimer=undefined;void refresh().catch(error);},400);}
function choose(id:string){if(id!==selected.value){selected.value=id;detail.value=null;metric.value=null;} left.value=false;}
function newSession(){pendingSend=null;choose('');workspace.value='';}
function update(value:Detail){const before=detail.value?.turns.at(-1)?.state;detail.value=value;if(before!==value.turns.at(-1)?.state)reconcile();}
watch(selected,async(id)=>{source?.close();metric.value=null;const n=++generation;if(demo){detail.value=id==='demo'?structuredClone(fixture.detail):id?{revision:1,session:index.value.sessions.find(s=>s.id===id)!,active:null,turns:[]}:null;return;}if(!id){connection.value='idle';return;}try {const d=await api<Detail>(`sessions/${id}`);if(n!==generation)return;update(d);connection.value='connecting';const stream=new EventSource(`/api/sessions/${id}/events`);source=stream;stream.onopen=()=>{if(n===generation)connection.value='live';};stream.onerror=()=>{if(n===generation){connection.value='reconnecting';metric.value=null;}};stream.addEventListener('snapshot',e=>{if(n!==generation)return;try{update(JSON.parse((e as MessageEvent).data));connection.value='live';}catch{fault.value='收到无效会话快照';}});stream.addEventListener('workbench.metrics',e=>{if(n===generation)try{metric.value=JSON.parse((e as MessageEvent).data);}catch{metric.value=null;}});}catch(e){if(n===generation){connection.value='error';error(e);}}});
watch(()=>detail.value?.turns.length,()=>void nextTick(()=>list.value?.scrollTo({top:list.value.scrollHeight})));
let pendingSend:{key:string;id:string;request_id:string}|null=null;
async function send(message:string,mentions:string[],gate:boolean,write_paths:string[],allow_checks:boolean,attachments:Attachment[]=[],continue_from?:Continuation){if(busy.value)return;if(write_paths.length&&!mentions.length){fault.value='为文件授权前，请先指定模型节点。';return;}const sender=composer.value,stamp=sender?.draftStamp();busy.value=true;fault.value='';try{
 if(demo){if(!detail.value)detail.value={revision:1,session:fixture.detail.session,active:null,turns:[]};detail.value.turns.push({id:crypto.randomUUID(),message,response:'演示数据：不会调用模型、修改文件或发送请求。',state:'COMPLETED'});composer.value?.reset();return;}
 const wb=index.value.workbench, lead=(mentions.length?wb?.controller:wb?.daily??wb?.controller);
 const key=JSON.stringify({message,mentions,gate,write_paths,allow_checks,attachments,continue_from});let id=selected.value||pendingSend?.id||'';
 if(!id){const s=await api<SessionCreated>('sessions',{workspace_id:workspace.value||null,...(lead?{profile:lead.profile}:{})});id=s.id;}
 if(pendingSend?.key!==key||pendingSend.id!==id)pendingSend={key,id,request_id:crypto.randomUUID()};
 await api(`sessions/${id}/messages`,{message,request_id:pendingSend.request_id,...(lead?{profile:lead.profile}:{}),...(wb?.daily||mentions.length||gate||write_paths.length?{orchestration:{mentions,file_delivery_gate:gate,write_paths,...(allow_checks?{allow_checks:true}:{}),...(attachments.length?{attachments}:{}),...(continue_from?{continue_from}:{})}}:{})});pendingSend=null;if(!continue_from&&sender===composer.value)sender?.reset(stamp);if(!selected.value)choose(id);await refresh();
 }catch(e){error(e);}finally{busy.value=false;}}
function continueOutput(turn:Turn,node?:Node){
 if(detail.value?.active||busy.value)return;
 const handle=node?.handle;
 void send((handle?`@${handle} `:'')+'请从上次截断的位置继续生成，只输出后续内容，不要重复已输出的内容。',
   handle?[handle]:[],false,[],false,[],{turn_id:turn.id,...(node?{node_id:node.id}:{})});
}
type SessionCreated={id:string};
async function act(turn:Turn,action:string,node?:Node,handle?:string){busy.value=true;fault.value='';try{if(demo){if(action==='collect_bad_case')return;if(node){node.state='QUEUED';node.attempt++;node.allowed_actions=[];if(handle)node.handle=handle;}else if(context.value){context.value.used=Math.max(0,context.value.used-5600);context.value.archives++;}return;}
 await api(`turns/${turn.id}/workbench-actions`,{action,request_id:crypto.randomUUID(),...(node?{node_id:node.id,expected_attempt:node.attempt}:{}),...(handle?{handle}:{})});
 if(action==='collect_bad_case')preview.value={title:'已提交收录',text:'只记录结构化异常信号，不保存聊天正文或文件内容。'};
 }catch(e){error(e);}finally{busy.value=false;}}
function nodeAction(turn:Turn,node:Node,action:string){if(action==='takeover_node')take.value={turn,node,handle:''};else void act(turn,action,node);}
async function cancel(){if(!detail.value?.active)return;if(demo){detail.value.active=null;return;}try{await api(`turns/${detail.value.active}/cancel`,{});}catch(e){error(e);}}
async function artifact(turn:Turn,path:string){if(demo){preview.value={title:path,text:'演示收据 · 不代表真实文件。'};return;}try{const p=await api<{lines:{text:string}[]}>(`turns/${turn.id}/${path.startsWith('delegations/')?'workbench-artifact':'artifact'}?`+new URLSearchParams({path}));preview.value={title:path,text:p.lines.map(l=>l.text).join('\n')};}catch(e){error(e);}}
onMounted(async()=>{if(demo){metric.value={turn_id:'t',output_tps:24.8,window_ms:1000,source:'estimated'};return;}try{await refresh();const initial=index.value.sessions.find(s=>s.ui_state&&!s.archived)??index.value.sessions.find(s=>!s.archived);if(initial)choose(initial.id);}catch(e){error(e);}});
onBeforeUnmount(()=>{source?.close();if(reconcileTimer)clearTimeout(reconcileTimer);});
</script>
<template>
 <div class="shell" :class="{hideInspector}">
  <aside class="sidebar" :class="{mobileOpen:left}">
   <div class="brand"><div class="brand-logo"><Boxes :size="17"/></div><div><b>AgentHarness</b><span>本地工作台</span></div><button class="mobile icon-btn" title="关闭会话" @click="left=false"><X :size="18"/></button></div>
   <button class="new" @click="newSession"><Plus :size="15"/> 新会话</button>
   <button class="new" @click="showSearch=!showSearch;query=''" :aria-expanded="showSearch"><Search :size="15"/> 搜索会话</button>
   <input v-if="showSearch" v-model="query" class="sidebar-search" placeholder="搜索会话标题" aria-label="搜索会话标题"/>
   <div class="side-label"><span>{{filter==='archive'?'已归档':'进行中'}}</span><span class="count">{{openSessions.length}}</span></div>
   <button v-for="s in openSessions" :key="s.id" :class="['session', {selected:selected===s.id}]" @click="choose(s.id)"><span><b>{{s.title}}</b></span><i class="dot" :class="s.ui_state==='RUNNING'?'healthy':'unknown'" :title="stateLabels[s.ui_state??'']??s.ui_state??''"></i></button>
   <div v-if="!openSessions.length" class="side-empty">暂无进行中会话</div>
   <div class="side-label"><span>已结束</span><span class="count">{{endedSessions.length}}</span></div>
   <button v-for="s in endedSessions" :key="s.id" :class="['session', {selected:selected===s.id}]" @click="choose(s.id)"><span><b>{{s.title}}</b></span></button>
   <div v-if="!endedSessions.length" class="side-empty">暂无记录</div>
   <footer><button class="text-btn" @click="filter=filter==='all'?'archive':'all'"><Archive :size="15"/> {{filter==='archive'?'返回会话':'归档会话'}}</button><a v-if="!demo" href="/"><ChevronLeft :size="15"/> 旧版工作台</a><span v-else class="demo"><CircleHelp :size="14"/> 演示模式 · 无真实请求</span></footer>
  </aside>
  <main class="main"><header class="top"><button class="mobile icon-btn" title="展开会话" @click="left=!left"><Menu :size="19"/></button><div><h1>{{detail?.session.title??'新会话'}}</h1></div><div class="top-actions"><span class="connection"><i class="dot" :class="connection==='live'||demo?'healthy':'unknown'"/>{{({live:'已连接',reconnecting:'重连中',connecting:'连接中',error:'未连接',demo:'模拟 SSE',idle:'仅本机'})[connection]}}</span><button class="desktop icon-btn" type="button" :aria-pressed="!hideInspector" title="切换环境侧栏" @click="hideInspector=!hideInspector"><PanelRight :size="16"/></button><button class="mobile icon-btn" title="查看环境侧栏" @click="right=!right;hideInspector=false"><PanelRight :size="17"/></button></div></header>
   <div ref="list" class="flow"><div class="flow-inner">
    <div v-if="!detail?.turns.length" class="empty"><div class="brand-logo"><Layers3 :size="23"/></div><h2>开始一个任务</h2><p>{{index.workbench?.daily ? `默认只读对话：${index.workbench.daily.label}。输入 @ 按需选择模型节点。` : '可以直接和主控对话，也可以用 @ 选择模型通道、把独立工作交给多个节点。'}}</p><label v-if="!selected&&index.workspaces.length">工作区 <select v-model="workspace"><option value="">纯聊天</option><option v-for="w in index.workspaces" :key="w.id" :value="w.id">{{w.name}}</option></select></label><p v-if="!index.workbench" class="subtle">当前服务没有启用模型编排，可以继续发送普通消息。</p></div>
    <article v-for="turn in detail?.turns" :key="turn.id" class="turn"><div class="user-message">{{turn.message}}<div v-if="turn.attachment_names?.length" class="subtle turn-attachments">附件：{{turn.attachment_names.join('、')}}</div></div><div class="reply-heading"><span class="avatar"><Boxes :size="15"/></span><b>{{turn.workbench?.controller?.label??controller}}</b><span class="subtle">· {{stateLabels[turn.state]??turn.state}}</span></div>
     <div class="turn-body"><div v-if="turn.workbench?.delegations.length" class="node-grid"><NodeCard v-for="n in turn.workbench?.delegations" :key="n.id" :node="n" :turn="turn" :busy="busy||!!detail?.active" @continue="continueOutput(turn,n)" @act="nodeAction(turn,n,$event)" @open="artifact(turn,$event)" @quote="(handle,summary)=>composer?.quote(handle,summary)"/></div><p v-if="turn.response||turn.partial" class="reply">{{turn.response||turn.partial}}</p><p v-else-if="!turn.workbench?.delegations.length" class="subtle">{{turn.reason??'等待主控回复…'}}</p><div v-if="turn.reason==='model_output_truncated'&&turn.response" class="continuation"><span class="subtle">已达到单次输出上限，已生成内容已保留。</span> <button type="button" class="outline" :disabled="busy||!!detail?.active" @click="continueOutput(turn)">继续生成</button></div><p v-if="turn.reason==='workbench_file_delivery_not_accepted'" class="reason">文件交付未通过宿主门禁；主控回复不代表通过。</p><div v-if="turn.artifacts?.length" class="file-links"><button v-for="f in turn.artifacts.slice(0,12)" :key="f" class="inline" @click="artifact(turn,f)">{{f}} <ArrowUpRight :size="12"/></button></div></div>
    </article>
   </div></div>
   <div class="bottom"><div v-if="fault" class="fault" role="alert">{{fault}} <button class="icon-btn" title="关闭提示" @click="fault=''"><X :size="15"/></button></div><Composer :key="selected||'fresh'" ref="composer" :handles="handles" :channels="channels" :controller="controller" :daily-label="index.workbench?.daily?.label" :tps="tps" :workspace="workspaceName" :gate-available="gateAvailable" :attachments-available="!!index.workbench?.text_attachments" :active="!!detail?.active" :busy="busy" @send="send" @cancel="cancel"/></div>
  </main>
  <aside class="inspector" :class="{mobileOpen:right}">
   <section class="environment"><div class="section-heading"><h2>环境</h2><button class="mobile icon-btn" title="关闭环境" @click="right=false"><X :size="16"/></button></div>
    <div class="env-row"><Boxes :size="14" class="warm-icon"/> <b>{{controller}}</b></div><div class="env-row"><Monitor :size="14"/> 本机</div><div class="env-row"><Folder :size="14"/> {{workspaceName}}</div>
    <div v-for="w in detail?.workbench?.worktrees" :key="w.node_id" class="env-row tree" :title="w.branch"><GitBranch :size="14"/><span class="truncate">{{w.branch}}</span><small>{{w.state==='active'?'工作树':w.state==='retained'?'已保留':'已释放'}}</small></div><div v-if="!detail?.workbench?.worktrees.length" class="env-row muted"><GitBranch :size="14"/> 无活跃工作树</div>
   </section>
   <section class="context-section"><div class="section-heading"><h2>上下文</h2><button class="outline" :disabled="!context?.can_archive||busy||!last" title="外置归档上下文" @click="last&&act(last,'archive_context')">压缩</button></div>
    <template v-if="context"><div class="measure"><b>已使用 {{percent}}%</b><span class="mono">{{context.used.toLocaleString()}} / {{context.limit.toLocaleString()}}</span></div><progress max="100" :value="Math.min(percent,100)" aria-label="主控上下文水位"/><p class="subtle">{{context.archive_state==='queued'?'等待下一次实际组装':context.archive_state==='applied'?'已用于实际组装':context.archive_state==='failed'?'本次未释放上下文':'估算 · '+context.archives+' 份归档'}}</p></template><p v-else class="subtle">暂无组装数据</p>
   </section>
   <section><div class="section-heading"><h2>渠道健康度</h2><Radio :size="13" class="muted"/></div><div v-for="c in channels" :key="c.id" class="channel"><i class="dot" :class="c.state"/><span>{{c.label}}</span><small>{{channelLabels[c.state]}}{{c.retry_after_seconds?` ${c.retry_after_seconds}s`:''}}</small></div><p v-if="!channels.length" class="subtle">尚未配置编排渠道</p></section>
  </aside>
 </div>
 <div v-if="take||preview" class="overlay" @click.self="take=null;preview=null"><div class="dialog" role="dialog" aria-modal="true" :aria-label="take?'换模型接管':'证据预览'"><button class="close icon-btn" title="关闭" @click="take=null;preview=null"><X :size="18"/></button><template v-if="take"><h2>换模型接管</h2><p>{{take.node.goal}}</p><select v-model="take.handle" aria-label="接管模型"><option value="">选择另一模型</option><option v-for="h in handles.filter(h=>h.id!==take?.node.handle)" :key="h.id" :value="h.id">@{{h.id}}</option></select><button class="outline" :disabled="!take.handle||busy" @click="act(take.turn,'takeover_node',take.node,take.handle);take=null">提交接管</button></template><template v-else-if="preview"><h2>{{preview.title}}</h2><pre>{{preview.text}}</pre></template></div></div>
</template>
