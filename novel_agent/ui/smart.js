'use strict';
const smartUI=(()=>{
 let view='people',profile={},range=null,plan=null,groups=[],aliases=[],topic='',lastReport='';
 const finals=()=>data.chapters.filter(c=>c.kind==='final'&&c.size);
 const aiNotes=()=>live().filter(n=>n.smart);
 const goBtn=(name,id,style='')=>btn('s-open',name,id,style);
 const countPeople=()=>new Set(values(idx.mentions).filter(m=>m.kind==='person'&&!m.entity).map(m=>m.name)).size;
 async function refresh(){const info=await api('write-info');profile=modelUI.current(info.pool,'archive')?.config||info.profile;plan=null}
 function home(){
   const total=finals().length,people=countPeople(),pending=aiNotes().filter(n=>n.state==='pending'&&!n.reasons.length).length;
   return `<section class="d-box s-home"><div class="s-flex"><span class="s-symbol">${icon('people',20)}</span>
    <div class="grow"><h3>${people?'先整理主要人物':'整理作品档案'}</h3><small>${total} 章已收录${people?' · 找到 '+people+' 个待核对的名字':''}。也可以跳过，直接写下一章。</small></div></div>
    <div class="s-buttons">${goBtn('按人物整理','people','primary')}${goBtn('AI 智能建档','model')}${pending?goBtn('审核 AI 候选 · '+pending,'review','plain'):''}</div>
    <small>按人物整理在本机完成。AI 建档会先预览，确认后才发送。</small></section>`;
 }
 function getGroups(){
   const byName=new Map();
   for(const [id,m] of entries(idx.mentions)){
     if(m.kind!=='person'||m.entity==='-')continue;
     if(!byName.has(m.name))byName.set(m.name,{name:m.name,all:[],pending:[],owners:new Set(),roles:new Set()});
     const g=byName.get(m.name);g.all.push(id);
     if(m.entity)g.owners.add(m.entity);else g.pending.push(id);
     if(m.role)g.roles.add(m.role);
   }
   const conflicts=new Set(idx.conflicts.filter(c=>c.kind==='person').map(c=>c.name));
   for(const g of byName.values()){
     const m=idx.mentions[g.pending[0]];
     g.blocked=g.owners.size>1||g.roles.size>1||g.pending.length>2000;
     g.caution=g.blocked||conflicts.has(g.name)||g.pending.some(id=>!idx.mentions[id].proposal||idx.mentions[id].why.includes('化名'));
     g.target=[...g.owners][0]||(!g.caution&&m?.proposal)||('p'+g.all[0].slice(1));
     if(!g.owners.size&&Object.hasOwn(idx.cards,g.target)){g.caution=true;g.target='p'+g.all[0].slice(1)}
     if(!g.owners.size&&Object.hasOwn(idx.cards,g.target))g.blocked=true;
   }
   aliases=[];
   const seen=new Set();
   function pair(first,other,n){
     const a=byName.get(first),b=byName.get(other);
     if(!a||!b||a===b||a.blocked||b.blocked||!n||n.reasons.length||!['pending','ready'].includes(n.state))return;
     const key=JSON.stringify([first,other].sort());
     const owners=new Set([...a.owners,...b.owners]);
     if(seen.has(key)||owners.size>1||!(a.pending.length+b.pending.length))return;
     seen.add(key);
     a.caution=b.caution=true;
     if(a.pending.length+b.pending.length>2000)return;
     aliases.push({a,b,n,to:[...owners][0]||a.target});
   }
   for(const n of aiNotes())if(n.smart==='别名')pair(n.people[0],n.people[1],n);
   for(const e of values(idx.events))if(e.verb==='alias'&&e.state!=='ignored'){
     pair(idx.mentions[e.refs.actor]?.name,idx.mentions[e.refs.alias||e.refs.other]?.name,note(e.note));
   }
   groups=[...byName.values()].filter(g=>g.pending.length).sort((a,b)=>b.pending.length-a.pending.length);
 }
 function proof(mid){
   const m=idx.mentions[mid];
   return `<div class="s-proof"><small>${esc(chap(m.doc))} · 第 ${m.line} 行</small><p>${highlight(m.quote,m.name,m.offset)}</p></div>`;
 }
 function people(){
   getGroups();
   const sum=groups.reduce((a,g)=>a+g.pending.length,0);
   return `<div class="s-pad"><h2>${sum?sum+' 处提及，按 '+groups.length+' 个名字整理':'暂时没有待整理的名字'}</h2>
    <p>${sum?'第一次用？先勾选主角的名字，点「预览人物归属」。多章出现也可以一次建卡。遇到同名不同人，请点「逐处核对」。':'已有的人物卡可以打开查看。离线提取可能漏掉特殊称呼。'}</p>
    ${sum?'<small>「选择无冲突组」会跳过检测到的歧义。仍请核对名字和原句，确认归属后才建卡，不会同时采纳剧情判断。</small>':''}
    <div class="s-buttons">${btn('nav','查看实体档案','cards')}${btn('nav','全部身份核对','bind','plain')}${btn('nav','候选审核','review','plain')}</div>
    ${aliases.length?'<h3>可能是同一人 · 请核对别名</h3>'+aliases.map(({a,b,n},i)=>`<div class="s-proof">
      <b>${esc(a.name)} / ${esc(b.name)}</b><small>　${esc(chap(n.doc))} · ${n.smart?'AI 建议':'原文线索'}</small><p>${esc(n.quote)}</p>
      ${btn('s-alias','查看合并预览',i,'plain','people')}</div>`).join(''):''}</div>
    ${groups.length?`<div class="s-bar">${groups.some(g=>!g.caution)?btn('s-pick','选择无冲突组'):''}${btn('s-clear','清空选择','','plain')}<span class="grow" id="s-count">未选择</span>${btn('s-bind','预览人物归属','','primary')}</div>
    <div class="s-pad">${groups.map((g,i)=>`<div class="s-group">
      <div class="s-flex"><label class="grow"><input type="checkbox" data-person="${i}" ${g.blocked?'disabled':''}>
      <b>${esc(g.name)}</b>　${g.pending.length} 处 · ${new Set(g.pending.map(k=>idx.mentions[k].doc)).size} 章</label>
      ${g.caution?label(g.pending.length>2000?'请分批处理':g.blocked?'存在不同身份':'核对是否同一人','check'):label(g.owners.size?'补充已有卡':'新人物','person')}
      ${btn('s-individual','逐处核对',i,'plain')}</div>
      <details data-proof="${i}"><summary>查看原句　${esc(idx.mentions[g.pending[0]].quote.slice(0,45))}</summary><div></div></details></div>`).join('')}</div>`:
    '<div class="s-pad">'+(data.queue.length?btn('archive','先运行离线建档','','primary'):goBtn('用 AI 补充人物与关系','model','primary'))+'</div>'}`;
 }
 function updateCount(){
   const checked=[...document.querySelectorAll('[data-person]:checked')];
   const num=checked.reduce((s,c)=>s+groups[+c.dataset.person].pending.length,0);
   $('#s-count').textContent=checked.length?'已选 '+checked.length+' 组 · '+num+' 处':'勾选要整理的名字';
   if(num>2000)$('#s-count').textContent='已选 '+num+' 处，请减少到 2000 处以内';
   $('[data-act=s-bind]').disabled=!num||num>2000;
 }
 function model(){
   const docs=finals();
   if(!range||range[1]>docs.length)range=[1,1];
   const options=v=>docs.map((d,i)=>opt(String(i+1),(i+1)+' · '+d.title,String(v))).join('');
   return `<div class="s-pad"><h2>先试读一章</h2><p>提取人物、别名、关系、性格、动机、知情范围和伏笔。优先选有关键人物互动的章节。结果会与离线候选并存，不会自动采纳或改写原稿。</p>
    <div class="s-step"><b>1　选择模型</b>
    <p class="raw">${profile.model?esc(profile.model)+' · '+esc(profile.endpoint||'本机端口 '+profile.port):'未设置模型。可以先预览，不会发出请求。'}</p>
    <div class="s-buttons">${btn('w-config','模型设置','','','gear')}${btn('w-library','模型库与分工')}${btn('w-budget','设置预算')}${btn('w-usage','用量与费用','','plain')}</div>
    <details><summary>只有 API 密钥，如何连接？</summary><p>回到保持开启的桌面启动器，点「连接外部 API（本次运行）」，按服务商提供的信息填基础地址和密钥。回到这里点「模型设置」，选「外部 API」，填写模型名称并保存。不要把密钥写进稿件。已有本地模型可直接设置端口。</p></details></div>
    <div class="s-step"><b>2　选择正式章节</b><div class="s-range">
     ${form('从',`<select id="s-first">${options(range[0])}</select>`)}${form('到',`<select id="s-last">${options(range[1])}</select>`)}</div>
     <p id="s-size"></p><small>每批最多 60 次请求。长章节自动分段，完成的分段会保留。同一范围、正文和模型下重试，会跳过完成的部分。</small></div>
    <div class="s-step"><b>3　核对发送内容</b><p>仅使用所选正文。为衔接剧情，每段可附带这批前两段各最多 480 字的末尾。不会发送草稿、聊天或整库档案。</p>
    <div class="s-buttons">${btn('s-preview','预览请求 · 不发送','','primary','arrow')}${goBtn('改用离线整理','people','plain')}</div></div></div>`;
 }
 function size(){
   range=[+$('#s-first').value,+$('#s-last').value];
   const chosen=finals().slice(range[0]-1,range[1]);
   $('#s-size').textContent=chosen.length?'已选 '+chosen.length+' 章 · '+chosen.reduce((a,c)=>a+c.size,0).toLocaleString()+' 字符':'结束章节应在开始章节之后或与其相同';
   $('[data-act=s-preview]').disabled=!chosen.length;
 }
 async function inspect(){
   const ids=finals().slice(range[0]-1,range[1]).map(c=>c.id);
   plan=await api('smart-preview',{ids});
   const {parts,skipped,config,blocked,ticket,chars}=plan;
   modal('确认发送范围',`<h3 class="raw">${esc(config.model||'尚未选择模型')} · ${esc(config.endpoint||'本机端口 '+config.port)}</h3>
    ${modelUI.quote(plan.quote)}
    <p>本次最多 ${parts.length} 次请求 · 含提示与前文共 ${chars.toLocaleString()} 字符 · 跳过已完成 ${skipped} 段。</p>
    ${parts.length?'<p class="warning">'+(config.endpoint?'确认后会把下列内容发送到外部服务，可能计费。':'确认后会交给所选本机模型服务。')+'模型输出只会保存为待审核候选。请保持工作台开启。</p>':'<p>已处理所选范围，没有新的请求。</p>'}
    ${blocked&&parts.length?'<p class="warning">'+esc(blocked)+'</p>':''}
    ${parts.map((p,i)=>`<details class="s-step"><summary>${i+1}　${esc(p.title)} · 从第 ${p.offset+1} 字符起</summary>
     ${p.messages.map(m=>'<p><b>'+esc(m.role)+'</b></p><pre class="raw">'+esc(m.content)+'</pre>').join('')}</details>`).join('')}`,
     btn('close','返回调整')+(ticket?btn('s-send','确认发送并建档','','primary'):!parts.length?goBtn('查看 AI 候选','review','primary'):btn('w-config','模型设置')),true);
 }
 async function send(){
   const batch=plan;plan=null;
   if(!batch?.ticket)throw Error('请重新预览');
   let done=0,added=0,duplicates=0,stopped=false,warning=[],failure='';
   modal('正在智能建档','<p id="s-progress" aria-live="polite"></p><progress id="s-meter"></progress><p>关闭此窗口或点停止，将在本次返回后暂停。已经发出的请求仍可能计费。</p>','<button id="s-stop" type="button">本段结束后停止</button>');
   const meter=$('#s-meter');meter.max=batch.parts.length;meter.value=0;
   const stop=()=>{stopped=true;$('#s-stop').disabled=true;$('#s-stop').textContent='将在本段结束后停止'};
   $('#s-stop').onclick=stop;
   panel.querySelector('[data-act=close]').onclick=stop;
   let ticket=batch.ticket;
   while(ticket&&!stopped&&panel.open&&done<batch.parts.length){
     const item=batch.parts[done];
     $('#s-progress').textContent='正在处理 '+(done+1)+' / '+batch.parts.length+' · '+item.title;
     try{
       const step=await api('smart-step',{ticket});
       data.version=step.version;ticket=step.ticket;meter.value=++done;added+=step.added;duplicates+=step.duplicates;
       warning.push(...step.warnings.map(w=>item.title+' · '+w));
     }catch(e){failure=e.message;break}
   }
   lastReport='完成 '+done+' / '+batch.parts.length+' 段，新增 '+added+' 条候选，跳过重复或已有裁定 '+duplicates+' 条。';
   view=failure||ticket?'model':'review';closePanel();await load();
   modal(failure?'本次已暂停':ticket?'已停止后续请求':'智能建档完成',`<p>${esc(lastReport)}</p>
    ${failure?'<p class="warning">'+esc(failure)+'</p>':''}
    ${ticket?'<p>已完成的分段已保存。核对用量后可用同一范围重新预览，继续剩余分段。</p>':''}
    ${warning.length?'<details><summary>未通过校验 '+warning.length+' 条</summary>'+warning.map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>':''}`,
    btn('close','关闭')+goBtn('按人物整理','people')+goBtn('审核 AI 候选','review','primary'));
 }
 function review(){
   const rows=aiNotes().filter(n=>n.state==='pending'&&!n.reasons.length);
   const topics=[...new Set(rows.map(n=>n.smart))];
   if(!topics.includes(topic))topic='';
   const shown=rows.filter(n=>!topic||n.smart===topic);
   return `<div class="s-pad"><h2>按原句核对 AI 候选</h2><p>${esc(lastReport)} 这里只列出依据有效、尚未审核的 AI 候选。引文匹配不能保证推断正确，采纳前请核对原句。</p>
    <div class="s-buttons"><select aria-label="候选分类" id="s-topic">${opt('','全部分类',topic)}${topics.map(t=>opt(t,t,topic)).join('')}</select>
    ${goBtn('按人物整理','people')}${btn('nav','全部候选','review','plain')}</div></div>
    ${shown.length?`<div class="s-bar"><span id="s-picked" class="grow">共 ${shown.length} 条</span>${btn('s-vote','拒绝所选','reject')}${btn('s-vote','预览采纳','accept','primary')}</div>
     <div class="s-pad">${shown.map(n=>`<div class="s-group"><label><input type="checkbox" data-smart-note="${esc(n.id)}">${label(n.smart,'person')}<b>${esc(n.text)}</b></label>
     <blockquote>${esc(n.quote)}</blockquote><div class="s-flex"><small class="grow">${esc(chap(n.doc))} · 第 ${n.line} 行 · ${esc(n.people.join('、'))}</small>${btn('source','查看原文',n.id,'plain','open')}</div></div>`).join('')}</div>`:
     '<div class="s-pad"><p>暂时没有需要审核的 AI 候选。已采纳的内容可在「候选审核」和对应的人物卡中查看。</p>'+goBtn('选择章节','model','primary')+'</div>'}`;
 }
 function toggleReview(){
   const n=document.querySelectorAll('[data-smart-note]:checked').length;
   if(n)$('#s-picked').textContent='已选 '+n+' 条';
   else if($('#s-picked'))$('#s-picked').textContent='勾选后审核';
   for(const el of document.querySelectorAll('[data-act=s-vote]'))el.disabled=!n;
 }
 function show(){
   const el=$('#screen');el.className='workspace s-page';
   if(!finals().length){
     el.innerHTML='<div class="s-pad"><h2>先准备一章正文</h2><p>导入正式章节或写完第一章后，就能在这里整理人物和线索。</p>'+btn('nav','回到创作首页','desk','primary')+'</div>';return;
   }
   el.innerHTML=`<div class="s-nav">${[['people','按人物整理'],['model','AI 智能建档'],['review','AI 候选']].map(([k,t])=>goBtn(t,k,k===view?'primary':'plain')).join('')}</div>
     <div class="s-panel">${view==='model'?model():view==='review'?review():people()}</div>`;
   if(view==='model')size();
   if(view==='people'){
     if($('#s-count'))updateCount();
     for(const d of el.querySelectorAll('[data-proof]'))d.ontoggle=()=>{if(d.open&&!d.lastElementChild.childElementCount)d.lastElementChild.innerHTML=groups[+d.dataset.proof].pending.map(proof).join('')};
   }
   if(view==='review')toggleReview();
 }
 async function act(action,id){
   if(action==='s-cards'){closePanel();selection=id;await go('cards');return}
   if(action==='s-open'){closePanel();view=id;await go('smart');return}
   if(action==='s-preview')return inspect();
   if(action==='s-send')return send();
   if(action==='s-clear'||action==='s-pick'){
     let remaining=2000;
     for(const box of document.querySelectorAll('[data-person]')){
       const g=groups[+box.dataset.person];
       box.checked=action==='s-pick'&&!g.caution&&g.pending.length<=remaining;
       if(box.checked)remaining-=g.pending.length;
     }
     updateCount();return
   }
   if(action==='s-individual'){const name=groups[+id].name;await go('bind');q=name;screen();return}
   if(action==='s-vote')return preview({op:id,ids:[...document.querySelectorAll('[data-smart-note]:checked')].map(el=>el.dataset.smartNote)});
   const changes={};
   if(action==='s-bind'){
     for(const c of document.querySelectorAll('[data-person]:checked')){
       const g=groups[+c.dataset.person];
       for(const mid of g.pending)changes[mid]=g.target;
     }
   }else if(action==='s-alias'){
     const {a,b,to}=aliases[+id];for(const mid of [...a.pending,...b.pending])changes[mid]=to;
   }else return;
   await preview({op:'bind',changes,reason:'建档助手 · 作者核对'});
 }
 document.addEventListener('change',e=>{
   const t=e.target;
   if(t.id==='s-first'||t.id==='s-last')size();
   if(t.id==='s-topic'){topic=t.value;show()}
   if(t.dataset.person!==undefined)updateCount();
   if(t.dataset.smartNote)toggleReview();
 });
 function previewPeople(changes){
   const targets=new Map();
   for(const r of changes){
     if(!targets.has(r.to))targets.set(r.to,{names:new Set(),docs:new Set(),count:0});
     const g=targets.get(r.to);g.names.add(r.name);g.docs.add(r.doc);g.count++;
   }
   return `<h3>将整理 ${targets.size} 张人物卡</h3><p>每行对应一张卡。同一行的名字会归到同一人名下。确认后可以在「身份核对」里单独调整。</p>`+
    [...targets].map(([id,g])=>`<p><b>${esc([...g.names].join(' / '))}</b>　${g.docs.size} 章 · ${g.count} 处　${Object.hasOwn(idx.cards,id)?'补充到「'+esc(titleOf(id))+'」':'新建人物卡'}</p>`).join('');
 }
 function summary(rows){
   return '<p class="tip">按类别汇总原句。标有待审核或待核的内容不能作为已确认的依据。</p>'+
    [...new Set(rows.map(r=>r.n.smart))].map(t=>'<h3>'+esc(t)+'</h3>'+timeline(rows.filter(r=>r.n.smart===t))).join('');
 }
 function selectRange(first,last){
   view='model';range=[first,last-first>=60?first:last];return go('smart');
 }
 return {refresh,show,act,home,countPeople,summary,previewPeople,selectRange,profile:()=>profile};
})();
