<script setup lang="ts">
import {computed,ref,shallowRef,watch} from 'vue';
import {EditorContent,useEditor} from '@tiptap/vue-3';
import {Extension,type JSONContent} from '@tiptap/core';
import Mention from '@tiptap/extension-mention';
import Document from '@tiptap/extension-document';
import Paragraph from '@tiptap/extension-paragraph';
import Text from '@tiptap/extension-text';
import type {SuggestionProps} from '@tiptap/suggestion';
import {ArrowUp,AtSign,Folder,Paperclip,ShieldCheck,Square,X} from 'lucide-vue-next';
import {channelLabels,mentioned,quoteDraft,type Attachment,type Channel,type Handle} from './protocol';
const p=defineProps<{handles:Handle[];channels:Channel[];controller:string;dailyLabel?:string;workspace:string;tps:string;gateAvailable:boolean;attachmentsAvailable:boolean;active:boolean;busy:boolean}>();
const emit=defineEmits<{send:[text:string,handles:string[],gate:boolean,writePaths:string[],allowChecks:boolean,attachments:Attachment[]];cancel:[]}>();
const text=ref(''),gate=ref(false),write=ref(''),showWrite=ref(false),selected=ref(0),composing=ref(false),submitError=ref('');
const attachments=ref<Attachment[]>([]),fileInput=ref<HTMLInputElement>(),attaching=ref(false),dragging=ref(false),attachmentError=ref('');
let draftRevision=0;
const checks=ref(false),showSlots=ref(false),slotNotice=ref('');
const slot=ref(localStorage.getItem('ah-preview-dev-slot')??'');
const menu=shallowRef<SuggestionProps<Handle>|null>(null);
const tags=computed(()=>mentioned(text.value,p.handles.map(h=>h.id)));
watch(tags,(items)=>{if(!items.length){gate.value=false;write.value='';showWrite.value=false;checks.value=false;}});
const matches=computed(()=>composing.value?[]:menu.value?.items??[]);
function health(h:Handle){return p.channels.find(c=>c.id===h.channels[0])?.state??'unknown';}
function pick(item:Handle){if(!composing.value)menu.value?.command({id:item.id,label:item.label});}
function send(){
 const msg=text.value.trim()||(attachments.value.length?'请阅读本轮附件。':'');if(!msg||p.busy||attaching.value||composing.value||editor.value?.view.composing)return;
 if(msg.length>4000){submitError.value='消息超过 4000 字符，请先缩短。';return;}
 submitError.value='';emit('send',msg,tags.value,p.gateAvailable&&tags.value.length>0&&gate.value,showWrite.value&&tags.value.length?[...new Set(write.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean))]:[],tags.value.length>0&&showWrite.value&&checks.value,[...attachments.value]);
}
const editor=useEditor({
 extensions:[Document,Paragraph,Text,Mention.configure({
  deleteTriggerWithBackspace:true,HTMLAttributes:{class:'mention-chip'},
  renderText:({node})=>`@${node.attrs.id}`,
  suggestion:{char:'@',items:({query})=>p.handles.filter(h=>h.id.startsWith(query.toLowerCase())).slice(0,8),
   render:()=>({onStart:props=>{menu.value=props;selected.value=0;},onUpdate:props=>{menu.value=props;selected.value=0;},onExit:()=>{menu.value=null;},onKeyDown:({view,event})=>{
    if(composing.value||view.composing||event.isComposing||event.keyCode===229)return false;
    const count=matches.value.length;if(!count)return false;
    if(event.key==='ArrowDown'||event.key==='ArrowUp'){selected.value=(selected.value+count+(event.key==='ArrowDown'?1:-1))%count;return true;}
    if((event.key==='Enter'&&!event.shiftKey)||event.key==='Tab'){const item=matches.value[selected.value];if(item)pick(item);return true;}
    return false;
   }})}
 }),Extension.create({name:'workbenchMentionBackspace',priority:110,addKeyboardShortcuts(){return {Backspace:()=>{
   const ed=this.editor,{selection}=ed.state;if(ed.view.composing||composing.value||!selection.empty)return false;
   const {$from}=selection;if($from.nodeBefore?.text!==' '||$from.parentOffset<2)return false;
   // Mention inserts a separator; remove it with the atom at the freshly inserted boundary.
   const before=ed.state.doc.resolve($from.pos-1).nodeBefore;
   if(before?.type.name!=='mention')return false;
   return ed.commands.deleteRange({from:$from.pos-1-before.nodeSize,to:$from.pos});
 }};}})],
 editorProps:{attributes:{role:'textbox','aria-label':'消息','aria-multiline':'true',class:'workbench-input',spellcheck:'false'},
 handleDOMEvents:{compositionstart:()=>{composing.value=true;draftRevision++;return false;},compositionend:()=>{composing.value=false;return false;},
 keydown:(view,event)=>event.isComposing||event.keyCode===229||composing.value||view.composing,
 beforeinput:(view,event)=>{
   if((event.inputType==='insertParagraph'||event.inputType==='insertLineBreak')
       &&(event.isComposing||composing.value||view.composing)){event.preventDefault();return true;}
   return false;
 },blur:()=>{composing.value=false;return false;}},
 handleKeyDown:(view,event)=>{
   if(event.isComposing||event.keyCode===229||composing.value||view.composing)return false;
   if(event.key!=='Enter'||event.altKey||event.ctrlKey||event.metaKey)return false;
   event.preventDefault();
   if(event.shiftKey)editor.value?.commands.splitBlock();
   else if(matches.value.length){const item=matches.value[selected.value];if(item)pick(item);}
   else if(!event.repeat)send();
   return true;
 },
 handlePaste:(view,event)=>{const plain=event.clipboardData?.getData('text/plain');if(!plain)return false;editor.value?.commands.insertContent(blocks(plain.slice(0,4000)));return true;}},
 onUpdate:({editor})=>{draftRevision++;text.value=editor.getText({blockSeparator:'\n'});submitError.value='';}
});
function blocks(value:string):JSONContent[]{return value.replace(/\r\n?/g,'\n').split('\n').map(line=>({type:'paragraph',...(line?{content:[{type:'text',text:line}]}:{})}));}
function append(value:string){const ed=editor.value;if(!ed)return;if(ed.isEmpty){ed.commands.setContent({type:'doc',content:blocks(value)});ed.commands.focus('end');}else ed.chain().focus('end').insertContentAt(ed.state.doc.content.size,blocks(value)).run();}
function quote(handle:string,summary:string){append(quoteDraft(handle,summary));}
function insert(){editor.value?.chain().focus().insertContent([{type:'text',text:' @'}]).run();}
async function addFiles(files:File[]){
 if(!p.attachmentsAvailable||p.busy||attaching.value)return;
 attachmentError.value='';attaching.value=true;
 const errors:string[]=[];const encoder=new TextEncoder();
 let total=attachments.value.reduce((n,f)=>n+encoder.encode(f.text).length,0);
 try{for(const f of files){
   const name=f.name;
   if(attachments.value.length>=4){errors.push('最多添加 4 个附件。');break;}
   if(attachments.value.some(i=>i.name.toLowerCase()===name.toLowerCase())){errors.push(`${name} 已添加。`);continue;}
   if(!/\.(txt|md|markdown|jsonl?|py|[cm]?js|jsx|tsx?|vue|css|html?|xml|ya?ml|toml|ini|cfg|csv|sql|sh|ps1|bat|rs|go|java|kt|c|cpp|h|hpp|cs|rb|php|swift|lua|r|svelte|scss|diff|patch|log)$/i.test(name)||/(^|[ ._-])(env|(?:api|ssh|private)[-_ ]?keys?|credentials?|secrets?|passwords?|tokens?|id[_-](?:rsa|dsa|ecdsa|ed25519))($|[ ._-])/i.test(name)){errors.push('不支持该文件类型，或文件疑似包含凭据。');continue;}
   if(f.size>65536||total+f.size>131072){errors.push(`${name} 超出附件大小限制。`);continue;}
   try{
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
    if(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|-----BEGIN (?:[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?|PGP SECRET KEY BLOCK)-----|\b(?:sk-[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{25,}|(?:AKIA|ASIA)[A-Z0-9]{16})\b/i.test(text)){errors.push(`${name} 不是安全的文本附件。`);continue;}
    attachments.value.push({name,text});draftRevision++;total+=f.size;
   }catch{errors.push(`${name} 无法读取为 UTF-8 文本。`);}
 }}finally{attachmentError.value=errors.join(' ');attaching.value=false;}
}
function fileDrag(event:DragEvent){if(p.attachmentsAvailable&&event.dataTransfer?.types.includes('Files')){event.preventDefault();event.dataTransfer.dropEffect='copy';dragging.value=true;}}
function fileLeave(event:DragEvent){if(!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node|null))dragging.value=false;}
function fileDrop(event:DragEvent){if(!event.dataTransfer?.types.includes('Files'))return;event.preventDefault();event.stopPropagation();dragging.value=false;void addFiles(Array.from(event.dataTransfer.files));}
function filesChosen(event:Event){const input=event.target as HTMLInputElement;void addFiles(Array.from(input.files??[]));input.value='';}
function reset(expected?:number){if(expected!==undefined&&(expected!==draftRevision||composing.value))return;editor.value?.commands.clearContent();write.value='';gate.value=false;showWrite.value=false;checks.value=false;attachments.value=[];attachmentError.value='';}
function research(){if(!text.value.trim())append('/research ');else submitError.value='请在第一行填写 /research 加 GitHub 仓库查询词或公开 HTTPS 链接。';}
function updateSlot(event:Event){
 const id=(event.target as HTMLSelectElement).value;
 const options=new Map(p.handles.map(h=>[h.id,h]));
 const from=options.get(slot.value)?.families?.[0],to=options.get(id)?.families?.[0];
 slotNotice.value=from&&to&&from!==to?`模板槽位从 ${from} 切换到 ${to}。仅改变之后插入的点将标签，不改变权限。`:'';
 slot.value=id;localStorage.setItem('ah-preview-dev-slot',id);
}
function repoImport(){if(!text.value.trim())append('/repo-fetch owner/repo@<40位提交SHA>\n');else submitError.value='请在空草稿第一行输入 /repo-fetch owner/repo@提交 SHA，第二行指定只读节点。';}
function template(){const tag=p.handles.some(h=>h.id===slot.value)?`@${slot.value} `:'';append(tag+'应用开发\n目标：\n约束／不做：\n涉及文件：\n验收：\n先给出实施方案和验证步骤；仅按显式文件授权执行。');}
function draftStamp(){return draftRevision;}
function removeAttachment(i:number){attachments.value.splice(i,1);draftRevision++;}
defineExpose({reset,quote,draftStamp});
</script>
<template>
 <form class="composer" :class="{dragging}" @submit.prevent="send" @dragover.capture="fileDrag" @dragleave="fileLeave" @drop.capture="fileDrop">
  <div v-if="matches.length" class="mention-pop" role="listbox" aria-label="选择模型节点">
   <div class="eyebrow">选择模型通道 <kbd>↑↓</kbd> <kbd>↵</kbd></div>
   <button v-for="(h,i) in matches" :key="h.id" type="button" role="option" :aria-selected="i===selected" @mousedown.prevent @click="pick(h)"><span class="model-avatar" :class="`model-${i%4}`"><AtSign :size="13"/></span><strong>@{{h.id}}</strong><span class="model-label">{{h.label}}</span><small><i class="dot" :class="health(h)"></i>{{channelLabels[health(h)]}}</small></button>
  </div>
  <div v-if="attachments.length" class="attachment-list" aria-label="待发送附件">
   <span v-for="(file,i) in attachments" :key="file.name" class="attachment-tag"><Paperclip :size="13"/>{{file.name}}<button type="button" class="icon-btn" :aria-label="`移除附件 ${file.name}`" :disabled="busy" @click="removeAttachment(i)"><X :size="13"/></button></span>
  </div>
  <div class="editor-line"><template v-if="attachmentsAvailable"><input ref="fileInput" type="file" multiple hidden aria-label="选择文本附件" @change="filesChosen"/><button class="icon-btn" type="button" aria-label="添加附件" title="添加只读文本附件" :disabled="busy||attaching" @click="fileInput?.click()"><Paperclip :size="17"/></button></template><button class="icon-btn mention-trigger" type="button" title="选择模型" :disabled="!handles.length" @click="insert"><AtSign :size="16"/></button><div class="editor"><span v-if="!text" class="tiptap-placeholder" aria-hidden="true">描述任务，输入 @ 指定模型节点…</span><EditorContent :editor="editor"/></div><div class="composer-tools final-actions"><button v-if="active" type="button" class="icon-btn" title="取消当前轮" @click="emit('cancel')"><Square :size="14"/></button><button type="submit" class="send" aria-label="发送" :disabled="busy||attaching||(!text.trim()&&!attachments.length)"><ArrowUp :size="18"/></button></div></div>
  <p v-if="attachmentError" class="reason" role="status">{{attachmentError}}</p>
  <p v-if="submitError" class="reason" role="status">{{submitError}}</p>
  <div v-if="showWrite&&tags.length" class="write-panel"><label>允许子任务修改的仓库相对路径（每行一个）<textarea v-model="write" rows="2" maxlength="400" placeholder="src/parser.py"/></label><small>仅在独立 Worktree 内生成候选，不回写原仓库。</small><label><input v-model="checks" type="checkbox"/>允许离线运行已授予的 tests/ Python 单测</label></div>
  <div v-if="handles.length" class="composer-grant"><button class="outline" type="button" @click="template">应用开发模板</button> <button class="outline" type="button" @click="showSlots=!showSlots">模板设置</button> <button v-if="dailyLabel" class="outline" type="button" @click="research">公开资料调研</button> <button v-if="dailyLabel" class="outline" type="button" @click="repoImport">只读导入仓库</button></div>
  <div v-if="showSlots" class="write-panel"><label>开发模板默认节点 <select :value="slot" @change="updateSlot"><option value="">不自动点将</option><option v-for="model in handles" :key="model.id" :value="model.id">@{{model.id}}</option></select></label><p v-if="slotNotice" class="subtle" role="status">{{slotNotice}}</p></div>
  <div v-if="tags.length" class="composer-grant"><button class="text-btn grant" type="button" @click="showWrite=!showWrite"><Folder :size="13"/> {{workspace}} · 文件授权</button></div>
  <div class="composer-meta"><span class="mono speed">{{tps}}</span><span class="controller-label"><i class="dot warm"></i>{{dailyLabel&&!tags.length?'只读对话':'主控'}} <b>{{dailyLabel&&!tags.length?dailyLabel:controller}}</b></span><label class="switch"><ShieldCheck :size="14"/> 交付门禁 <input v-model="gate" type="checkbox" :disabled="!gateAvailable||!tags.length" aria-label="文件交付门禁"/><i aria-hidden="true"></i></label></div>
 </form>
</template>

<style scoped>
.composer.dragging { outline: 2px dashed #677aff; outline-offset: 3px; }
.attachment-list { display: flex; flex-wrap: wrap; gap: .45rem; padding: .3rem .45rem; }
.attachment-tag { display: inline-flex; align-items: center; gap: .3rem; border: 1px solid currentColor; border-radius: .55rem; padding-left: .45rem; max-width: 100%; overflow-wrap: anywhere; font-size: .8rem; }
.attachment-tag .icon-btn { width: 1.65rem; height: 1.65rem; }
</style>
