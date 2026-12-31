'use strict';
const taskUI=(()=>{
 const examples=[
   ['关系与伏笔','帮我整理人物关系，找出还没回收的伏笔。'],
   ['构思下一章','整理人物关系和未回收伏笔，再根据最近三章构思下一章。'],
   ['检查剧情漏洞','只在本机检查全书跨章连续性、剧情漏洞，审读章末衔接和行文。'],
   ['整理全书','只在本机建档，整理全书人物关系和未回收伏笔。']
 ];
 let input='',result=null,stamp='',history=[];
 function composer(number){
   const hasText=number>1;
   const shortcuts=[[3,'layers'],[0,'people'],[2,'proof'],[1,'spark']].map(([i,ic])=>
      btn('t-example',!hasText&&i===1?'构思第一章':examples[i][0],i,'t-quick',ic)).join('');
   return `<section class="d-box t-assistant">
    <div class="t-line"><h3>${icon('spark',18)} 创作任务助手</h3>
    <div>${history.length?btn('t-history','本次记录','','plain','clock'):''}${btn('d-own-api','接入自己的 API','','plain','gear')}</div></div>
    <div class="t-shortcuts">${shortcuts}${btn('d-continue-review',hasText?'续写并审稿':'试写并审稿','','t-quick','quill')}</div>
    <textarea id="t-query" aria-label="描述创作任务" rows="2" maxlength="1200" placeholder="例如，整理人物关系，找出未回收的伏笔，再根据最近三章构思下一章。">${esc(input)}</textarea>
    <div class="t-line t-choices"><small>查档和预览在本机完成，确认后才发送。</small>
    ${btn('t-run','开始整理','','primary','arrow')}</div>
    <div id="t-results" aria-live="polite">${result?report():''}</div></section>`;
 }
 function evidence(r){
   const ref=r.doc?'第 '+chapters.get(r.doc)?.num+' 章 · '+chap(r.doc)+(r.line?' · 第 '+r.line+' 行':''):'';
   return `<div class="t-proof">${label(r.tag,/待|计划|提示/.test(r.tag)?'check':'person')}<b>${esc(r.text)}</b>
     ${r.quote&&r.quote!==r.text?'<blockquote>'+esc(r.quote)+'</blockquote>':''}
     ${ref?`<div class="t-line"><small>${esc(ref)}</small>${r.note?btn('source','原文',r.note,'plain','open'):''}</div>`:''}</div>`;
 }
 function section(s,i){
   const links={consistency:btn('nav','核对改稿影响','impact','plain'),people:btn('s-open','按人物核对','people','plain'),threads:btn('nav','查看剧情规划','planning','plain'),
     review:btn('nav','打开自主审稿','editor','plain'),archive:btn('s-open','免费按人物整理','people')+
      (s.canBuild?btn('archive','预览离线建档'):'')+(result.spec.offline?'':btn('t-archive','选择建档章节'))};
   return `<details class="t-step" ${i===0||s.items.length<2?'open':''}>
    <summary>${i+1}　${esc(s.title)}　<small>${s.total?s.total+' 条'+(s.total>s.items.length?' · 展示前 '+s.items.length+' 条':''):'已检查'}</small></summary>
    ${s.hint?'<small>'+esc(s.hint)+'</small>':''}
    ${s.items.length?s.items.slice(0,4).map(evidence).join(''):'<p>'+esc(s.empty)+'</p>'}
    ${s.items.length>4?`<details><summary>再看 ${s.items.length-4} 条</summary>${s.items.slice(4).map(evidence).join('')}</details>`:''}
    ${links[s.key]||''}</details>`;
 }
 function report(){
   if(stamp!==data.version)return '<p class="warning">书稿或档案已变动。请重新整理后再使用。</p>';
   const {spec,at,sections,goal,action,recent,count}=result;
   if(!sections.length&&!action)return `<p class="t-empty">还没识别出要做的事。可以点上方示例，或试试「查找‘旧信’」「截至第 3 章核对人物关系」「帮我建档」。</p>`;
   const span=count?'第 '+spec.first+(spec.first!==spec.last?' 至 '+spec.last:'')+' 章':'暂无正式章节';
   return `<div class="t-head t-line"><b>本机整理完成 · ${esc(span)}</b>${btn('t-clear','收起结果','','plain')}</div>
    ${sections.some(s=>s.key==='consistency')&&data.queue.length?'<p class="warning">全书还有 '+data.queue.length+' 章待建档，跨章检查可能遗漏情节。</p>':''}
    ${sections.map(section).join('')}
    ${action?`<div class="t-next"><h3>${sections.length+1}　${esc(action)} · ${spec.offline?'仅离线':'等待确认'}</h3>
     <p>${at?'衔接《'+esc(chap(at))+'》。':'从你的要求开始自由构思。'}${at&&!spec.omitText?'可引用最后 '+recent.length+' 章的章末，每章至多 600 字符。':''}不把待审核信息当成事实。</p>
     <details><summary>查看创作要求</summary><p class="raw">${esc(goal)}</p></details>
     ${spec.offline?'<small>已按要求停在本机，未准备模型发送。</small>':btn('t-write','预览创作请求','','primary','spark')}</div>`:''}
    ${!count?btn('import','导入章节','','plain','up'):''}`;
 }
 async function execute(){
   const query=$('#t-query').value.trim();
   if(!query){$('#t-query').focus();notify('输入任务，或点一个示例直接开始');return}
   input=query;result=null;
   const el=$('#t-results');
   el.innerHTML='<p>正在本机检查正文与档案…</p>';
   try{
     const out=await api('task-run',{query});
     if(!el.isConnected||input!==query)return;
     stamp=data.version;result=out;
     history=[query,...history.filter(q=>q!==query)].slice(0,5);
     el.innerHTML=report();
     if(!$('[data-act=t-history]'))$('.t-assistant .t-line>div').insertAdjacentHTML('afterbegin',btn('t-history','本次记录','','plain','clock'));
    el.scrollIntoView({block:'start'});
   }catch(e){el.innerHTML='<p class="warning">'+esc(e.message)+'</p>'}
 }
 async function act(action,key){
   if(action==='t-example'||action==='t-again'){
     const empty=!data.chapters.some(c=>c.kind==='final');
     if(action==='t-example'&&empty&&key!=='1')return click('import','');
     const ask=action==='t-example'?(empty?'构思第一章，给出两个开场和主角的目标。':examples[+key][1]):history[+key];
     closePanel();$('#t-query').value=ask;return execute();
   }
   if(action==='t-history'){
     modal('本次任务记录','<p>只保留本窗口最近五个问题，点击后用当前档案重新整理。</p>'+
       history.map((q,i)=>btn('t-again',q,i,'t-old')).join(''),btn('close','返回'));return;
   }
   if(action==='t-run')return execute();
   if(action==='t-clear'){result=null;$('#t-results').innerHTML='';return}
   if(!result||stamp!==data.version)throw Error('请重新整理任务。');
   if(action==='t-archive')return smartUI.selectRange(result.spec.first,result.spec.last);
   if(action==='t-write'){
     writingUI.fromTask(result);
     await go('writer');
     await writingUI.act('w-preview');
   }
 }
 document.addEventListener('input',e=>{
   if(e.target.id==='t-query'){input=e.target.value;result=null;$('#t-results').innerHTML=''}
 });
 document.addEventListener('keydown',e=>{
   if(e.target.id==='t-query'&&e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){
     e.preventDefault();run(execute);
   }
 });
 return {composer,act};
})();
