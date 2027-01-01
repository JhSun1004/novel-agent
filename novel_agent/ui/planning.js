'use strict';
const planningUI=(()=>{
 const arcs=['thread','growth','rhythm'];
 const status={next:'下章推进',live:'进行中',late:'已到期',done:'已兑现',check:'待核',archived:'已归档'};
 const icons={thread:'flag',growth:'person',rhythm:'layers',style:'edit',promise:'lock'};
 let board,category='',chapter=0,editing,versions,rawAnchor=null,query='';
 const latest=()=>data.chapters.filter(c=>c.kind==='final').at(-1)?.id||null;
 const current=()=>board.chapters+1;
 const row=k=>board.rows.find(r=>r.id===k);
 const upcoming=()=>board.rows.filter(r=>['next','live','late'].includes(r.state));
 const title=r=>!arcs.includes(r.kind)&&r.state==='live'?'使用中':status[r.state];
 const flag=r=>label(title(r),['check','late'].includes(r.state)?'check':['next','done'].includes(r.state)?'ready':'person');
 const symbol=kind=>'<span class="p-symbol p-'+kind+'">'+icon(icons[kind],18)+'</span>';
 const buttons=()=>btn('p-ai','AI 规划','','','spark')+btn('p-new','新增规划','','primary','add');
 const options=(s,prefix)=>{
   const start=(chapters.get(s.at)?.num||0)+1;
   return `<label class="w-toggle"><input type="checkbox" id="${prefix}-memory" ${s.memory?'checked':''}>引用长期记忆</label>
     ${s.memory?form(s.mode==='roadmap'?'规划至第几章':'拟写章号',`<input type="number" min="${start}" max="99999" value="${s.target??start}" id="${prefix}-target">`):''}`;
 };
 function memory(m){
   if(!m)return '';
   return `<div class="p-memory"><h3>长期记忆 · 第 ${m.target} 章</h3>
   <small>作者规划只约束创作，不代表正文事实或角色知情。</small>
   ${m.omitted?'<p class="warning">有 '+m.omitted+' 项超过材料上限，未附带。</p>':''}
   <div class="compact">${m.items.map(i=>`<p>${label(i.kind,'person')} <strong>${esc(i.title)}</strong>${i.name?' · '+esc(i.role+i.name):''}<br>${esc(i.intent)}
    ${i.last?'<br>上次依据 · 第 '+i.last.chapter+' 章　'+esc(i.last.text):''}
    ${(i.pending||[]).map(b=>'<br>计划 · 第 '+b.chapter+' 章　'+esc(b.move)+' · '+esc(b.text)).join('')}</p>`).join('')||'暂无匹配的长期记忆。'}</div></div>`;
 }
 async function refresh(){
   board=await api('story-board');
   if(!chapter)chapter=current();
 }
 function schedule(){
   const beats=upcoming().flatMap(r=>r.beats.slice(r.done).map(b=>({...b,row:r})));
   const slots=Array.from({length:6},(_,i)=>Math.max(1,chapter-1)+i);
   const chips=slots.map(num=>{
     const marks=beats.filter(b=>b.chapter===num);
     const dots=marks.slice(0,5).map(b=>'<i class="p-'+b.row.kind+'"></i>').join('');
     return `<button data-act="p-chapter" data-id="${num}" class="${num===chapter?'pick-day':''}" aria-label="第 ${num} 章，${marks.length} 个节点">
       <small>${num===current()?'下一章':'第 '+num+' 章'}</small>
       <strong>${marks.length||'·'}</strong><span>${dots}</span></button>`;
   }).join('');
   const selected=beats.filter(b=>b.chapter===chapter);
   const entries=selected.map(b=>`<button data-act="p-detail" data-id="${b.row.id}" class="p-due">
     ${symbol(b.row.kind)}<span class="grow"><small>${esc(b.row.title)} · ${board.moves[b.move]}</small>
     <strong>${esc(b.text)}</strong>${b.chapter!==b.row.due?'<small>前序节点尚未核实</small>':''}</span>${icon('arrow',16)}</button>`).join('');
   const late=upcoming().filter(r=>r.due&&r.due<=board.chapters);
   const valid=chapter>=current();
   return `<section class="write-options p-side">
    <div class="p-flex"><h2>章节安排</h2>${btn('p-today','回到下章','','plain','refresh')}</div>
    <div class="p-slots">${chips}</div>
    <div class="p-flex"><label>第 <input id="p-jump" type="number" aria-label="查看章号" min="1" max="99999" value="${chapter}"> 章</label>
      <span class="actions">${ico('p-prev','上一章','arrow')}${ico('p-next','下一章','arrow')}</span></div>
    <div class="p-scheduled">${entries||'<p class="tip">这里还没有安排。可以从这一章开始规划。</p>'}</div>
    <div class="p-actions">${btn('p-beat','安排节点','','','add')}${valid?btn('p-compose','交给 Agent','','primary','compass'):''}</div>
    <p class="tip">只统计正文章号。草稿和提纲不占序号。未兑现的节点会保留到作者核实。</p>
    <div class="materials"><h3>节奏与进度提醒</h3>
     ${late.map(r=>btn('p-detail','第 '+r.due+' 章 · '+r.title+' 尚未核实',r.id,'plain','clock')).join('')}
     ${board.warnings.map(t=>'<p>'+esc(t)+'</p>').join('')||(!late.length?'<p>当前没有到期或节奏密集提醒。</p>':'')}</div>
    ${btn('p-import','粘贴规划 JSON','','plain','docs')}
    </section>`;
 }
 function card(r){
   const pending=r.beats[r.done],note=pending?'第 '+pending.chapter+' 章 · '+board.moves[pending.move]+'　'+pending.text:r.body;
   const attached=r.entity?' · '+esc(titleOf(r.entity)):'';
   return `<button class="p-card" data-act="p-detail" data-id="${r.id}">
    ${symbol(r.kind)}<span class="grow"><small>${board.kinds[r.kind]}${attached}</small>
    <strong>${esc(r.title)}</strong><span class="p-desc">${esc(r.reasons[0]||note)}</span>
    ${r.beats.length?'<span class="p-progress">'+r.beats.map((b,i)=>'<i class="'+(b.proof?'past':i===r.done?'due':'')+'"></i>').join('')+'<small>'+r.done+' / '+r.beats.length+'</small></span>':''}</span>
    ${flag(r)}${icon('arrow',16)}</button>`;
 }
 function filtered(){
   const rows=board.rows.filter(r=>category==='archived'?r.archived:!r.archived&&(!category||r.kind===category||r.state===category));
   const order=['check','next','late','live','done','archived'];
   rows.sort((a,b)=>order.indexOf(a.state)-order.indexOf(b.state)||(a.due||1e6)-(b.due||1e6));
   const needle=query.trim().toLowerCase();
   return !needle?rows:rows.filter(r=>[r.title,r.body,titleOf(r.entity),board.kinds[r.kind],
     ...r.beats.map(b=>'第'+b.chapter+'章 '+board.moves[b.move]+' '+b.text),...values(r.pins.facts).map(n=>n.text)]
     .some(s=>s.toLowerCase().includes(needle)));
 }
 function list(){
   const rows=filtered();
   $('#p-count').textContent=rows.length+' 条';
   $('#p-listing').innerHTML=rows.map(card).join('')||empty('暂无匹配的记录','从一条伏笔、一次决定或写作偏好开始。',btn('p-new','新增一条','','primary','add'));
 }
 function download(){
   const rows=filtered();
   if(!rows.length)throw Error('当前筛选没有可导出的规划');
   const lines=[(data.book||'未命名作品')+' · 作者规划','本文件含创作意图和未公开情节，按私稿保管。'];
   for(const r of rows){
     lines.push('',board.kinds[r.kind]+' · '+r.title+'（'+title(r)+'）',r.body,...r.reasons);
     if(r.entity)lines.push('实体　'+titleOf(r.entity)+' · '+r.entity);
     if(r.anchor)lines.push('起用章　'+chap(r.anchor));
     if(r.source)lines.push('原依据　'+r.pins.facts[r.source].text);
     for(const b of r.beats){
       const fact=r.pins.facts[b.proof];
       lines.push('计划第 '+b.chapter+' 章　'+board.moves[b.move]+'　'+b.text);
       if(fact)lines.push('登记依据　第 '+fact.chapter+' 章　'+fact.text);
     }
   }
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}));
   a.download='剧情规划与长期记忆.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 }
 function show(){
   const area=$('#screen');area.className='workspace p-area';
   const visible=board.rows.filter(r=>r.state!=='archived'),checks=visible.filter(r=>r.state==='check').length;
   const tabs=[['','全部'],...entries(board.kinds),['check','待核'+(checks?' '+checks:'')],['archived','归档']];
   area.innerHTML=`<section class="chat-pane p-list">
     <div class="write-hero p-hero">${crane}<div class="write-book">${icon('book',16)}${esc(data.book||'未命名作品')}</div>
     <h2>长期创作记忆</h2><p>正文 ${board.chapters} 章　·　剧情线 ${visible.filter(r=>r.beats.length).length} 条　·　约定与偏好 ${visible.filter(r=>!r.beats.length).length} 条</p></div>
     <div class="tabs p-tabs">${tabs.map(([k,n])=>btn('p-filter',n,k,k===category?'chosen':'')).join('')}</div>
     <div class="p-search">${icon('search',16)}<input type="search" class="grow" id="p-search" value="${esc(query)}" placeholder="检索人物、节点或关键词" aria-label="检索规划"><small id="p-count"></small>${btn('p-export','导出筛选结果','','plain','export')}</div>
     <div class="conversation" id="p-listing"></div>
     </section>${schedule()}`;
   list();
 }
 function fact(k,r){
   const saved=r.pins?.facts[k];
   return saved?`<div class="p-fact">正文第 ${saved.chapter} 章 · ${esc(saved.text)} ${note(k)?btn('p-proof','查看原文',k,'plain'):''}</div>`:'';
 }
 function describe(r){
   return `<div class="meta">${symbol(r.kind)} ${board.kinds[r.kind]} ${r.state?flag(r):''}
   ${r.entity?esc(titleOf(r.entity)):''}</div>
   ${r.reasons?.map(t=>'<p class="warning">'+esc(t)+'</p>').join('')||''}
   <p class="raw p-text">${esc(r.body)}</p>
   <small>${r.anchor?'从《'+esc(chap(r.anchor))+'》起可引用':'全书可用'} · 有前提时以最晚依据为准</small>
   ${r.sample?'<p class="tip">参考定稿《'+esc(chap(r.sample))+'》 · 该章改写或移动后暂停引用，等待核对。</p>':''}
   ${r.pins?.study?'<div class="tip">风格学习 · '+esc(r.pins.study.scene)+' · '+esc(r.pins.study.title)+' · '+r.pins.study.refs.length+' 份依据'+(r.pins.study.through?' · 最早在第 '+r.pins.study.through+' 章之后引用':'')+'</div>':''}
   ${r.source?fact(r.source,r):''}
   ${r.beats.map(b=>`<div class="p-item"><div class="meta">${label('第 '+b.chapter+' 章',b.proof?'ready':'person')}
     <strong>${board.moves[b.move]}</strong>${b.proof?'已登记兑现':'计划'}</div>
     <p>${esc(b.text)}</p>${b.proof?fact(b.proof,r):''}</div>`).join('')}`;
 }
 function detail(r){
   const pending=r.beats[r.done];
   const controls=r.archived?btn('p-edit','编辑并恢复',r.id,'primary','refresh'):
     btn('p-archive','归档',r.id)+btn('p-edit',r.state==='check'?'重新核对':'编辑',r.id,'','edit')+
     (pending&&r.state!=='check'?btn('p-resolve','登记兑现',r.id,'primary','tick'):'');
   modal(r.title,describe(r),btn('p-history','历史版本',r.id,'plain','clock')+controls,true);
 }
 async function proof(k){
   const src=await api('source',{id:k}),n=note(k);
   const text=src.lines.map((s,i)=>'<div><small>'+(src.start+i)+'</small><span>'+(src.start+i===n.line?highlight(s,n.quote):esc(s))+'</span></div>').join('');
   const box=[...panel.querySelectorAll('[data-act=p-proof]')].find(b=>b.dataset.id===k)?.parentElement;
   if(box){box.querySelector('.excerpt')?.remove();box.insertAdjacentHTML('beforeend','<div class="excerpt">'+text+'</div>')}
 }
 function sample(){
   return {kind:'thread',title:'',body:'',beats:[{chapter:chapter||current(),move:'build',text:'',proof:null}],entity:null,source:null,anchor:latest()};
 }
 const fields=r=>({kind:r.kind,title:r.title,body:r.body,beats:r.beats.map(b=>({...b})),entity:r.entity,source:r.source,anchor:r.anchor,sample:r.sample||null,study:r.study||null});
 async function learned(trend,origin){
   await refresh();
   if(!origin.isConnected||!panel.open)return;
   const existing=trend.card&&row(trend.card);
   const scope=trend.scene==='通用'?'':trend.scene+'场景中，';
   start(existing||{...sample(),kind:'style',title:trend.scene+' · '+trend.title,
     body:scope+trend.body,beats:[],anchor:trend.anchor,study:trend.id},existing);
   $('#p-body').focus();
 }
 async function preference(title,body,docId,origin){
   await refresh();
   if(!origin.isConnected||!panel.open)return;
   start({...sample(),kind:'style',title,body,anchor:docId||latest(),sample:docId,beats:[]});
   $('#p-body').focus();
 }
 function start(r,existing){
   editing={id:existing?.id,rev:existing?.rev,fields:fields(r)};
   formDialog();
 }
 function picker(key,cls){
   const n=key&&note(key);
   const valid=n?.state==='ready'&&n?.layer==='fact'&&chapters.get(n.doc)?.kind==='final';
   return `<div class="p-picker"><input class="${cls}" list="p-facts" autocomplete="off" placeholder="输入关键字，选取正文事实" value="${esc(key)}">
    <small>${key?(valid?esc(chap(n.doc)+' · '+n.text):'依据已失效，请重选或清空'):''}</small></div>`;
 }
 function formDialog(){
   const r=editing.fields;
   const anchorOpts=data.chapters.filter(c=>c.kind==='final').map(c=>opt(c.id,chapters.get(c.id).num+' · '+c.title,r.anchor)).join('');
   const chosen=r.entity&&!Object.hasOwn(idx.cards,r.entity)?opt(r.entity,'已失效 · '+r.entity,r.entity):'';
   const cards=orderedCards().map(([k,c])=>opt(k,cardName(c)+' · '+k.slice(-4),r.entity)).join('');
   const beats=r.beats.map((b,i)=>`<div class="p-item p-step"><div class="p-stepheader">
     <label>第 <input type="number" min="1" max="99999" class="p-number" value="${b.chapter}"> 章</label>
     <select class="p-move" aria-label="节奏类型">${entries(board.moves).map(([k,v])=>opt(k,v,b.move)).join('')}</select>
     ${ico('p-remove','移除节点','close',i)}</div>
      <input class="p-event" maxlength="240" placeholder="具体行动与可观察的变化" value="${esc(b.text)}">
     <small>兑现依据 · 计划阶段留空</small>${picker(b.proof,'p-confirmed')}</div>`).join('');
   modal(editing.id?'编辑规划':'新增规划',`
     <div class="p-pair">${form('类别','<select id="p-kind">'+entries(board.kinds).map(([k,v])=>opt(k,v,r.kind)).join('')+'</select>')}
     ${form('标题','<input id="p-title" maxlength="60" value="'+esc(r.title)+'">')}</div>
     ${form('长期意图或偏好 · 最多 1200 字符','<textarea class="editor" id="p-body">'+esc(r.body)+'</textarea>')}
     <p class="tip">这段文字会用于匹配范围内的创作。后期揭晓的情节请单独写进对应节点。</p>
     ${r.sample?'<label class="tip"><input type="checkbox" id="p-sample" checked> 关联参考定稿《'+esc(chap(r.sample))+'》 · 改稿后暂停引用，取消勾选可解除关联</label>':''}
     ${r.study?'<label class="tip"><input type="checkbox" id="p-study" checked> 关联风格学习的当前依据。样本失效或分歧过大时暂停引用。取消勾选将转为手动偏好。</label>':''}
     <div class="p-pair">${form('起用章','<select id="p-anchor">'+opt('','全书',r.anchor||'')+(r.anchor&&!chapters.has(r.anchor)?opt(r.anchor,'已失效',r.anchor):'')+anchorOpts+'</select>')}
     ${form('关联实体','<select id="p-owner">'+opt('','不限定',r.entity||'')+chosen+cards+'</select>')}</div>
     <datalist id="p-facts"></datalist>
     <small>关联正文依据 · 可选</small>${picker(r.source,'p-source')}
     <div id="p-steps" ${arcs.includes(r.kind)?'':'hidden'}><h3>计划节点</h3>${beats}${btn('p-add','增加节点','','','add')}</div>
     <p class="tip">只有已采纳且仍有效的正文事实可用作兑现依据。更改不会写入章节或新增档案判断。</p>`,
     btn('close','取消')+btn('p-save','核对变更','','primary'),true);
   listFacts('');
 }
 function listFacts(query){
   $('#p-facts').innerHTML=values(data.notes).filter(n=>n.state==='ready'&&n.layer==='fact'&&chapters.get(n.doc)?.kind==='final'&&
     (!query||n.id.includes(query)||n.text.includes(query)||chap(n.doc).includes(query))).slice(0,100).map(n=>'<option value="'+esc(n.id)+'">'+esc(chap(n.doc)+' · '+n.text)+'</option>').join('');
 }
 function read(){
   const r=editing.fields;
   Object.assign(r,{title:$('#p-title').value,kind:$('#p-kind').value,body:$('#p-body').value,entity:$('#p-owner').value||null,
     anchor:$('#p-anchor').value||null,source:$('.p-source').value.trim()||null});
   r.beats=[...panel.querySelectorAll('.p-step')].map(el=>({chapter:Number(el.querySelector('.p-number').value),move:el.querySelector('.p-move').value,
     text:el.querySelector('.p-event').value,proof:el.querySelector('.p-confirmed').value.trim()||null}));
 }
 function confirm(out){
   const archive=out.row.archived;
   modal(archive?'确认归档':'确认保存规划',describe(out.row)+
     (out.previous?'<details><summary>对照上一版本</summary>'+describe(out.previous)+'</details>':'')+
     '<p class="tip">'+(archive?'归档后停止引用，可以从历史版本恢复。':'只更新本书的作者记忆。引用内容变化时，相关旧任务可能需要重新检索。')+'</p>',
     (archive?btn('close','取消'):btn('p-back','返回编辑'))+btn('apply',archive?'确认归档':'确认保存','','primary','tick'),true);
 }
 function saved(r){query='';category=r.archived?'archived':'';chapter=r.due||current()}
 async function history(k){
   versions=(await api('story-history',{id:k})).rows;
   modal('历史版本',versions.map((r,i)=>`<details><summary>版本 ${versions.length-i} · ${esc(r.title)} · ${esc(r.created)} UTC ${r.archived?'（归档）':''}</summary>
    ${describe(r)}${btn('p-restore','以此版本编辑',i,'','edit')}</details>`).join(''),btn('p-detail','返回',k),true);
 }
 async function pin(answer,anchor,owner){
   await refresh();
   start({...sample(),kind:'promise',body:answer,anchor,entity:owner||null,beats:[]});
 }
 async function candidate(text,anchor){
   await refresh();rawAnchor=anchor;
   try{
     const {fields}=await api('story-parse',{text});
     start({...fields,anchor});
   }catch(err){paste(text,err.message)}
 }
 function paste(text='',error=''){
   const example={kind:'thread',title:'信封的重量',body:'前期只展示秤上的数字。',beats:[
     {chapter:current(),move:'plant',text:'称量来信。'},{chapter:current()+4,move:'payoff',text:'取出夹层中的纸条。'}]};
   modal('导入候选规划',`<p>只接收一条剧情线，需逐项核对后保存。不能导入身份、兑现依据或完成状态。</p>
    <details><summary>示例格式</summary><pre class="request-body">${esc(JSON.stringify(example,null,2))}</pre></details>
    ${error?'<p class="warning">'+esc(error)+'</p>':''}<textarea id="p-json" class="editor" aria-label="候选规划">${esc(text)}</textarea>`,
    btn('close','取消')+btn('p-parse','转换为可编辑规划','','primary'),true);
 }
 async function act(action,id){
   switch(action){
    case 'p-export':download();break;
    case 'p-fact':closePanel();await go('planning');start({...sample(),source:id});break;
    case 'p-filter':category=id;show();break;
    case 'p-prev':case 'p-next':case 'p-today':case 'p-chapter':
      chapter=Math.min(99994,Math.max(1,action==='p-today'?current():action==='p-chapter'?Number(id):chapter+(action==='p-next'?1:-1)));show();break;
    case 'p-ai':writingUI.roadmap();await go('writer');break;
    case 'p-compose':
      creatorUI.fromWriter({view:'author',at:latest(),focus:'',memory:true,target:chapter,plans:false,excerpt:false},
        '为第 '+chapter+' 章制定方案。结合本章节点推进剧情，先核对逾期事项，不提前揭晓后续安排。');
      await go('creator');break;
    case 'p-entity':{
      const kind=idx.cards[id].kind==='person'?'growth':'thread',anchor=at||latest();
      await go('planning');start({...sample(),kind,entity:id,anchor});break;
    }
    case 'p-import':rawAnchor=latest();paste();break;
    case 'p-parse':await candidate($('#p-json').value,rawAnchor);break;
    case 'p-detail':detail(row(id));break;
    case 'p-proof':await proof(id);break;
    case 'p-new':case 'p-beat':{
      const kind=action==='p-beat'?'rhythm':board.kinds[category]?category:'thread';
      start({...sample(),kind,anchor:['style','promise'].includes(kind)?null:latest()});break;
    }
    case 'p-edit':case 'p-resolve':{
      const r=row(id);start(r,r);
      if(action==='p-resolve')panel.querySelectorAll('.p-confirmed')[r.done]?.focus();
      break;
    }
    case 'p-remove':case 'p-add':{
      read();const beats=editing.fields.beats;
      if(action==='p-remove')beats.splice(Number(id),1);
      else{
        if(beats.length>=24)throw Error('每条线最多 24 个节点');
        beats.push({chapter:beats.length?beats.at(-1).chapter+1:chapter,move:'build',text:'',proof:null});
      }
      formDialog();panel.querySelectorAll('.p-event')[Math.max(0,beats.length-1)]?.focus();break;
    }
    case 'p-save':{
      read();
      const action={op:'story-save',...editing,fields:{...editing.fields}};
      if(action.fields.kind!=='style'||!$('#p-sample')?.checked)delete action.fields.sample;
      if(action.fields.kind!=='style'||!$('#p-study')?.checked)delete action.fields.study;
      if(!arcs.includes(action.fields.kind))action.fields.beats=[];
      await preview(action);break;
    }
    case 'p-back':confirmJob=null;formDialog();break;
    case 'p-archive':await preview({op:'story-archive',id,rev:row(id).rev});break;
    case 'p-history':await history(id);break;
    case 'p-restore':start(versions[Number(id)],versions[0]);break;
   }
 }
 document.addEventListener('change',e=>{
   const el=e.target;
   if(el.id==='p-kind'){
     $('#p-steps').hidden=!arcs.includes(el.value);
     if(!$('#p-steps').hidden&&!$('.p-step')){read();editing.fields.beats=sample().beats;formDialog()}
   }
   if(el.id==='p-jump'&&el.value&&el.validity.valid){chapter=Math.min(Number(el.value),99994);show()}
 });
 document.addEventListener('input',e=>{
   const el=e.target;
   if(el.id==='p-search'){query=el.value;list();return}
   if(!el.closest('.p-picker'))return;
   const n=note(el.value);
   el.nextElementSibling.textContent=n?.state==='ready'?chap(n.doc)+' · '+n.text:'';
   listFacts(el.value);
 });
 return {toolbar:buttons,refresh,show,act,confirm,saved,options,memory,pin,candidate,preference,learned,select:n=>{chapter=n}};
})();
