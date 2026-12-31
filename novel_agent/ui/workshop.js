'use strict';
const workshopUI=(()=>{
 let view;
 const tasks={continue:'续写',polish:'润色',expand:'扩写',verify:'查证'};
 const countText=s=>Array.from(s).length;
 const panelBody=()=>$('#x-tools');
 const show=(body,focus=false)=>{
  const el=panelBody();el.innerHTML=body;el.scrollTop=0;
  if(focus&&innerWidth<800)el.scrollIntoView({block:'center'});
 };
 const back=()=>btn('x-back','回到正文','','plain','arrow');
 const row=body=>'<div class="x-row">'+body+'</div>';
 const clip=(s,n=76)=>s.length>n?s.slice(0,n)+'…':s;
 function markup(){
  return `<div class="x-bar">${entries(tasks).map(([k,t])=>btn('x-task',t,k)).join('')}
    ${btn('x-compare','对照改稿') }${btn('x-undo','撤销采纳')}
    <span id="d-length"></span></div>
   <div class="x-sheet">
    <textarea id="d-body" class="editor" aria-label="候选正文" placeholder="开始写作，或粘贴本章正文。选中一段文字后，可在上方继续写作或查证。"></textarea>
    <section id="x-tools" aria-label="写作助手"></section>
   </div>`;
 }
 function getRange(whole=false){
  const el=$('#d-body'),text=el.value;
  const start=whole?0:el.selectionStart,end=whole?text.length:el.selectionEnd;
  return {text,start,end,selected:text.slice(start,end),prefix:text.slice(0,start),suffix:text.slice(end),scroll:el.scrollTop};
 }
 function usable(n){return n.state==='ready'&&n.line&&n.layer!=='plan'&&chapters.get(n.doc)?.kind==='final'}
 function attach(plans){
  const el=$('#d-body');
  $('#panel').classList.add('x-modal');
  view={el,mode:'read',undo:null,plans,notes:values(data.notes).filter(usable).reverse(),
        cards:entries(idx.cards),refs:new Set()};
  for(const event of ['input','select','click','keyup'])el.addEventListener(event,()=>{
    if(el!==view?.el||view.mode!=='read')return;
    status();clearTimeout(view.delay);view.interacting=false;
    view.delay=setTimeout(()=>{if(view?.el===el&&el.isConnected&&view.mode==='read')renderIndex()},170);
  });
  read();
  api('story-board').then(result=>{
    if(view?.el!==el||!el.isConnected)return;
    view.plans=result.rows.filter(p=>!['archived','done'].includes(p.state)).map(p=>({
      title:p.title,kind:result.kinds[p.kind],due:p.due,state:p.state,
      text:[p.body,...p.beats.filter(t=>!t.proof).map(t=>'第 '+t.chapter+' 章 · '+t.text)].join('\n')
    }));
    if(view.mode==='read'&&!view.interacting)renderIndex();
  }).catch(()=>{if(view?.el===el&&el.isConnected){view.noPlans=true;if(view.mode==='read')renderIndex()}});
 }
 function status(){
  const el=view.el,size=countText(el.value.slice(el.selectionStart,el.selectionEnd));
  $('#d-length').textContent=countText(el.value)+' 字符'+(size?' · 选中 '+size:'');
  $('[data-act=x-undo]').disabled=!view.undo||el.value!==view.undo.after||view.mode!=='read';
 }
 function setMode(mode){
  view.mode=mode;view.el.readOnly=mode!=='read';
  $('[data-act=d-save]').disabled=mode!=='read';
  for(const el of document.querySelectorAll('.x-bar button'))el.disabled=mode!=='read';
  status();
 }
 function read(msg=''){
  setMode('read');
  $('#panel .err')?.remove();
  view.refs.clear();view.job=null;view.blocks=null;view.range=null;view.answer=null;
  show(`<div class="x-caption">${icon('library',17)} 随文档案</div>
   ${msg?'<p class="x-ok">'+esc(msg)+'</p>':''}
   <input id="x-find" aria-label="搜索人物、设定或伏笔" placeholder="搜索人名、设定或伏笔">
   <div id="x-index"></div>`);
  $('#x-find').addEventListener('input',renderIndex);
  renderIndex();
 }
 function related(range,query=''){
  const sample=query||range.selected.slice(0,1200)||range.prefix.slice(-240)+range.suffix.slice(0,160);
  const matches=s=>!!s&&(query?s.includes(query):sample.includes(s));
  const cards=view.cards.filter(([id,c])=>matches(id)||c.names.some(matches)||c.roles.some(matches));
  const refs=new Set(),names=new Set();
  for(const [,c] of cards){
   for(const key of c.mentions)for(const id of idx.mentions[key]?.notes||[])refs.add(id);
   for(const key of c.events)refs.add(idx.events[key]?.note);
   for(const name of c.names)names.add(name);
  }
  const terms=query?[query]:[...names,...(sample.match(/[\u3400-\u9fffA-Za-z0-9]{2,}/g)||[])
    .flatMap(s=>s.length<=3?[s]:Array.from({length:s.length-1},(_,i)=>s.slice(i,i+2))).slice(0,80)];
  const fit=text=>terms.some(s=>text.includes(s));
  const plans=view.plans.filter(p=>fit(p.title+p.text)||(!query&&['next','late','check'].includes(p.state)));
  const ranked=view.notes.filter(n=>refs.has(n.id)||fit(n.text+n.quote+n.who));
  return {cards,plans,notes:ranked,defaulted:!query&&!ranked.length};
 }
 function proof(n,allow=false){
  return `<article class="x-proof">
   <small>${esc(layers[n.layer])}${n.who?' · '+esc(n.who):''}　${esc(chap(n.doc))} · ${n.line} 行</small>
   <p>${esc(n.text)}</p>${allow?'<label><input type="checkbox" data-ref="'+esc(n.id)+'" '+(view.refs.has(n.id)?'checked':'')+'> 附入模型预览</label>':''}
   ${btn('x-proof','查看原句',n.id,'plain')}<div class="x-cite" hidden></div></article>`;
 }
 function renderIndex(){
  const q=$('#x-find').value.trim(),r=related(getRange(),q);
  $('#x-index').innerHTML=`<small>${q?'搜索当前作品':'随选区或光标更新'} · 仅在本机检索</small>
   ${r.cards.slice(0,8).map(([id,c])=>`<details class="x-card"><summary>${esc(kinds[c.kind])} · ${esc(c.names.join(' / '))} ${esc(c.roles.join('、'))}</summary>
   <small>${esc(id)} · ${c.mentions.length} 处提及${c.unverified_alias?' · 别名依据待核':''}</small>
   ${c.events.map(e=>idx.events[e]).filter(e=>e.state==='ready').slice(-4).map(e=>'<p>'+esc(data.notes[e.note]?.text)+'</p>').join('')}
   ${c.state.holder?'<p>最近接收　'+esc(idx.cards[c.state.holder]?.names.join(' / ')||c.state.holder)+'</p>':''}</details>`).join('')}
   ${view.noPlans?'<small>未能更新规划，显示本章缓存。</small>':''}
   ${r.plans.slice(0,5).map(p=>`<details class="x-plan"><summary>规划 · ${esc(p.kind)} · ${esc(p.title)}</summary><small>${p.state==='check'?'待核 · ':''}${p.due?'第 '+p.due+' 章 · ':''}不作正文事实</small><p class="raw">${esc(p.text)}</p></details>`).join('')}
   <h4>${r.defaulted?'近期已采纳记录':('相关依据 · '+r.notes.length)}</h4>
   ${(r.defaulted?view.notes:r.notes).slice(0,14).map(n=>proof(n)).join('')||'<small>暂无可用依据，试试搜索关键词。</small>'}`;
 }
 function prepare(task,range=getRange()){
  if(!range.selected.trim())throw Error('请先在正文中选中一段文字。');
  if(countText(range.selected)>12000)throw Error('请将选区缩短到 12000 字符以内。');
  view.range=range;view.task=task;view.job=null;
  setMode('prepare');
  const matches=related(range).notes.slice(0,14);
  show(back()+`<div class="x-caption">${tasks[task]} · ${countText(range.selected)} 字符</div>
   <div class="x-snippet">${esc(clip(range.selected,160))}</div>
   <p>${task==='verify'?'先在下方比对本机依据。AI 查证只返回意见。':task==='continue'?'候选放在选区之后，保留选区。':'仅替换选区，先逐段核对。'}</p>
   <textarea id="x-request" class="editor" maxlength="800" aria-label="补充要求" placeholder="可选，例如保留叙述视角，收紧对白"></textarea>
   <label><input id="x-near" type="checkbox"> 附带前后文各最多 400 字符</label>
   ${row(btn('x-preview','预览发送内容','','primary')+(task==='verify'?'':btn('x-paste','粘贴改稿')))}
   <h4>本机查证 · 相关依据</h4><small>默认不外发，最多勾选 8 条。仅按词语和实体检索，请核对同名人物。</small>
   ${matches.map(n=>proof(n,true)).join('')||'<p>没有匹配的已采纳记录，不能据此判定无冲突。</p>'}`,true);
  $('#x-request').value=view.request||'';
  $('#x-near').checked=!!view.near;
 }
 function paste(text=''){
  setMode('paste');
  show(back()+'<div class="x-caption">粘贴候选 · '+(view.task==='continue'?'新增段落':view.range.selected===view.range.text?'整章':'选区')+
   '</div><p>只在本机对比。留空表示建议删除这段文字。</p><textarea aria-label="候选改稿" class="editor" id="x-pasted"></textarea>'+
   row(btn('x-diff','逐段对比','','primary')),true);
  $('#x-pasted').value=text;$('#x-pasted').focus();
 }
 async function prompt(){
  const r=view.range;
  view.near=$('#x-near').checked;view.request=$('#x-request').value;
  view.refs=new Set([...panelBody().querySelectorAll('[data-ref]:checked')].map(c=>c.dataset.ref));
  const job=await api('write-selection',{task:view.task,selection:r.selected,instruction:view.request,refs:[...view.refs],
    before:view.near?Array.from(r.prefix).slice(-400).join(''):'',after:view.near?Array.from(r.suffix).slice(0,400).join(''):''});
  view.job=job;setMode('preview');
  show(back()+`<div class="x-caption">${tasks[view.task]} · 发送预览</div>
   <p>${job.ticket?modelTarget(job.model)+' · '+esc(job.model.model):'未设置模型。可复制材料，或保存工作稿后到「AI 创作 → 设置」配置。'}</p>
   ${modelUI.quote(job.quote)}
   <small>${job.stats.chars} 字符 · 已选 ${view.refs.size} 条依据。仅确认后发送一次，外部 API 可能收费。回复不写入对话。</small>
   <div class="x-snippet">${esc(job.messages.map(m=>m.role+'\n'+m.content).join('\n\n'))}</div>
   ${row(btn('x-adjust','调整范围')+btn('x-copy','复制材料')+(job.ticket?btn('x-send','确认发送一次','','primary'):''))}
   ${view.task!=='verify'?btn('x-paste','粘贴候选','','plain'):''}`);
 }
 async function send(){
  const job=view.job;
  if(!job?.ticket)throw Error('需要重新预览。');
  const b=$('[data-act=x-send]');b.disabled=true;b.textContent='等待回复…';
  let result;
  try{result=await api('write-send',{ticket:job.ticket})}
  catch(e){b.textContent='请调整范围后重新预览';throw e}
  if(result.task!==view.task||view.range.text!==view.el.value)throw Error('选区或任务已变化，请重新选择。');
  if(result.task==='verify'){
   setMode('verify');
   show(back()+'<div class="x-caption">AI 查证意见 · 待作者核实</div><div class="raw">'+esc(result.answer)+'</div>'+
    '<h4>本次附带的依据</h4>'+([...view.refs].map((id,i)=>'<b>依据 '+(i+1)+'</b>'+proof(data.notes[id])).join('')||'未附带档案，无法核实书中事实。'));
  }else compare(result.answer);
 }
 function compare(text){
  view.answer=text.replace(/\r\n?/g,'\n');
  const old=view.task==='continue'?'':view.range.selected;
  view.blocks=paragraphs.align(old,view.answer);
  view.edits=view.blocks.filter(b=>!b.keep);
  view.page=0;setMode('compare');
  draw();
 }
 function draw(){
  const edits=view.edits,offset=view.page*12,total=edits.length;
  const line=t=>esc(t[0]||'（空行）');
  show(back()+'<div class="x-caption">逐段对照 · '+total+' 处</div>'+
   (total?'<p>未选的段落保留原稿。仅改动工作稿编辑框。</p>'+row(btn('x-all','全部接受','yes')+btn('x-all','全部保留','no')):'<p>没有需要采纳的差异。</p>')+
   edits.slice(offset,offset+12).map((b,i)=>`<article class="x-change" data-number="${offset+i}">
    <small>${offset+i+1} · ${!b.left.length?'新增':!b.right.length?'删除':'替换'}</small>
    ${b.left.length?'<div class="x-old">原　'+line(b.left)+'</div>':''}
    ${b.right.length?'<div class="x-new">改　'+line(b.right)+'</div>':''}
    ${row(btn('x-yes','接受',offset+i)+btn('x-no','拒绝',offset+i))}
   </article>`).join('')+
   row((offset?btn('x-page','上一组',view.page-1):'')+(offset+12<total?btn('x-page','下一组',view.page+1):''))+
   (view.task==='continue'?'<label><input type="checkbox" id="x-break" checked> 另起一段</label>':'')+
   '<details><summary>合并后预览</summary><div class="x-snippet" id="x-merged"></div></details>'+
   row(btn('x-revise','手改候选')+btn('x-apply','应用到编辑器','','primary')),true);
  if($('#x-break')){
   $('#x-break').checked=view.newline!==false;
   $('#x-break').onchange=()=>{view.newline=$('#x-break').checked;summary()};
  }
  summary();
 }
 function combined(){
  const r=view.range,append=view.task==='continue';
  let text=paragraphs.merge(view.blocks);
  if(append&&view.newline!==false&&text&&!r.selected.endsWith('\n')&&!text.startsWith('\n'))text='\n'+text;
  return {before:r.prefix+(append?r.selected:''),text,after:r.suffix};
 }
 function summary(){
  for(const item of panelBody().querySelectorAll('.x-change')){
   const c=view.edits[item.dataset.number].choice;
   for(const b of item.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.act==='x-'+c));
  }
  const c=combined(),num=view.edits.filter(b=>b.choice==='yes').length;
  $('#x-merged').textContent=c.before+c.text+c.after;
  $('[data-act=x-apply]').textContent='应用 '+num+' 处';
  $('[data-act=x-apply]').disabled=!num||$('#x-merged').textContent===view.range.text;
 }
 function apply(){
  const r=view.range,c=combined(),out=c.before+c.text+c.after,el=view.el;
  if(el.value!==r.text)throw Error('正文已变化，请重新对照。');
  if(countText(out)>160000)throw Error('合并后将超过工作稿 16 万字符上限。');
  view.undo={...r,after:out};el.value=out;
  read('已应用到编辑器，尚未保存。');
  el.focus();el.setSelectionRange(c.before.length,c.before.length+c.text.length);el.scrollTop=r.scroll;
 }
 function candidate(text){
  view.range=getRange(true);view.task='polish';compare(text);
 }
 function undo(){
  const r=view.undo,el=view.el;
  if(!r||el.value!==r.after)throw Error('正文已再次编辑，不能覆盖后续改动。');
  el.value=r.text;view.undo=null;read('已撤销上一次采纳。');
  el.focus();el.setSelectionRange(r.start,r.end);el.scrollTop=r.scroll;
 }
 async function inspect(id){
  clearTimeout(view.delay);view.interacting=true;
  const b=[...panelBody().querySelectorAll('[data-act=x-proof]')].find(v=>v.dataset.id===id),box=b.nextElementSibling;
  if(!box.hidden){box.hidden=true;b.textContent='查看原句';return}
  const out=await api('source',{id});
  if(!out.current)throw Error('原文定位已失效，请核对档案。');
  box.innerHTML=out.lines.map((t,i)=>'<p'+(i+out.start===data.notes[id].line?' class="x-match"':'')+'>'+esc(t)+'</p>').join('');
  box.hidden=false;b.textContent='收起原句';
 }
 async function act(action,key){
  if(view)clearTimeout(view.delay);
  switch(action){
   case 'x-proof':return inspect(key);
   case 'x-task':view.request='';view.near=false;view.newline=true;prepare(key);break;
   case 'x-back':{
    const r=view.range,job=view.job;read();view.el.focus();
    if(r)view.el.setSelectionRange(r.start,r.end);
    if(job?.ticket)await api('write-cancel',{ticket:job.ticket});break;
   }
   case 'x-adjust':{
    const job=view.job;
    $('#panel .err')?.remove();prepare(view.task,view.range);
    if(job?.ticket)await api('write-cancel',{ticket:job.ticket});break;
   }
   case 'x-preview':return prompt();
   case 'x-copy':await navigator.clipboard.writeText(view.job.messages.map(m=>m.content).join('\n\n'));$('[data-act=x-copy]').textContent='已复制';break;
   case 'x-send':return send();
   case 'x-compare':view.task='polish';view.range=getRange(true);paste();break;
   case 'x-paste':paste();break;
   case 'x-diff':compare($('#x-pasted').value);break;
   case 'x-revise':paste(view.answer);break;
   case 'x-all':for(const b of view.edits)b.choice=key;summary();break;
   case 'x-yes':case 'x-no':view.edits[Number(key)].choice=action.slice(2);summary();break;
   case 'x-page':view.page=Number(key);draw();break;
   case 'x-apply':apply();break;
   case 'x-undo':undo();break;
  }
 }
 return {markup,attach,act,candidate};
})();
