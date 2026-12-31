'use strict';
const $ = s=>document.querySelector(s);
const esc = s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const entries = Object.entries, values = Object.values;
const kinds={person:'人物',ability:'能力',item:'物件',thread:'伏笔'};
const glyph={person:'person',ability:'spark',item:'box',thread:'flag'};
const names={pending:'待审核',ready:'已采纳',check:'待核',retired:'已归档',rejected:'已拒绝',corrected:'已纠正',superseded:'已换批',ignored:'已忽略'};
const layers={character:'人物认知',fact:'正文事实',reader:'读者信息',plan:'未定方案'};
const pages={desk:['创作首页','home'],smart:['建档助手','people'],cards:['实体档案','library'],writer:['AI 创作','spark'],creator:['自主创作','compass'],editor:['自主审稿','proof'],planning:['剧情规划','layers'],voice:['文风档案','quill'],bind:['身份核对','people'],review:['候选审核','check'],impact:['改稿影响','tree'],docs:['章节管理','docs']};
const label=(txt,style='')=>`<span class="tag ${style}">${esc(txt)}</span>`;
const opt=(v,t,selected)=>`<option value="${esc(v)}" ${v===selected?'selected':''}>${esc(t)}</option>`;
const modelTarget=cfg=>cfg.endpoint!=null?'外部 API · '+esc(cfg.endpoint):'127.0.0.1:'+cfg.port;
const btn=(action,text,key='',style='',ic='')=>`<button type="button" data-act="${action}" data-id="${esc(key)}" class="${style}">${ic?icon(ic,16):''}${esc(text)}</button>`;
const ico=(act,title,ic,key='')=>`<button class="square" title="${esc(title)}" aria-label="${esc(title)}" data-act="${act}" data-id="${esc(key)}">${icon(ic)}</button>`;
const count=n=>n?`<span class="count">${n}</span>`:'';
function repairPanel(r){
  if(!r)return '';
  const h=r.retryHint, available=r.reusableEdits||[];
  const info=(r.normalizedCuts||[]).map(x=>`<p class="tip">${esc(x.target)} · 第 ${esc(x.line)} 行 · 等价删除 ${esc(x.removed)} 个字符，已按实际删减计入预算。</p>`).join('')+
    (r.reusedEdits||[]).map(x=>`<p class="tip">复用 ${esc(x.key)} · ${esc(x.target)} 第 ${esc(x.line)} 行，已合并校验。</p>`).join('');
  const pending=h?`<p class="warning">${esc(h.target||'局部修订')}${h.attempted?' · 尝试第 '+esc(h.attempted)+' 行':''}${h.line&&h.line!==h.attempted?' · 目标第 '+esc(h.line)+' 行':''}<br>${esc(h.instruction)}</p>`:'';
  const pick=available.length?`<details open><summary>可复用 ${available.length} 处 · 原稿尚未改动</summary>
    ${available.map(x=>`<p><b>${esc(x.key)}</b> · ${esc(x.id)} 第 ${esc(x.line)} 行<br>${esc(x.before)} → ${esc(x.after||'删除')}</p>`).join('')}
    <small>下次修订可选用这些候选。手动提交示例 <code>{"reuse":["P1"],"edits":[]}</code>。未选的候选会舍弃，合并后重新检查。</small></details>`:'';
  return info||pending||pick?`<section class="repair-info"><strong>修订校验</strong>${pending}${pick}${info}</section>`:'';
}
function protectionPanel(p){
  if(!p?.keep?.length&&!p?.findings?.length&&!p?.need)return '';
  const lines=rows=>rows.map(x=>`<p>第 ${esc(x.line)} 行 · ${esc(x.kind||x.reason)}<br>${esc(x.quote)}</p>`).join('');
  return `<details class="protection" ${p.findings.length?'open':''}><summary>文学质量保护 · 保留 ${p.keep.length} 处 · 对读 ${p.findings.length} 项</summary>
   ${p.findings.map(x=>`<p class="${x.level==='block'?'warning':'tip'}">${esc(x.origin)} · ${esc(x.message)}${x.quote?'<br>'+esc(x.quote):''}</p>`).join('')}
   ${p.need?`<p>原稿超出 ${esc(p.need)} 字符。优先核对解释与重复叙述，候选不会被自动删除。</p>${lines(p.candidates)}`:''}
   ${p.keep.length?`<details><summary>压缩时保留的原句</summary>${lines(p.keep)}</details>`:''}</details>`;
}
function rulingPanel(r,quality){
  if(!r)return '';
  const facts=r.objective, states={short:'低于下限',long:'超出上限',ok:'篇幅符合',unspecified:'未指定区间'};
  const sections=r.groups.filter(g=>g.count).map(g=>`<details><summary>${esc(g.title)} · ${g.count}</summary>
   ${r.items.filter(x=>x.group===g.key).map(x=>`<p>${x.line?'第 '+x.line+' 行 · ':''}${esc(x.text)}
   ${x.refs.length?'　'+esc(x.refs.join('、')):''}</p>`).join('')}</details>`).join('');
  return `<section class="ruling"><strong>审稿裁决</strong>
   <p>实测 ${facts.characters} 字符 · ${states[facts.lengthState]}${facts.bounds?'（'+facts.bounds.join(' 至 ')+'）':''}</p>
   ${sections}
   ${protectionPanel(quality?.protection)}
   ${r.readingDiagnostic?`<small>文学审读 · ${esc(({object:'按名称提交',array:'按列表提交',absent:'未提交',null:'整组为空',other:'类型异常'})[r.readingDiagnostic.shape]||'已核对')}${r.readingDiagnostic.recognized?' · 识别 '+r.readingDiagnostic.recognized.length+' / 5 项':''}${r.readingDiagnostic.ignored?' · 忽略 '+r.readingDiagnostic.ignored+' 项':''}${r.readingDiagnostic.duplicates?.length?' · 重复项已隔离':''}</small>`:''}
   ${r.insufficient.length?'<small>原文依据不足 · '+esc(r.insufficient.join('、'))+'</small>':''}
   ${quality?.total?`<p>${esc(quality.assessment)}<br>已核对 ${quality.resolved} / ${quality.total} 项 · 逐字保留 ${quality.unchanged} / ${quality.originalLines} 个非空行</p>
   ${[...quality.regressions,...quality.structural].map(x=>'<p class="warning">'+esc(x)+'</p>').join('')}
   ${quality.attribution?.length?`<details open><summary>复核问题来源</summary>${quality.attribution.map(x=>`<p><b>${esc(x.state)}</b> · ${x.previousLine&&x.previousLine!==x.line?'初审第 '+x.previousLine+' 行 → ':''}${x.line?'第 '+x.line+' 行 · ':''}${esc(x.text)}</p>
   ${x.location?`<small>候选行 ${esc(x.candidateLines.join('、'))} · ${esc(x.location)}</small><br>`:''}
   ${x.basis?`<small>${esc(x.basis)}${x.lines?.length?' · 关联行 '+esc(x.lines.join('、')):''}${x.impactLines?.length?' · 需对读 '+esc(x.impactLines.filter(n=>n>0).join('、'))+' 行':''}</small>`:''}${partEvidence(x.eventEvidence)}`).join('')}</details>`:''}
   ${!quality.formatValid?'<p>部分审稿意见未通过格式或引用校验，请回看对应审稿步骤。</p>':''}`:''}
   <small>实测结果由程序计算。档案引用通过校验后，仍需判断语境和因果。</small></section>`;
}
const empty=(title,tip='',extra='')=>`<div class="empty">${icon('book',34)}<h3>${esc(title)}</h3><p>${esc(tip)}</p>${extra}</div>`;
const state=n=>label(names[n]||n,n);
function proseLines(p,findings=true){
  if(!p)return [];
  const result=[];
  const d=p.dialogue;
  if(d?.parts)result.push('引语 '+d.parts+' 段 · '+(p.speakers.length?'明确归属 '+d.explicit+' 次发言，推测 '+d.possible+' 段，未归属 '+d.unknown+' 段。共用同一发言标记的引语合并计次。':'未指定人物称呼，未做口吻比较。'));
  for(const e of d?.examples||[])result.push('第 '+e.line+' 行 · '+(e.name?'可能是'+e.name:'归属不明')+'「'+e.quote+'」　未计入统计');
  for(const h of p.habits||[])result.push(h.name+' · 「'+h.action+'」明确称呼后命中 '+h.count+' 次，参考上限 '+h.limit+(h.lines.length?'　见第 '+h.lines.join('、')+' 行':''));
  for(const s of p.speakers){
    let line=s.name+' · '+s.count+(s.state?' 次明确发言 · '+s.state:' 段明确引语');
    if(s.length!=null)line+='　长度中位数 '+s.length+' 字'+(s.baseline==null?'':'（样本 '+s.baseline+' 字）');
    if(s.questions!=null)line+='　含问号 '+s.questions+'%'+(s.baselineQuestions==null?'':'（样本 '+s.baselineQuestions+'%）');
    result.push(line);
  }
  if(p.zones.length)result.push('按句数三等分 · 句长中位数　'+p.zones.map((v,i)=>['开头','中段','结尾'][i]+' '+v.length+' 字').join('　→　'));
  if(p.scene)result.push('现场细节 · 第 '+p.scene.line+' 行 · '+p.scene.type+'　'+p.scene.quote);
  if(p.cues.length)result.push('反应与情绪词 · '+p.cues.map(v=>'第 '+v.line+' 行「'+v.word+'」').join(' → ')+'　变化之前发生了什么？');
  if(p.closing)result.push('结尾 · 第 '+p.closing.line+' 行　'+p.closing.quote+'　读者此刻会关心什么？');
  for(const b of p.beats)result.push('计划待核 · 第 '+b.chapter+' 章 · '+b.kind+'「'+b.title+'」'+b.move);
  if(findings)for(const f of p.findings)result.push('第 '+f.line+' 行 · '+f.title+'　「'+f.quote+'」\n'+f.reason+f.fix);
  return result;
}
function prosePanel(p,findings=true){
  const lines=proseLines(p,false);
  if(!lines.length)return '';
  return '<details class="prose"><summary>文学审读 · '+(findings&&p.findings.length?p.findings.length+' 条可选建议':'回看场景与人物')+'</summary>'+
    lines.map(line=>'<p>'+esc(line)+'</p>').join('')+
    (findings?p.findings.map(f=>'<section><b>第 '+f.line+' 行 · '+esc(f.title)+'</b><p>「'+esc(f.quote)+'」</p>'+esc(f.reason+f.fix)+'</section>').join(''):'')+
    '<small>本机按字词和句式定位，可能漏判或误判。语气与节奏由作者决定。</small></details>';
}
function handoffLines(window,check){
  return [
    ...(window?.states||[]).map(e=>e.ref+' · '+e.kind+'　'+e.name+'　'+e.value+'（'+e.text+'）'),
    ...(window?.completed||[]).map(e=>e.ref+' · 已完成　'+e.text),
    ...(check?.changes||[]).map(e=>'本稿第 '+e.line+' 行 · 候选变化　'+e.name+'　'+e.value),
    ...(check?.omitted?['另有 '+check.omitted+' 处候选变化未列出。']:[])
  ];
}
function handoff(window,check){
  const lines=handoffLines(window,check);
  if(!lines.length)return '';
  return '<details class="handoff"><summary>断点交接 · '+(window?.states?.length||0)+' 条状态</summary>'+
    lines.map(s=>'<p>'+esc(s)+'</p>').join('')+'<small>据所选材料推断。候选变化不会写入档案。</small></details>';
}
function partEvidence(event){
  if(!event)return '';
  const list=(title,rows)=>'<p><b>'+title+'</b></p>'+rows.map(r=>'<p>'+esc('第 '+r.line+' 行 · '+r.part+' · '+r.action+(r.ambiguous?' · 指代待核':'')+(r.uncertain?' · 语境待核':'')+'　'+r.quote)+'</p>').join('');
  return '<details><summary>对照两版 · '+esc(event.part)+'动作</summary>'+
    list('原稿',event.original)+list('修订稿',event.candidate)+(event.truncated?'<small>仅列首尾动作</small>':'')+'</details>';
}
function excludedLines(rows){
  return (rows||[]).map(e=>'第 '+e.index+' 条'+(e.line?' · 稿件第 '+e.line+' 行':'')+'　'+e.error+
    (e.quote?'「'+e.quote+'」':'')+(e.priorRefs?.length?' · 前章 '+e.priorRefs.join('、'):'')+
    (e.candidateLines?.length?' · 候选行 '+e.candidateLines.join('、'):'')+'　引用 '+(e.refs.join('、')||'无')+'　可作冲突依据 '+(e.eligible.join('、')||'无'));
}
function excludedNotice(rows){
  if(!rows?.length)return '';
  return '<details class="warning handoff"><summary>'+rows.length+' 条意见未通过校验，已排除</summary>'+
    excludedLines(rows).map(s=>'<p>'+esc(s)+'</p>').join('')+'<small>这些意见不会带入修订。请对照原稿核实模型的总体判断。</small></details>';
}
const form=(title,input)=>`<label class="field"><span>${esc(title)}</span>${input}</label>`;
const panel=$('#panel'), app=$('#app');
let data,idx,chapters,selection='',page='desk',tab='timeline',kind='',q='',filter='pending',mode='notes',scope='',at='',working=false;
let reviewDoc='',selected=new Set(),limit=80,confirmJob=null,noticeTimer,requestSeq=0;
let bindSearch='exact';
let expandedTools=false,releaseInfo=null;
const mainPages=['desk','docs','smart','cards','writer'];
function releaseButton(){
  return releaseInfo?btn('release','新版 '+releaseInfo.version+' 可用','','release','up'):'';
}
async function checkLauncher(){
  try{
    releaseInfo=(await api('release-info')).release;
    const slot=$('#release-slot');
    if(slot)slot.innerHTML=releaseButton();
  }catch{/* Read-only desktop notifications never interrupt writing. */}
}
function showRelease(){
  if(!releaseInfo)return;
  const link=(url,name)=>`<a class="release-link" target="_blank" rel="noopener noreferrer" href="${esc(url)}">${name} ↗</a>`;
  modal('发现新版 '+releaseInfo.version,`<p>GitHub · ${esc(releaseInfo.repo)}</p>
    <p>当前稿件可以继续编辑。请先保存工作稿，在创作首页备份，回启动器停止旧版。将新版完整解压到新目录，从书架打开原有作品。</p>
    <p>${link(releaseInfo.page,'查看发布说明')}　${releaseInfo.download?link(releaseInfo.download,'下载便携版'):'暂未找到 Windows 便携包'}</p>`,btn('close','继续写作','','primary'));
}
const note=k=>data.notes[k];
const chap=k=>chapters.get(k)?.title||k;
const live=()=>values(data.notes).filter(n=>!['superseded','retired','rejected','corrected'].includes(n.state));
const waiting=()=>values(idx.mentions).filter(m=>!m.entity).length;
const eventStatus=e=>e.state==='ignored'?'ignored':e.state==='check'?'check':e.decision==='accept'?'ready':'pending';
const cardName=c=>c.names.join(' / ')+(c.roles.length?' · '+c.roles.join('、'):'');
const titleOf=k=>Object.hasOwn(idx.cards,k)?cardName(idx.cards[k]):(k==='-'?'忽略':k||'未指定');
const matched=s=>String(s).toLowerCase().includes(q.toLowerCase().trim());
function notify(text){
  clearTimeout(noticeTimer);
  $('#notice').textContent=text;
  $('#notice').classList.add('show');
  noticeTimer=setTimeout(()=>$('#notice').classList.remove('show'),3800);
}
async function api(route,values={},signal){
  const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Studio':$('meta[name="studio-key"]').content},
    body:JSON.stringify({route,version:data?.version,...values}),signal});
  const result=await response.json();
  if(!response.ok) throw Error(result.error||'档案请求失败');
  return result;
}
function modal(title,body,foot='',wide=false){
  panel.className=wide?'wide':'';
  panel.innerHTML=`<header><h2 id="panel-title">${esc(title)}</h2>${ico('close','关闭','close')}</header><div class="body">${body}</div>${foot?'<footer>'+foot+'</footer>':''}`;
  if(!panel.open) panel.showModal();
  panel.scrollTop=0;
}
function closePanel(){panel.close();confirmJob=null}
function problem(err){
  const msg=err instanceof TypeError && err.message.includes('fetch')?'无法连接本机服务，请检查工作台是否仍在运行。':err.message;
  if(!data){app.innerHTML=empty('无法打开档案',msg,btn('reload','重试','','primary','refresh'));return}
  if(panel.open){
    panel.querySelector('.err')?.remove();
    const d=document.createElement('div');d.className='err';d.textContent=msg;
    panel.querySelector('.body').prepend(d);d.scrollIntoView({block:'nearest'});
  }else notify(msg);
}
async function load(reset=false){
  const seq=++requestSeq;
  const result=await api('state',{at:at||null});
  if(seq!==requestSeq)return;
  data=result;idx=data.index;
  let number=0;
  chapters=new Map(data.chapters.map(c=>[c.id,{...c,num:c.kind==='final'?++number:null}]));
  if(reset || !Object.hasOwn(idx.cards,selection))selection=orderedCards()[0]?.[0]||'';
  if(reset && location.hash==='#cards')page='cards';
  if(reset && location.hash==='#smart')page='smart';
  if(page==='smart')await smartUI.refresh();
  if(reset && location.hash==='#docs')page='docs';
  if(reset && location.hash==='#write')page='writer';
  if(reset && location.hash==='#create')page='creator';
  if(reset && location.hash==='#plan')page='planning';
  if(reset && location.hash==='#style')page='voice';
  if(reset && location.hash==='#edit')page='editor';
  if(page==='desk')await deskUI.refresh();
  if(page==='editor')await editorUI.refresh();
  if(page==='voice')await voiceUI.refresh();
  if(page==='planning')await planningUI.refresh();
  if(page==='writer')await writingUI.refresh();
  if(page==='creator')await creatorUI.refresh();
  selected.clear();
  render();
  if(reset)await intakeUI.start();
}
function orderedCards(){
  const rows=entries(idx.cards);
  if(data.demo)rows.sort((a,b)=>Number(b[1].roles.includes('修复师'))-Number(a[1].roles.includes('修复师')));
  return rows;
}
function avatar(c,big=false){
  const number=c.roles.includes('修复师')?0:c.roles.includes('记者')?1:2;
  const art=c.kind==='person'?(data.demo && ['周岚','林牧'].includes(c.names[0])?portrait(number):esc(Array.from(c.names[0])[0])):icon(glyph[c.kind],big?40:20);
  return `<span class="avatar ${c.kind} ${big?'big':''}">${art}</span>`;
}
function sidebar(){
  const navItem=id=>{
    const [title,ic]=pages[id];
    return `<button data-act="nav" data-id="${id}" class="${page===id?'active':''}">${icon(ic,19)}${title}${count(counts[id])}</button>`;
  };
  const notes=live(),counts={bind:waiting(),review:notes.filter(n=>n.state==='pending').length+values(idx.events).filter(e=>eventStatus(e)==='pending').length,
    impact:notes.filter(n=>n.state==='check').length+idx.issues.length,docs:data.queue.length};
  return `<aside><div class="brand">${brand}Novel Agent</div>
  <button class="book" data-act="nav" data-id="docs"><span class="cover">${icon('book',20)}</span><span class="grow"><small>${data.demo?'示例作品':'当前作品'}</small><strong>${esc(data.book||'未命名作品')}</strong></span>${icon('arrow',15)}</button>
  <nav><div class="cap">常用</div>${mainPages.map(navItem).join('')}
    <details id="more-tools" ${expandedTools||!mainPages.includes(page)?'open':''}><summary>更多工具</summary>
     <div class="cap">写作与审稿</div>${['creator','editor','planning','voice'].map(navItem).join('')}
     <div class="cap">档案核对</div>${['bind','review','impact'].map(navItem).join('')}
    </details></nav>
  <div class="bottom"><div id="release-slot" aria-live="polite">${releaseButton()}</div>${btn('help','使用指南','','','help')}<div class="local"><i></i>${data.demo?'本机体验 · 退出后清除':'本机档案 · 本地保存'}<small>v3.3.0</small></div></div></aside>
  <button class="shade" data-act="menu" aria-label="收起菜单"></button>`;
}
function render(){
  const cut=page==='cards'&&data.book?`<label class="cut">${icon('book',16)}<select aria-label="章节断点" id="at">${opt('','全书进度',at)}${data.chapters.filter(c=>c.kind==='final').map(c=>opt(c.id,'截至 '+c.title,at)).join('')}</select>${icon('down',15)}</label>`:'';
  const exportBtn=page==='desk'?deskUI.toolbar():page==='editor'?editorUI.toolbar():page==='voice'?voiceUI.toolbar():page==='planning'?planningUI.toolbar():page==='creator'?creatorUI.toolbar():page==='writer'?writingUI.toolbar():data.book&&page==='cards'?btn('export','导出档案','','primary','export'):'';
  app.innerHTML=`${sidebar()}<main><header class="top"><div class="mobile">${ico('menu','工作台菜单','menu')}</div><h1>${pages[page][0]}</h1>
    <div class="actions">${cut}${ico('reload','刷新档案','refresh')}${exportBtn}</div></header>
    <section id="screen"></section></main>`;
  const more=$('#more-tools');
  more.ontoggle=()=>{if(more.isConnected)expandedTools=more.open};
  screen();
}
function screen(){
  const area=$('#screen');
  if(page==='desk'){deskUI.show();return}
  if(page==='smart'){smartUI.show();return}
  if(page==='writer'){writingUI.show();return}
  if(page==='creator'){creatorUI.show();return}
  if(page==='planning'){planningUI.show();return}
  if(page==='editor'){editorUI.show();return}
  if(page==='voice'){voiceUI.show();return}
  if(page==='cards'){
    area.className='workspace';
    area.innerHTML=`<section class="directory"><div class="dirhead">${search('搜索姓名、化名或编号')}<div class="kinds">${entries({'':'全部',...kinds}).map(([k,name])=>btn('kind',name,k,kind===k?'chosen':'')).join('')}</div></div><div id="roster"></div></section><article id="detail"></article>`;
    roster(); detail();return;
  }
  area.className='workspace worklist';
  if(page==='docs')area.innerHTML=documents();
  else {area.innerHTML=controls()+'<div id="results"></div>';results()}
}
function search(placeholder){
  return `<label class="search">${icon('search',17)}<input aria-label="搜索" id="search" type="search" autocomplete="off" value="${esc(q)}" placeholder="${placeholder}"><kbd>/</kbd></label>`;
}
function roster(){
  const rows=orderedCards().filter(([k,c])=>(!kind||c.kind===kind)&&matched(cardName(c)+' '+k));
  $('#roster').innerHTML=entries(kinds).map(([type,name])=>{
    const group=rows.filter(([,c])=>c.kind===type);
    if(!group.length)return '';
    return `<h4>${name}<span>${group.length}</span></h4>${group.map(([key,c])=>`<button class="entry ${selection===key?'selected':''}" data-act="card" data-id="${esc(key)}">
      ${avatar(c)}<span class="grow"><strong>${esc(c.names[0])}</strong>${c.kind==='person'?' <small>'+esc(c.roles.join('、')||c.names.slice(1).join(' / '))+'</small>':''}</span>
      ${selection===key?icon('arrow',15):'<span class="muted">'+c.mentions.length+'</span>'}</button>`).join('')}`;
  }).join('')||empty('暂无匹配项',q?'试试其他关键词':'先为提及指定归属');
}
function recordList(c){
  const byNote=new Map();
  for(const mid of c.mentions){
    const m=idx.mentions[mid];
    for(const k of m.notes)if(note(k))byNote.set(k,{n:note(k)});
  }
  for(const key of c.events){
    const e=idx.events[key];
    if(e && note(e.note))byNote.set(e.note,{n:note(e.note),e});
  }
  return [...byNote.values()].sort((a,b)=>(chapters.get(a.n.doc)?.pos-chapters.get(b.n.doc)?.pos)||(a.n.line-b.n.line));
}
function tagFor(n,e){
  if(n.smart)return label('AI · '+n.smart,'person');
  if(!e)return label(layers[n.layer],n.layer==='character'?'mind':'');
  return label(e.verb==='relation'?'人物关系':data.verbs[e.verb],e.ids.item?'item':e.ids.ability?'ability':e.ids.thread?'thread':'person');
}
function timeline(rows){
  let previous='';
  return rows.map(({n,e})=>{
    const d=chapters.get(n.doc),first=previous!==n.doc;previous=n.doc;
    return `${first?'<h3 class="chapter"><i></i><small>第 '+d.num+' 章</small>'+esc(d.title)+'</h3>':''}
      <button class="moment" data-act="source" data-id="${esc(n.id)}">${tagFor(n,e)}<span class="grow">${esc(n.text)}</span>
        ${n.state!=='ready'?state(n.state):e && eventStatus(e)!=='ready'?label('关系待核','pending'):''}<span class="origin">原文 ${icon('open',14)}</span></button>`;
  }).join('')||empty('当前没有记录','可切换断点或查看其他分类');
}
function detail(){
 const c=idx.cards[selection],el=$('#detail');
 if(!c){
   const [title,tip,id]=!data.chapters.length?['从导入章节开始','选择本地 UTF-8 纯文本或 Markdown 文稿。','docs']:
     !values(idx.mentions).length?['暂无实体','在章节管理中运行离线建档，或切换到全书进度。','docs']:
     ['还有提及未核对','确认提及归属后，人物和物件等档案会出现在这里。','bind'];
   el.innerHTML=empty(title,tip,btn('nav',pages[id][0],id,'primary','arrow'));return;
 }
 const rows=recordList(c);
 const known=rows.filter(({n})=>n.layer==='character'&&c.kind==='person'&&c.names.includes(n.who)&&n.quote.split(n.who).length===2);
 const links=new Map();
 for(const eid of c.events){
   const e=idx.events[eid];
   for(const k of new Set(values(e.ids))){
    if(k!==selection&&Object.hasOwn(idx.cards,k)){
      if(!links.has(k))links.set(k,[]);
      links.get(k).push(e);
    }
   }
 }
 const tabs=[['timeline','经历时间线',rows.length],['links','关联实体',links.size]];
 const smartRows=rows.filter(r=>r.n.smart);
 if(smartRows.length)tabs.splice(1,0,['smart','AI 归纳',smartRows.length]);
 if(c.kind==='person')tabs.push(['mind','本人认知',known.length]);
 if(!tabs.some(([t])=>t===tab))tab='timeline';
 const first=rows[0]?.n, status=c.state;
 let summary='';
 if(status.holder)summary='最后确认接收人 · '+titleOf(status.holder);
 if(status.stage)summary={open:'尚未解答',closed:'已找到前后呼应',unpaired:'解答缺少前文依据'}[status.stage];
 if(status.actors)summary=entries(status.actors).map(([k,v])=>titleOf(k)+' · '+data.verbs[v]).join('，');
 if(c.names.length>1)summary='其他称呼 · '+c.names.slice(1).join('、');
 el.innerHTML=`<div class="hero">${crane}${avatar(c,true)}<div class="profile">
 <div class="headline"><h2>${esc(c.names[0])}</h2>${label(c.roles.join('、')||kinds[c.kind],'person')}</div>
 ${summary?'<p>'+esc(summary)+'</p>':''}
 <div class="facts"><span>${icon('book',15)}初见于《${esc(chap(first.doc))}》</span><span>${icon('layers',15)}${new Set(rows.map(x=>x.n.doc)).size} 章 · ${c.mentions.length} 处提及</span></div>
 </div></div>
 <div class="detailbar"><div class="tabs">${tabs.map(([t,name,n])=>`<button class="${tab===t?'chosen':''}" data-act="tab" data-id="${t}">${name}<small>${n}</small></button>`).join('')}</div>
 <div class="actions">${ico('w-focus','围绕该实体构思','spark',selection)}${ico('p-entity','为该实体规划剧情','layers',selection)}${btn('manage','调整归属',selection,'plain','edit')}${ico('export','导出当前实体卡','export',selection)}</div></div>
 <div class="story">${c.unverified_alias?'<p class="warning">多称归属由作者指定，此处尚无已核准的化名证据。</p>':''}
 ${idx.issues.filter(x=>c.events.includes(x.event)).map(x=>'<p class="warning">'+esc(x.message)+'</p>').join('')}
 ${tab==='smart'?smartUI.summary(smartRows):tab==='links'?([...links].map(([key,events])=>`<button class="relation" data-act="jump" data-id="${esc(key)}">${avatar(idx.cards[key])}<span class="grow"><strong>${esc(titleOf(key))}</strong><small>${events.map(e=>esc(e.relation||data.verbs[e.verb])+(e.state==='ready'?'':'（待核）')).join(' · ')}</small></span>${icon('arrow')}</button>`).join('')||empty('暂时没有关联实体')):timeline(tab==='mind'?known:rows)}
 </div>`;
}

function documents(){
 const rows=data.chapters;
 return `<div class="bar"><div class="grow"><h2>${esc(data.book||'新建作品')}</h2><p>${rows.length} 篇文稿 · ${data.queue.length} 章等待离线建档</p></div>
 ${btn('import','导入章节','','','up')}${data.queue.length?btn('archive','离线建档','','primary','spark'):''}</div>
 <div class="pad">${rows.map(c=>`<div class="line">${icon('docs')}<strong class="grow">${esc(c.title)}</strong>${label({final:'正文',draft:'草稿',outline:'提纲'}[c.kind],c.kind==='final'?'ready':'')}<small>${c.size.toLocaleString()} 字符</small>${btn('import','更新快照',c.id,'plain','refresh')}</div>`).join('')||empty('导入第一批文稿','按文件名顺序追加 UTF-8 编码的 TXT 或 Markdown 章节。')}
 <p class="tip">更新快照只替换档案库中的文本。先预览改动影响，确认后再运行离线建档。草稿和提纲不会参与提取。</p></div>`;
}
function bindPlaceholder(){
 return {exact:'输入完整名称，如人名或物件名',contains:'输入名称中的部分文字',full:'搜索名称、原文、编号或章节'}[bindSearch];
}
function mentionMatches(m){
 const term=q.trim();
 if(!term)return true;
 if(bindSearch==='full')return matched([m.name,m.role,m.quote,m.entity,chap(m.doc)].join(' '));
 if(bindSearch==='contains')return matched(m.name);
 return m.name.trim().toLowerCase()===term.toLowerCase();
}
function controls(){
 const items=page==='bind'?{pending:'未指定',ready:'已绑定',ignored:'已忽略',all:'全部'}:
   mode==='events'?{pending:'待审核',ready:'关系已确认',check:'待核',ignored:'已忽略',all:'全部'}:
   {pending:'待审核',ready:'已采纳',check:'待核',all:'全部'};
 const intro=page==='bind'?'按高亮名称核对归属。确认是同一人物再合并，全文搜索会包含同句中的其他人物。':
   page==='impact'?'核对依据发生变化的判断，及依赖它们的后续记录。':
   mode==='events'?'事件归属和正文判断分别审核。两者都通过后，事件才会更新实体状态。':'采纳的判断才会进入写作材料。点开原文可以查看前提、纠正或归档。';
 return `<div class="bar wrap"><div class="grow"><p>${intro}</p></div>
 ${page==='review'?'<div class="switch">'+btn('mode','正文判断','notes',mode==='notes'?'chosen':'')+btn('mode','事件关系','events',mode==='events'?'chosen':'')+'</div>':''}
 </div><div class="tool">${page==='bind'?'<select aria-label="搜索范围" id="bind-search">'+entries({exact:'名称精确匹配',contains:'名称包含',full:'全文搜索'}).map(([k,v])=>opt(k,v,bindSearch)).join('')+'</select>':''}
 ${search(page==='bind'?bindPlaceholder():'搜索记录或章节')}${page!=='impact'?'<select aria-label="筛选状态" id="filter">'+entries(items).map(([k,v])=>opt(k,v,filter)).join('')+'</select>':''}
 ${reviewDoc?btn('d-all','取消章节限定 · '+chap(reviewDoc),'','plain','close'):''}${scope?btn('unscope','取消限定 · '+titleOf(scope),'','plain','close'):''}</div>`;
}
function listing(){
 if(page==='bind')return entries(idx.mentions).filter(([id,m])=>
   (!scope||m.entity===scope)&&(filter==='all'||filter===(!m.entity?'pending':m.entity==='-'?'ignored':'ready'))&&mentionMatches(m));
 if(page==='review'&&mode==='events')return entries(idx.events).filter(([,e])=>(!reviewDoc||note(e.note).doc===reviewDoc)&&(filter==='all'||filter===eventStatus(e))
    &&matched([note(e.note).quote,chap(note(e.note).doc),data.verbs[e.verb]].join(' ')));
 return live().filter(n=>(!reviewDoc||n.doc===reviewDoc)&&(page==='impact'?n.state==='check':filter==='all'||n.state===filter)
   &&matched([n.text,n.quote,chap(n.doc),n.id].join(' '))).map(n=>[n.id,n]);
}
function chooseBox(k,description){
 return `<input aria-label="选择 ${esc(description)}" type="checkbox" data-select="${esc(k)}" ${selected.has(k)?'checked':''}>`;
}
function resultRow(k,r){
 if(page==='bind'){
   const current=r.entity?titleOf(r.entity):r.why;
   return `<div class="line">${chooseBox(k,r.name)}<div class="grow"><div class="meta">${label(kinds[r.kind],r.kind)}<strong>${esc(r.role+r.name)}</strong>${esc(chap(r.doc))} · 第 ${r.line} 行，第 ${r.column} 列</div>
    <p>${highlight(r.quote,r.name,r.offset)}</p><small>${r.entity?'当前归属　':'建议　'}${esc(current)}${r.entity&&r.entity!=='-'?' · '+esc(r.entity):''}</small></div>
    ${btn('source','原文',r.notes[0],'plain','open')}${btn('assign','指定',k)}</div>`;
 }
 const event=page==='review'&&mode==='events';
 const n=event?note(r.note):r;
 const can=event||(page==='review'&&n.state==='pending');
 const deps=n.needs.map(key=>note(key)?btn('source','前提 · '+note(key).text,key,'dependency','link'):'').join('');
 return `<div class="line">${can?chooseBox(k,n.text):icon(page==='impact'?'alert':'docs')}<div class="grow">
   <div class="meta">${tagFor(n,event?r:null)} ${event?label({ready:'关系已确认',pending:'关系待审',check:'关系待核',ignored:'关系已忽略'}[eventStatus(r)],eventStatus(r)):state(n.state)}
   ${esc(chap(n.doc))} · ${n.line?'第 '+n.line+' 行':'已失去定位'}</div><p>${esc(n.text)}</p>
   ${event?'<small>正文判断 · '+names[n.state]+'　'+values(r.ids).map(v=>esc(titleOf(v))).join(' / ')+'</small>':''}
   ${n.reasons.length?'<div class="risk">'+esc(n.reasons.join('，'))+'</div>':''}${deps}
   </div>${btn('source','查看原文',n.id,'plain','open')}</div>`;
}
function results(){
 const rows=listing(), visible=rows.slice(0,limit);
 const eligible=visible.filter(([,r])=>page==='bind'||page==='review'&&(mode==='events'||r.state==='pending'));
 const all=eligible.length&&eligible.every(([id])=>selected.has(id));
 const hint=page==='bind'&&bindSearch==='exact'&&q.trim()?'请核对完整名称，或切换到「名称包含」「全文搜索」。':q?'请换一个关键词':'已保存的决定会保留在本地档案里。';
 const extra=page==='impact'?idx.issues.map(i=>`<div class="line">${icon('alert')}<p class="grow">${esc(i.message)}</p>${btn('source','查看依据',idx.events[i.event].note,'plain')}</div>`).join(''):'';
 $('#results').innerHTML=`<div class="batch">${eligible.length?btn('all',all?'取消本页':'选择本页','','plain','check'):''}<small>${selected.size?'已选 '+selected.size+' / ':''}共 ${rows.length} 条</small><span class="grow"></span>
 ${!selected.size?'':page==='bind'?btn('suggest','采用所选建议')+btn('assign','指定归属','','primary','people'):mode==='events'?btn('vote','忽略','ignore')+btn('vote','确认关系','accept','primary','tick'):btn('decide','拒绝','reject')+btn('decide','采纳','accept','primary','tick')}</div>
 <div class="pad">${extra}${visible.map(([k,r])=>resultRow(k,r)).join('')||(!extra?empty('当前没有匹配的记录',hint):'')}
 ${rows.length>limit?btn('more','加载更多','','plain','down'):''}</div>`;
}
function highlight(s,word,offset){
 const start=offset??s.indexOf(word);
 if(start<0 || s.slice(start,start+word.length)!==word)return esc(s);
 return esc(s.slice(0,start))+'<mark>'+esc(word)+'</mark>'+esc(s.slice(start+word.length));
}
async function showSource(key){
 const n=note(key), src=await api('source',{id:key});
 const children=live().filter(r=>r.needs.includes(key));
 const anchors=(keys,title)=>keys.length?'<h3>'+title+'</h3>'+keys.map(k=>note(k)?btn('source',note(k).text,k,'dependency','link'):'').join(''):'';
 const actions=at?'':n.state==='pending'?btn('single','拒绝',key)+btn('singleYes','采纳这条判断',key,'primary','tick'):
   ['ready','check'].includes(n.state)?(n.state==='ready'&&n.layer==='fact'?btn('reader-note','补充读者所知',key)+btn('p-fact','作为规划依据',key):'')+
     btn('retire','停用旧判断',key)+btn('correct','纠正判断',key,'primary','edit'):'';
 modal('原文对照',`<div class="meta">${state(n.state)}${label(layers[n.layer])} ${esc(chap(n.doc))} · ${n.line?'第 '+n.line+' 行':'未定位'}</div>
 <h3>档案判断</h3><p>${esc(n.text)}</p>${n.reasons.length?'<p class="warning">'+esc(n.reasons.join('，'))+'</p>':''}
 <h3>登记引文</h3><blockquote>${esc(n.quote)}</blockquote>
 <h3>当前原稿</h3>${src.current?'':'<p class="risk">引文已消失或不再唯一。以下仅显示可用的章首内容，未自动匹配。</p>'}
 <div class="excerpt">${src.lines.map((line,i)=>`<div><small>${src.start+i}</small><span>${src.start+i===n.line?highlight(line,n.quote):esc(line)}</span></div>`).join('')||'当前目录没有来源。'}</div>
 ${anchors(n.needs,'依赖前提')}${anchors(children.map(n=>n.id),'直接依赖这条判断的记录')}<p class="tip">${at?'当前在章节断点内浏览，回到全书进度后可审核。':'操作只更新档案，不改写原稿。'}</p>`,btn('close','关闭')+actions,true);
}
function assign(id){
 const keys=id?[id]:[...selected],m=idx.mentions[keys[0]];
 if(!keys.every(k=>idx.mentions[k].kind===m.kind))throw Error('请选择同一种类型的提及，再合并到一个实体。');
 const choices=new Map();
 for(const [k,c] of orderedCards())if(c.kind===m.kind)choices.set(k,cardName(c)+' · '+k);
 for(const r of values(idx.mentions))if(r.kind===m.kind && r.proposal && r.proposal!=='-'&&!choices.has(r.proposal))
   choices.set(r.proposal,'建议新建 · '+r.role+r.name+' · '+r.proposal);
 const option=keys.length===1?m.proposal:'';
 const names=[...new Set(keys.map(k=>idx.mentions[k].name))];
 modal('调整'+kinds[m.kind]+'归属',`<p>已选择 ${keys.length} 处提及。选择已有编号可合并归属，新建编号可拆分同名实体。</p>
 ${names.length>1?'<p class="warning">选中了 '+names.length+' 种名称（'+esc(names.slice(0,5).join('、'))+(names.length>5?'…':'')+'）。请先确认它们属于同一实体。</p>':''}
 <div class="compact">${keys.map(k=>`<p>${highlight(idx.mentions[k].quote,idx.mentions[k].name,idx.mentions[k].offset)}</p>`).join('')}</div>
 ${form('指定到同一实体',`<select id="target">${opt('','暂不指定 / 解除绑定',option)}${opt('+','新建独立编号',option)}${[...choices].map(([k,v])=>opt(k,v,option)).join('')}${opt('-','忽略这些提及',option)}</select>`)}
 <div id="newbox" hidden>${form('新编号','<input id="identity" maxlength="96" placeholder="例如 p-01 或 记者甲">')}</div>
 ${form('调整说明（可选）','<input id="why" placeholder="例：两张证件上的职业不同">')}`,btn('close','取消')+btn('previewAssign','预览调整',id,'primary'));
}
function changeForm(op,id){
 modal(op==='correct'?'纠正判断':'停用旧判断',`<blockquote>${esc(note(id).text)}</blockquote>
 ${op==='correct'?form('作者裁定','<input id="replacement" placeholder="输入一行修正后的判断">'):''}
 ${form('依据','<input id="why" placeholder="请说明依据">')}<p class="tip">旧判断会退出可用材料，依赖它的后文可能转为待核。作者裁定只在作者视角中提供。</p>`,
 btn('close','取消')+btn('doChange','预览影响',id,'primary'));
}
function importDialog(id){
 modal(id?'更新章节快照':'导入文稿',`${id?'<h3>'+esc(chap(id))+'</h3><p>只替换这一章在档案库中的快照，保留原章节编号、标题和类型。</p>':
 ' <p>按文件名的数字顺序追加章节，每个文件一章。更新已有章节请使用“更新快照”。</p>'}
 ${!data.book?form('作品名称','<input id="newbook" placeholder="请输入作品名称">'):''}
 ${form('本机文稿 · UTF-8 编码',`<input id="files" type="file" accept=".txt,.md" ${id?'':'multiple'}>`)}
 ${id?'':form('本批类型','<select id="docKind"><option value="final">正文</option><option value="draft">草稿</option><option value="outline">提纲</option></select>')}
 <p class="tip">单批最多 2,000 章、请求上限 24 MiB。文件在浏览器中读取，只提交到当前本机服务。</p>
 ${!id?'<label class="w-toggle"><input id="import-build" type="checkbox">导入正文后同时运行离线建档（含此前排队章节）</label>':''}
 ${data.demo?'<p class="warning">当前为临时示例，关闭服务后更改会清除。正式作品请新建独立档案。</p>':''}`,
 btn('close','取消')+btn('readFiles','预览导入',id,'primary','up'));
}
async function readFiles(id){
 const files=[...$('#files').files].sort((a,b)=>a.name.localeCompare(b.name,'zh-CN',{numeric:true}));
 if(!files.length||files.length>2000||files.reduce((n,f)=>n+f.size,0)>24*1024*1024)throw Error('请选取非空、总计不超过 24 MiB 的文稿');
 const chapters=[];
 for(const f of files){
   if(!/\.(txt|md)$/i.test(f.name))throw Error('只支持纯文本或 Markdown 文件');
   const body=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
   chapters.push(id?{id,body}:{body,title:f.name.replace(/\.(txt|md)$/i,''),kind:$('#docKind').value});
 }
 await preview({op:'import',book:$('#newbook')?.value,chapters,build:!!$('#import-build')?.checked&&$('#docKind')?.value==='final'});
}

async function preview(action){
 if(action.op==='source-sync')intakeUI.remember(action);
 const out=await api('preview',{action});
 if(action.op.startsWith('desk-')){confirmJob={action,ticket:out.ticket};deskUI.confirm(action,out);return}
 if(action.op.startsWith('voice-')){
   confirmJob={action,ticket:out.ticket};
   voiceUI.confirm(out.profile);return;
 }
 if(action.op.startsWith('story-')){
   confirmJob={action,ticket:out.ticket};
   planningUI.confirm(out);return;
 }
 if(['writer','creator'].includes(page)&&action.op==='import'){
   const entry=action.chapters[0];
   const kind=entry.kind==='outline'?'提纲':'草稿';
   confirmJob={action,ticket:out.ticket};
   modal('确认另存为'+kind,'<h3>'+esc(entry.title)+'</h3><p>将向草稿夹追加一份独立'+kind+'，共 '+entry.body.length+' 字符。不会替换原稿，也不会采纳为事实。</p><div class="compact raw">'+esc(entry.body)+'</div>',
     btn('w-back-edit','返回编辑')+btn('apply','确认另存','','primary','tick'),true);
   return;
 }
 const title=({bind:'调整归属',vote:'审核事件关系',accept:'采纳判断',reject:'拒绝判断',retire:'停用旧判断',correct:'纠正判断',import:'更新文稿快照','source-sync':'同步来稿',archive:'运行离线建档','reader-note':'新增读者候选'})[action.op];
 const approved=out.count>0;
 const effect=out.impact||[];
 const affected=effect.filter(r=>r.state==='check'||r.reasons.length);
 const desc=action.op==='archive'?'将按目录顺序离线提取候选。正文判断和实体归属需要另行审核。':['import','source-sync'].includes(action.op)?(action.build?'同步离线建档 '+(out.processed?.length||0)+' 章，新增候选 '+(out.added||0)+' 条，替换旧候选 '+(out.replaced||0)+' 条。只写入本机档案。':'仅修改本机档案快照。导入后请运行离线建档。'):'仅更新档案，保留原始文稿。';
 confirmJob={action,ticket:out.ticket};
 modal('确认'+title,`<h3>${out.count} 项操作 · ${affected.length} 条判断需要核对</h3><p>${desc}</p>
 ${action.op==='correct'?'<blockquote>'+esc(action.text)+'</blockquote>':''}
 ${(out.held||[]).length?'<p class="warning">'+out.held.length+' 条已确认的实体关系会退出可用状态，请重新核对。</p>':''}
 ${out.warnings.map(w=>'<p class="risk">'+esc(w)+'</p>').join('')}
 ${(out.tracking||[]).map(w=>'<p class="warning">'+esc(w)+'</p>').join('')}
 <div class="compact">${action.chapters?.map(c=>'<p>'+esc(c.title||chap(c.id))+' · '+c.body.length+' 字符</p>').join('')||''}
 ${(out.entries||[]).map(c=>{
    const name=esc(({add:'追加',edit:'更新',link:'关联'})[c.status]+' · '+c.title+' · '+c.size+' 字符');
    return c.status==='link'?'<p>'+name+'</p>':'<details class="x-card"><summary>'+name+'</summary>'+
     (c.line?'<small>首处差异 · 原第 '+c.line+' 行附近，确认后更新整章</small><div class="x-old">'+esc(c.before)+'</div>':'<small>开头节选</small>')+
     '<div class="x-new">'+esc(c.after)+'</div></details>';
   }).join('')}
 ${page==='smart'&&action.op==='bind'?smartUI.previewPeople(out.changes||[]):(out.changes||[]).map(r=>'<p>'+(r.to!==undefined?esc(chap(r.doc)+' · '+r.name+'　'+titleOf(r.previous)+' → '+titleOf(r.to)+'  '+r.to):esc(note(r.note)?.text)+' · '+esc({accept:'确认',ignore:'忽略','':'暂缓'}[r.vote]))+'</p>').join('')}
 ${effect.map(r=>'<p>'+state(r.state)+' '+esc(r.text)+' <small>'+esc(r.reasons.join('，'))+'</small></p>').join('')}</div>
 ${out.queue?.length?'<p class="tip">待建档 '+out.queue.length+' 章</p>':''}
 ${approved?'':'<p>没有需要保存的变化。</p>'}`,(action.op==='source-sync'?btn('i-back','返回选章'):btn('close','取消'))+(approved?btn('apply','确认'+title,'','primary','tick'):''));
}
async function commit(){
 if(!confirmJob)return;
 const {action,ticket}=confirmJob;
 const res=await api('apply',{action,ticket});
 if(action.op==='source-sync'||action.op==='archive')intakeUI.reset();
 closePanel();
 if(action.op.startsWith('voice-')){
   voiceUI.saved(res.profile);await load();notify('文风档案已更新');return;
 }
 if(action.op.startsWith('story-')){
   page='planning';planningUI.saved(res.row);await load();
   notify('已更新规划，保留历史版本');return;
 }
 if(action.op.startsWith('desk-')){page='desk';await load();deskUI.done(action,res);return}
 if(['import','source-sync'].includes(action.op)&&action.build&&res.processed){page='desk';await load();deskUI.imported(res);return}
 if(action.op==='archive'){page='smart';filter='pending';q=scope=''}
 await load();
 if(page==='smart'&&action.op==='bind'){
   modal('人物归属已保存',`<p>已整理 ${res.count} 处提及。可以打开人物卡查看原句。未采纳的判断仍显示为候选，随时可以继续写作。</p>${(res.warnings||[]).map(t=>'<p>'+esc(t)+'</p>').join('')}`,
    btn('close','继续整理')+btn('s-open','审核 AI 候选','review')+btn('s-cards','查看人物卡',Object.values(action.changes)[0],'primary'));return;
 }
 notify(action.op==='archive'?`建档完成，新增 ${res.count} 条候选`:`已保存 ${res.count} 项调整`);
 if(action.op==='reader-note')await go('review');
 else if(res.warnings?.length)modal('建档提醒',res.warnings.map(w=>'<p>'+esc(w)+'</p>').join(''),btn('close','知道了'));
}
async function download(key){
 const {text}=await api('export',{id:key||null,at:at||null});
 const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;
 a.download=(data.book+'-'+(key?titleOf(key):'实体档案')).replace(/[\\/:*?"<>|]/g,'_').slice(0,100)+'.md';
 a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function help(){
 modal('使用指南',`<p>${data.demo?'当前使用虚构作品体验工作台。停止本机服务后，示例中的更改会清除。':'当前打开本机独立档案，所有确认过的操作会保存到所选数据库。'}</p>
 <h3>先完成一件小事</h3><p>从首页点「整理全书」预览建档，或点「检查剧情漏洞」核对跨章事件和最新章。想写下一章，可以点「构思下一章」或「续写并审稿」。首页「接入自己的 API」提供逐步说明。</p>
 <p>「AI 智能建档」是可选项，默认先选一章。确认发送前请核对服务和用量。没有模型也能免费整理人物、写作和备份。</p>
 <h3>1　接入文稿</h3><p>在启动器选「整理作品档案 → 导入已有小说」，可选整本、分章文件夹或妙笔库。已有档案可点「加入书架与关联稿件」更换来源。创作首页「检查来稿」可以预览同步，确认后默认离线建档。「自动收新章」只收录末尾新增章，遇到改稿会暂停。</p>
 <p>侧栏的「更多工具」可打开审稿、规划和身份核对。回桌面启动器点「检查更新」查看软件版本，自动提醒默认关闭。</p>
 <h3>工作稿编辑器</h3><p>选中正文，可在侧栏核对出处、续写、润色和扩写。对照改稿可粘贴整章，逐段选择后点「应用」。Ctrl + S 只打开保存预览。首页「导出」可分开下载定稿和作者档案。</p>
 <h3>2　核对身份</h3><p>选择提及，使用“指定归属”合并到已有编号，或创建新编号拆分。批量采用建议前请先核对每处原称和职业。原句相同的两个名字可以按列号区分。</p>
 <h3>3　审核和跟踪</h3><p>正文判断与事件关系要分开确认。点“查看原文”可以纠正或停用已采纳判断。更新章节快照后，请到改稿影响复核，再重新建档。</p>
 <h3>4　AI 创作</h3><p>先选择章节断点和创作视角，输入要求后预览实际请求。只有确认发送才会调用所选模型。回答可编辑后另存为草稿或提纲。</p>
 <h3>5　自主创作</h3><p>写下本次目标，预览检索材料。可逐步运行，或授权连续生成方案、细纲、候选正文与复核报告。每步完成后保存进度，可编辑为新分支。</p>
 <h3>6　剧情规划</h3><p>为伏笔和人物成长安排章节节点，维护写作偏好与长期约定。关联已采纳的正文事实后登记兑现。作者视角可以主动引用长期记忆。</p>
 <h3>7　文风档案</h3><p>按场景选取正式章节，离线分析叙述、句式、引语、描写与节奏。作者可选择引用维度并检查试写差异。</p>
 <h3>8　自主审稿</h3><p>选稿后先离线检查，可预览完整请求并让所选模型进一步审读。保存报告后可逐项处理、带入修订或复审。</p>
 <h3>9　创作首页</h3><p>保存本章目标和工作稿，在创作与审稿页面带回候选正文。核对预览后追加正式章节，提取的判断仍需人工审核。</p>
 <h3>10　备份和预算</h3><p>在首页点「备份」保存整库，通过启动器恢复到新文件。在「AI 创作 → 预算」设置当前模型的次数或费用上限。最后一次请求仍可能超出金额。</p>
 <h3>关于 Novel Agent</h3><p>© 2026 Novel Agent contributors · GPL-3.0-only。可依 GNU GPL 第 3 版使用、修改和再分发。软件不提供担保。完整许可见安装目录的 LICENSE，程序源码与构建脚本一同提供。</p>
 <p class="warning">档案和导出文件仅供作者查看，可能包含隐藏身份。章节断点限制展示的依据范围，无法隐藏作者已确认的别名。</p>`,btn('close','知道了','','primary'));
}
async function go(target,entity=''){
 bindSearch='exact';
 page=target;reviewDoc='';scope=entity;tab='timeline';filter=entity?'ready':'pending';mode='notes';
 selected.clear();q=kind='';limit=80;app.classList.remove('menu');
 if(target==='writer')writingUI.enter(entity,at);
 if(target==='creator')creatorUI.enter(at);
 if(at){at='';await load()}else{
   if(target==='desk')await deskUI.refresh();
   if(target==='smart')await smartUI.refresh();
   if(target==='writer')await writingUI.refresh();
   if(target==='creator')await creatorUI.refresh();
   if(target==='planning')await planningUI.refresh();
   if(target==='voice')await voiceUI.refresh();
   if(target==='editor')await editorUI.refresh();
   render()
 }
}
function resetRows(){
 selected.clear();limit=80;results();$('#results').scrollTop=0;
}
async function click(act,k){
 if(act.startsWith('t-'))return taskUI.act(act,k);
 if(act.startsWith('s-'))return smartUI.act(act,k);
 if(act.startsWith('i-')||['x-scan','x-toggle','x-sync'].includes(act))return intakeUI.act(act);
 if(act.startsWith('x-'))return workshopUI.act(act,k);
 if(act.startsWith('d-'))return deskUI.act(act,k);
 if(act.startsWith('w-'))return writingUI.act(act,k);
 if(act.startsWith('c-'))return creatorUI.act(act,k);
 if(act.startsWith('p-'))return planningUI.act(act,k);
 if(act.startsWith('q-'))return editorUI.act(act,k);
 if(act.startsWith('v-'))return voiceUI.act(act,k);
 switch(act){
  case 'menu':app.classList.toggle('menu');break;
  case 'help':help();break;
  case 'release':showRelease();break;
  case 'nav':await go(k);break;
  case 'manage':await go('bind',k);break;
  case 'unscope':scope='';q='';selected.clear();screen();break;
  case 'kind':kind=k;screen();break;
  case 'card':case 'jump':
    selection=k;tab='timeline';
    if(act==='jump'){kind=q='';screen()}else{roster();detail()}
    if(innerWidth<=760)$('#detail').scrollIntoView({block:'start'});break;
  case 'tab':tab=k;detail();break;
  case 'mode':mode=k;filter='pending';q='';selected.clear();screen();break;
  case 'source':await showSource(k);break;
  case 'reader-note':
   modal('补充读者所知','<blockquote>'+esc(note(k).quote)+'</blockquote><p>只写读到这一章就能确认的内容。请保留人物的误导和悬念，不要透露作者掌握的答案。</p>'+
     form('读者已知内容','<input maxlength="1000" id="reader-entry">'),btn('close','返回')+btn('reader-add','预览候选',k,'primary'));
   break;
  case 'reader-add':await preview({op:'reader-note',id:k,text:$('#reader-entry').value});break;
  case 'reload':at='';await load();notify('已读取最新本机档案');break;
  case 'close':if(deskUI.discard())closePanel();break;
  case 'export':await download(k);break;
  case 'all':{
   const input=[...document.querySelectorAll('[data-select]')],clear=input.every(el=>el.checked);
   input.forEach(el=>clear?selected.delete(el.dataset.select):selected.add(el.dataset.select));
   results();break;
  }
  case 'more':limit+=80;results();break;
  case 'assign':assign(k);break;
  case 'previewAssign':{
    const keys=k?[k]:[...selected];
    const to=$('#target').value==='+'?$('#identity').value.trim():$('#target').value;
    if($('#target').value==='+'&&(!to||to==='-'||Object.hasOwn(idx.cards,to)))throw Error('请填写未使用的新编号');
    await preview({op:'bind',changes:Object.fromEntries(keys.map(v=>[v,to])),reason:$('#why').value});break;
  }
  case 'suggest':{
    const choices=[...selected].map(i=>[i,idx.mentions[i].proposal]);
    if(choices.some(([,to])=>!to||to==='-'))throw Error('所选提及中有身份不明或已忽略的条目，请单独指定归属');
    await preview({op:'bind',changes:Object.fromEntries(choices)});break;
  }
  case 'decide':await preview({op:k,ids:[...selected]});break;
  case 'vote':await preview({op:'vote',changes:Object.fromEntries([...selected].map(id=>[id,k]))});break;
  case 'single':case 'singleYes':await preview({op:act==='single'?'reject':'accept',ids:[k]});break;
  case 'retire':case 'correct':changeForm(act,k);break;
  case 'doChange':await preview({op:$('#replacement')?'correct':'retire',text:$('#replacement')?.value,reason:$('#why').value,ids:[k]});break;
  case 'apply':await commit();break;
  case 'import':importDialog(k);break;
  case 'readFiles':await readFiles(k);break;
  case 'archive':await preview({op:'archive'});break;
 }
}
async function run(task){
 if(working)return;
 working=true;
 const progress=setTimeout(()=>document.body.classList.add('busy'),220);
 try{await task()}catch(err){problem(err)}
 finally{working=false;clearTimeout(progress);document.body.classList.remove('busy')}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-act]');
 if(b&&!b.disabled)run(()=>click(b.dataset.act,b.dataset.id||''));
});
document.addEventListener('input',e=>{
 if(e.target.id==='search'){
  q=e.target.value;
  if(page==='cards')roster();else resetRows();
 }
});
document.addEventListener('change',e=>{
 const target=e.target;
 if(target.id==='at')run(async()=>{at=target.value;q=kind='';await load()});
 if(target.id==='filter'){filter=target.value;resetRows()}
 if(target.id==='bind-search'){
  bindSearch=target.value;$('#search').placeholder=bindPlaceholder();resetRows();
 }
 if(target.id==='target')$('#newbox').hidden=target.value!=='+';
 if(target.dataset.select){
   const scroll=$('#results').scrollTop;
   if(target.checked)selected.add(target.dataset.select);else selected.delete(target.dataset.select);
   results();$('#results').scrollTop=scroll;
 }
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape')app.classList.remove('menu');
 if(e.key==='/'&&!panel.open&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)){
  e.preventDefault();$('#search')?.focus();
 }
});
panel.addEventListener('cancel',e=>{if(working||!deskUI.discard())e.preventDefault();else confirmJob=null});
run(()=>load(true));
checkLauncher();
setInterval(checkLauncher,60000);
window.addEventListener('focus',checkLauncher);
