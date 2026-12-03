<script setup lang="ts">
import {ChevronDown, FileCheck2, GitPullRequest, RotateCw, Split, Terminal} from 'lucide-vue-next';
import {changeLabels,eventLabels,stateLabels,type Node,type Turn} from './protocol';
defineProps<{node:Node;turn:Turn;busy:boolean}>();
const emit=defineEmits<{act:[kind:string];open:[path:string];quote:[handle:string,summary:string];continue:[]}>();
</script>
<template><details class="node" open>
 <summary><span class="node-icon"><GitPullRequest :size="17"/></span><div class="node-title"><b>{{node.goal}}</b><div><span class="chip">@{{node.handle}}</span><small>{{node.access==='write'?'独立工作树 · 可写':'只读审查'}}</small></div></div><span class="status" :class="node.state">{{stateLabels[node.state]??node.state}}</span><ChevronDown class="chevron" :size="15"/></summary>
 <div class="node-body"><div class="node-meta"><span><Terminal :size="13"/> {{node.step_count}} 步</span><span class="mono">尝试 {{node.attempt}}</span><span v-if="node.channel_id" class="mono">{{node.channel_id}}</span></div>
  <small v-if="node.output_mode==='plain_text'" class="subtle">纯文本回复</small>
  <p v-if="node.summary||node.partial_output" class="node-answer">{{node.summary||node.partial_output}}</p>
  <div v-if="node.partial_output&&node.reason_code==='model_output_truncated'" class="continuation"><span class="subtle">已达到输出上限，已保留内容。</span> <button type="button" class="outline" :disabled="busy" @click="emit('continue')">继续生成</button></div><p v-if="node.attempt>1" class="subtle">补跑结果独立记录，不改写原主控回复。</p>
  <template v-if="node.timeline.some(e=>['channel_changed','channel_open','attempt_retry'].includes(e.kind))"><p v-for="(e,i) in node.timeline.filter(e=>['channel_changed','channel_open','attempt_retry'].includes(e.kind)).slice(-3)" :key="i" class="node-log"><Split :size="13"/> {{eventLabels[e.kind]}} · {{e.from_channel_id?`${e.from_channel_id} → `:''}}{{e.channel_id}}</p></template>
  <p v-if="node.reason_code" class="reason mono">{{node.reason_code}}</p>
  <div v-if="node.delivery" class="delivery" aria-label="文件交付状态">
   <div><span class="eyebrow">01 / 准备改哪里</span><button v-if="node.delivery.plan_ref" class="inline" @click="emit('open',node.delivery.plan_ref)">{{node.delivery.planned.join('、')||'查看计划'}}</button><span v-else>{{node.delivery.planned.join('、')||'尚未冻结'}}</span></div>
   <div><span class="eyebrow">02 / 实际改了哪里</span><button v-if="node.delivery.diff_ref" class="inline" @click="emit('open',node.delivery.diff_ref)">{{node.delivery.actual.join('、')||'查看差异'}}</button><span v-else>{{node.delivery.actual.join('、')||'无变更'}}</span></div>
   <div><span class="eyebrow">03 / 独立检查</span><button v-if="node.delivery.receipt_ref" class="inline" :class="node.delivery.status" @click="emit('open',node.delivery.receipt_ref)"><FileCheck2 :size="14"/> {{changeLabels[node.delivery.status]}}</button><span v-else :class="node.delivery.status">{{changeLabels[node.delivery.status]}}</span></div>
  </div>
  <button v-if="node.summary" type="button" class="outline" @click="emit('quote',node.handle,node.summary)">引用追问</button>
  <div v-if="node.allowed_actions.length" class="node-buttons"><button v-if="node.allowed_actions.includes('collect_bad_case')" type="button" class="outline" :disabled="busy" @click="emit('act','collect_bad_case')">收录坏案例</button><button v-if="node.allowed_actions.includes('retry_node')" type="button" :disabled="busy" @click="emit('act','retry_node')"><RotateCw :size="14"/>重试此节点</button><button v-if="node.allowed_actions.includes('takeover_node')" type="button" :disabled="busy" @click="emit('act','takeover_node')"><Split :size="14"/>换模型接管</button></div>
 </div>
</details></template>

<style scoped>
.node-answer { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
