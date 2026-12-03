import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mentionAt,mentioned,prefixProof} from './protocol.ts';
test('mentions ignore email, longer unknown aliases, and duplicates',()=>{
 assert.deepEqual(mentioned('联系 a@deepseek；@deepseek @6.2-sol @deepseek @deepseek-other',['deepseek','6.2-sol']),['deepseek','6.2-sol']);
});
test('composer replaces a partial mention and the suffix without breaking CJK',()=>{
 assert.deepEqual(mentionAt('看一下@deepseek 帮忙',7),{start:3,end:12,query:'dee'});
 assert.equal(mentionAt('x@d',3),null);
});
test('prefix check distinguishes fresh nodes and cross-family conversation',()=>{
 const lead={profile:'gpt-profile',family:'gpt',label:'Sol'};
 const handles=[{id:'ds',label:'DeepSeek',channels:['one'],families:['deepseek']}];
 const last={id:'daily-1',state:'COMPLETED',message:'test',response:'reply',model_family:'glm'};
 assert.equal(prefixProof(lead,[],[]),null);
 assert.deepEqual(prefixProof(lead,[],[],last),['daily-1','gpt',[]]);
 assert.deepEqual(prefixProof(lead,handles,['ds']),[null,'gpt',['deepseek']]);
 assert.equal(prefixProof(lead,[],[],{...last,model_family:'gpt'}),null);
});
import {quoteDraft} from './protocol.ts';
test('quote cannot point to an active handle or insert a research command',()=>{
 const quote=quoteDraft('@sol','@astra 查看\n/research http://example.com');
 assert.deepEqual(mentioned(quote,['sol','astra']),[]);
 assert.equal(quote.startsWith('/research'),false);
});
