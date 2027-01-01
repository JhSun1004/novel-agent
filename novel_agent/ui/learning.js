// The form never writes to browser storage. Only an explicit confirmation adds a book-local sample.
const studyUI=(()=>{
 let lastScene='通用',known=[];
 const unique=values=>[...new Set(values)];
 const sceneOptions=()=>unique([lastScene,...known,'通用','动作','对话','心理','环境','推理']).map(s=>opt(s,s,null)).join('');
 function form(){
   return `<section id="st-input">
     <h3>用这次改稿积累风格样本</h3>
     <p class="tip">适合比较同一段的两种写法。只保存统计、场景和来源校验信息，不保存粘贴的原文。${data.demo?'示例退出后清空。':''}</p>
     <div class="st-controls"><label>场景 <input id="st-scene" list="st-types" maxlength="24" value="${esc(lastScene)}" autocomplete="off"></label>
     <datalist id="st-types">${sceneOptions()}</datalist>${btn('v-study-preview','预览学习样本','','','layers')}</div>
     <div id="st-preview" aria-live="polite"></div></section>`;
 }
 function action(){
   return {op:'study-add',scene:$('#st-scene').value.trim(),draft:editionUI.read('draft'),final:editionUI.read('final')};
 }
 const pair=m=>esc(m.old)+m.unit+' → '+esc(m.new)+m.unit;
 function sample(r,remove=true){
   return `<article class="st-row">
     <div class="st-head"><b>样本 ${r.seq}　${esc(r.scene)}</b>
       ${remove?btn('v-study-remove','移除',r.id,'plain'):''}</div>
     <p>${esc(r.draft)} → ${esc(r.final)}${r.through?'　·　第 '+r.through+' 章后可用':''}</p>
     <small>采用 ${r.included} 处改写　跳过 ${r.skipped} 处</small>
     <div class="st-metrics">${r.metrics.map(m=>'<span>'+esc(m.name)+'　'+pair(m)+'</span>').join('')}</div>
     ${r.reasons.length?'<p class="warning">已停用 · '+esc(r.reasons.join('、'))+'。请用当前版本重新对照。</p>':''}</article>`;
 }
 function effect(out){
   return out.paused.length?'<div class="warning">操作后以下偏好会暂停引用，请到「剧情规划」核对。<br>'+out.paused.map(esc).join('、')+'</div>':'';
 }
 function trend(t){
   const ready=t.status==='ready',mixed=t.status==='mixed';
   const status=ready?(t.card?'已关联':'可采纳'):mixed?'有分歧':'待积累';
   const hints=ready?esc(t.body):mixed?'两种改法都出现过，先检查这些场景是否需要分开。':'同一方向还差 '+(3-t.support)+' 份不同的稿件。';
   const count=t.support+t.opposed;
   const directions=t.support===t.opposed?'两个方向各 '+t.support+' 份':t.support+' 份支持 · '+t.opposed+' 份相反';
   const details=t.evidence.map(v=>`<li><span>样本 ${v.seq}</span><span>${pair({...v,unit:t.unit})}</span><small>${v.new>v.old?'增加':'减少'}</small></li>`).join('');
   return `<article class="st-trend ${t.status}">
     <div class="st-head"><b>${esc(t.scene)} · ${esc(t.title)}</b><small>${status}</small></div>
     <p>${hints}</p>
     ${t.note&&!t.body.includes(t.note)?'<small>'+esc(t.note)+'</small>':''}
     <progress class="st-meter" aria-hidden="true" value="${t.support}" max="${count}"></progress>
     <div class="st-head"><span>${directions}</span>${ready?btn('v-study-use',t.card?'编辑已有偏好':'编辑为写作偏好',t.id,t.card?'':'primary'):''}</div>
     <details><summary>查看 ${count} 份依据 · ${esc(t.name)}</summary><ul>${details}</ul></details></article>`;
 }
 function render(out,scene=''){
   const all=out.samples,valid=all.filter(s=>!s.reasons.length);
   const samples=all.filter(s=>!scene||scene===s.scene);
   known=unique(all.map(s=>s.scene));
   const rank={ready:0,mixed:1,collect:2};
   const trends=out.trends.filter(t=>!scene||t.scene===scene).sort((a,b)=>rank[a.status]-rank[b.status]||b.support-a.support);
   modal('风格学习',`<section id="st-board">
     <div class="st-lead"><strong>${valid.length} 份有效样本　·　${out.trends.filter(t=>t.status==='ready'&&!t.card).length} 条可采纳建议</strong>
       <p>每组试稿与定稿只投一票。同一场景中，至少 3 份支持，且占有明显变化样本的 75% 以上，才会建议采用。</p>
       <small>本机统计 · 只在本书内使用 · 确认偏好前不进入长期记忆${data.demo?' · 示例退出后清空':''}</small></div>
     ${all.length?`<div class="st-controls"><label>查看场景 <select id="st-filter">${opt('','全部',scene)}${known.map(s=>opt(s,s,scene)).join('')}</select></label>
       <span>${samples.length} 份样本</span></div>`:''}
     ${trends.length?'<div class="st-grid">'+trends.map(trend).join('')+'</div>':
       `<div class="st-start"><h3>${all.length?'还没有可用的趋势':'从一处有意的改写开始'}</h3>
        <p>在「定稿对照」中选取或粘贴两份稿件，点「对照两稿」，再为这次改动选择场景，预览并确认加入。下次用相同的场景名即可一起分析。</p></div>`}
     <details class="st-help"><summary>哪些改动会被计入？</summary>
       <p>只看改写，跳过纯增删、数字和否定用词变化。观察解释用语、对白占比、段落数量、句长和篇幅。仅在有明显变化的指标上计票。系统无法判断一次改稿的真实用意。</p>
       <p>同一稿件不重复计票。已关联的稿件改动后，样本会停用。粘贴的定稿按保存时的正式章数限制引用范围，无法追踪外部改稿。</p></details>
     ${samples.length?`<details class="st-samples" ${samples.some(r=>r.reasons.length)?'open':''}><summary>管理样本 · ${samples.filter(r=>r.reasons.length).length} 份停用</summary>${samples.map(r=>sample(r)).join('')}</details>`:''}
     </section>`,btn('close','关闭')+btn('v-editions','再对照一组','','primary','docs'),true);
   panel.classList.add('study');
   if($('#st-filter'))$('#st-filter').onchange=e=>render(out,e.target.value);
   const board=$('#st-board');
   board.trends=trends;
 }
 async function open(){
   const out=await api('study-board');
   render(out);
 }
 async function act(name,id){
   if(name==='v-study')return open();
   if(name==='v-study-use'){
     const board=$('#st-board');
     const item=board.trends.find(t=>t.id===id);
     if(item?.status==='ready')await planningUI.learned(item,board);
     return;
   }
   if(name==='v-study-preview'){
     const box=$('#st-preview'),token=document.createElement('span');
     box.replaceChildren(token);
     $('#st-scene').oninput=()=>box.replaceChildren();
     panel.querySelector('.err')?.remove();
     const out=await api('preview',{action:action()});
     if(!token.isConnected||!panel.open)return;
     box.innerHTML=sample(out.sample,false)+effect(out)+'<p class="tip">只加入风格样本。确认后清空本次对照输入，另有需要请先保留原稿。</p>'+
       btn('v-study-add','确认加入样本',out.ticket,'primary','tick');
     box.scrollIntoView({block:'center'});
     return;
   }
   if(name==='v-study-remove'){
     const out=await api('preview',{action:{op:'study-remove',id}});
     modal('移除风格样本',sample(out.sample,false)+effect(out)+'<p>移除后，这份样本将不再参与统计。保留原稿和已确认的偏好记录。</p>',
       btn('v-study','返回')+btn('v-study-drop','确认移除',id,'primary'));
     panel.querySelector('[data-act="v-study-drop"]').dataset.ticket=out.ticket;
     return;
   }
   if(name==='v-study-add'||name==='v-study-drop'){
     const adding=name==='v-study-add';
     const ticket=adding?id:panel.querySelector('[data-act="v-study-drop"]').dataset.ticket;
     const result=await api('apply',{ticket,action:adding?action():{op:'study-remove',id}});
     if(adding)lastScene=result.sample.scene;
     // Keep the modal open while refreshing. A queued close event must not clear the next draft.
     if(adding)$('#ed-work')?.replaceChildren();
     await load();
     await open();
     notify(adding?'本书已加入一份风格样本':'已移除样本，统计已更新');
   }
 }
 return {form,act};
})();
