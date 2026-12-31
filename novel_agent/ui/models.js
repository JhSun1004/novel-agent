'use strict';
const modelUI=(()=>{
 let pool=null;
 const describe=c=>c.model+' · '+(c.endpoint||'本机 '+c.port);
 const selected=(list,id)=>list?.entries.find(r=>r.id===id);
 const options=(list,id)=>list.entries.map(r=>opt(r.id,describe(r.config),id)).join('');
 const current=(data,group)=>selected(data,data?.enabled&&data.assignments[group]||data?.primary);
 const writerGroup=mode=>['reader','audit'].includes(mode)?'review':mode==='draft'?'draft':'plan';
 const priceLabel=p=>p?'输入 '+esc(p[0])+' · 输出 '+esc(p[1]):'未填单价';
 const saved=id=>selected(pool,id);
 function library(data,message=''){
   pool=data;
   const list=data.entries.map(r=>`<div class="mr-row"><div class="grow"><b>${esc(r.config.model)}</b>
    ${r.id===data.primary?label('默认','person'):''}
    <small>${modelTarget(r.config)}</small><small>${r.budgetPrices?'按预算 · ':''}${priceLabel(r.budgetPrices||r.prices)}</small></div>
    <div>${btn('w-edit-model','单价',r.id,'plain')}${btn('w-budget','预算',r.id,'plain')}
     ${r.id!==data.primary&&!Object.values(data.assignments).includes(r.id)?btn('w-remove-model','移除',r.id,'plain'):''}</div></div>`).join('');
   modal('模型库与分工',`<div class="mr-box">
    ${message?'<p class="mr-saved" role="status">'+esc(message)+'</p>':''}
    <div class="mr-bar"><b>本书的模型 · ${data.entries.length}</b>${btn('w-add-model','添加模型','','','add')}</div>
    <small>每百万 Token 单价。模型与分工随本书保存，密钥由启动器或环境变量提供。</small>
    ${list||'<p>先添加一个模型。只有一个模型时，所有任务都可以直接使用它。</p>'}
    ${list?form('默认模型',`<select id="mr-primary">${options(data,data.primary)}</select>`):''}
    ${list?`<section class="mr-rules">
     <label class="w-toggle"><input type="checkbox" id="mr-enabled" ${data.enabled?'checked':''}>按任务自动切换模型</label>
     <small>关闭时全部使用默认模型。无法连接时暂停，不会改发其他服务。</small>
     <div id="mr-groups" ${data.enabled?'':'hidden'}>
       <div class="mr-grid">${entries(data.groups).map(([key,name])=>form(name,
         `<select data-group="${key}">${opt('','跟随默认',data.assignments[key]||'')}${options(data,data.assignments[key])}</select>`)).join('')}</div>
       ${btn('w-suggest-model','为建档推荐省钱模型','','plain','spark')}
       <p id="mr-tip" role="status">只比较默认服务内已填单价的模型。请确认模型支持结构化输出。</p>
     </div></section>`:''}
     <small>如有多个外部服务，只有本次启动已连接的地址可用。保存分工后会应用到本书的新请求。添加、移除或修改预算前请先保存当前分工。</small>
    </div>`,btn('close','返回')+(list?btn('w-pool-save','保存分工','','primary'):''),true);
 }
 function suggest(){
   const base=saved($('#mr-primary').value).config;
   const service=c=>c.endpoint||c.port;
   const cost=r=>{const p=r.budgetPrices||r.prices;return p?Number(p[0])*4+Number(p[1]):Infinity};
   const sorted=pool.entries.filter(r=>service(r.config)===service(base)&&Number.isFinite(cost(r))).sort((a,b)=>cost(a)-cost(b));
   if(sorted.length<2)throw Error('请为同一服务的至少两个模型填写单价，再进行比较。');
   $('[data-group="archive"]').value=sorted[0].id;
   $('#mr-tip').textContent='按输入与输出 4 比 1 比较，推荐 '+sorted[0].config.model+'。保存分工后生效。';
 }
 function rules(){
   const assignments={};
   for(const el of panel.querySelectorAll('[data-group]'))if(el.value)assignments[el.dataset.group]=el.value;
   return {primary:$('#mr-primary').value,enabled:$('#mr-enabled').checked,assignments,stamp:pool.stamp};
 }
 function ratesFields(prices){
   return `<div class="usage-rates">${['输入','输出','缓存命中（可选）'].map((name,i)=>form(name,`<input id="mr-rate-${i}" maxlength="24" inputmode="decimal" placeholder="未填写" value="${esc(prices?.[i]??'')}">`)).join('')}</div>`;
 }
 function rates(){
   const p=[0,1,2].map(i=>$('#mr-rate-'+i).value.trim());
   if(!p[2])p.pop();
   return p.some(Boolean)?p:null;
 }
 function priceDialog(id){
   const r=saved(id);
   modal('每百万 Token 单价',`<p class="raw">${esc(describe(r.config))}</p>${ratesFields(r.prices)}
   <p class="tip">按服务商报价填写。同一作品请使用相同币种。保存会重算「用量」中的历史估价，清空可取消。发送前按普通输入价估算。</p>
   ${r.budgetPrices?'<p class="warning">当前预览优先使用预算单价。若要调整，请打开对应模型的「预算」。</p>':''}`,
   btn('w-library','返回')+btn('w-rate-save','保存单价',id,'primary'));
 }
 function removeDialog(id){
   modal('移除模型',`<b class="raw">${esc(describe(saved(id).config))}</b><p>仅从本书的模型列表移除。历史用量、对话和预算都会保留。</p>`,
     btn('w-library','取消')+btn('w-remove-confirm','确认移除',id,'primary'));
 }
 function chooser(response,id){
   if(response.choices.length<2)return '';
   return `<div class="mr-switch">${form('仅本次更换模型',`<select id="mr-override">${opt('','按本书设置',id||'')}${options({entries:response.choices},id)}</select>`)}</div>`;
 }
 function quote(q){
   if(!q?.config.model||!q.calls)return '';
   const money=q.amount===null?'未估价':esc(q.amount);
   return `<div class="mr-quote">
    <div class="mr-bar"><b>${esc(q.group)} · ${esc(q.reason)}</b><strong>${q.amount===null?'未估价':'预计费用 '+money}</strong></div>
    <small>${q.calls} 次请求 · 输入约 ${q.input.toLocaleString()} · 假设输出 ${q.output.toLocaleString()} Token</small>
    <small>${q.prices?(q.viaBudget?'预算单价':'每百万 Token')+' · '+priceLabel(q.prices)+'。未计缓存折扣，按填写币种估算。':'请在「模型库与分工」填写单价。未估价也可能收费。'}实际以账单为准。</small>
    ${q.remaining!==null?'<small>本期预算余额 '+esc(q.remaining)+'</small>':''}
    ${q.remaining!==null&&q.amount!==null&&Number(q.amount)>Number(q.remaining)?'<p class="warning">这次估价超过剩余预算。最后一笔有可能超额。</p>':''}
    ${q.warning?'<p class="warning">'+esc(q.warning)+'</p>':''}</div>`;
 }
 function stages(estimate,names){
   if(!estimate?.rows[0].config.model)return '';
   const costs=new Map();
   for(const q of estimate.rows)costs.set(q.modelId,(costs.get(q.modelId)||0)+Number(q.amount));
   const over=estimate.rows.some(q=>q.remaining!==null&&costs.get(q.modelId)>Number(q.remaining));
   return `<section class="mr-quote"><div class="mr-bar"><b>各步模型与费用</b><strong>${estimate.total===null?'单价不全，合计未知':'全部执行约 '+esc(estimate.total)}</strong></div>
    ${estimate.rows.map((q,i)=>`<div class="mr-row"><div class="grow"><b>${esc(names[q.task])} · ${esc(q.config.model)}</b>
     <small>${modelTarget(q.config)} · ${esc(q.reason)}</small>
     <small>约 ${q.input.toLocaleString()} 输入 / ${q.output.toLocaleString()} 输出 Token</small>
     ${q.warning?'<small class="warning">'+esc(q.warning)+'</small>':''}</div>
     <strong>${q.amount===null?'未估价':'约 '+esc(q.amount)}</strong></div>`).join('')}
    ${over?'<p class="warning">至少一个模型的预计用量超过其剩余费用预算。</p>':''}
    <small>按相同币种估算，含可能跳过的步骤。后续按首步输入加前序预估输出测算，实际可能更高。连续运行会把所需材料及前序结果交给上列服务。</small></section>`;
 }
 document.addEventListener('change',e=>{
    if(e.target.id==='mr-enabled')$('#mr-groups').hidden=!e.target.checked;
 });
 return {library,saved,suggest,rules,ratesFields,rates,priceDialog,removeDialog,chooser,quote,stages,current,writerGroup,
   stamp:()=>pool.stamp};
})();
