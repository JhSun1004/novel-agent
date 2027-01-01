'use strict';
const voiceUI=(()=>{
 const groups={voice:'叙述人称',syntax:'句式习惯',dialogue:'对话方式',detail:'感官描写',pace:'段落与节奏'};
 const cues={voice:'引号外人称代词较集中的一段',syntax:'含有较长句子的一段',dialogue:'引语字数较多的一段',detail:'感官词类别较多的一段',pace:'篇幅较长的一段'};
 const symbols={voice:'person',syntax:'quill',dialogue:'talk',detail:'spark',pace:'layers'};
 const unit=(n,u='')=>n==null?'—':n+u;
 const finalDocs=()=>data.chapters.filter(d=>d.kind==='final'&&d.size>0);
 const demo=()=>profile?.id==='example';
 const tag=p=>p.state==='ready'?label('可使用','ready'):p.state==='check'?label('需重新分析','check'):label('已归档');
 const toolbar=()=>btn('v-editions','定稿对照','','','docs')+btn('v-study','风格学习','','','layers')+btn('v-new','新建文风档案','','primary','add');
 let profile=null,key='',edit=null,clip='',lastReport=null;
 function options(s,prefix){
   if(!s.at||s.view!=='author'||(!s.style&&!data.voices.length))return '';
   const cards=data.voices.filter(p=>p.state==='ready'&&p.through<=chapters.get(s.at)?.pos);
   const invalid=s.style&&!cards.some(p=>p.id===s.style);
   return form('参考文风',`<select id="${prefix}-style">${opt('','不引用文风档案',s.style||'')}
     ${invalid?opt(s.style,'需重选文风档案',s.style):''}${cards.map(p=>opt(p.id,p.title,s.style)).join('')}</select>`)+
     (!cards.length?'<p class="tip">当前断点内暂无可用文风。</p>':'');
 }
 function hints(obj){
   if(!obj)return '';
   return '<div class="v-hints"><h3>本次参考文风</h3>'+entries(obj).map(([k,v])=>'<p><span>'+esc(k)+'</span>'+esc(Array.isArray(v)?v.join(' / '):v)+'</p>').join('')+'</div>';
 }
 function warnings(s){
   const messages=[];
   if(s.chars<200||s.sentences<8)messages.push('少于 200 字或 8 句，暂不判断整体文风偏差。');
   if(s.missing)messages.push('发现 '+s.missing+' 处未配对引号，建议核对引语标记。');
   return messages.map(m=>'<p class="warning">'+m+'</p>').join('');
 }
 function rating(check){
   if(check.level==='few')return label('样本少');
   if(check.level==='within')return label('区间内','ready');
   return label(check.level==='low'?'偏低':'偏高','check');
 }
 function reportBody(r,text){
   const lines=text.split('\n');
   const seen=new Set();
   const findings=r.checks.filter(c=>c.advice).map(c=>{
     const line=r.sites[c.key]||r.sites[c.group], example=line&&!seen.has(line)?lines[line-1]:'';
     const where=r.sites[c.key]?c.title.slice(0,2)+'的长句示例':cues[c.group];
     if(line)seen.add(line);
     return '<div class="v-finding"><b>'+esc(c.title)+' · '+(c.level==='low'?'偏低':'偏高')+'</b><p>'+esc(c.advice)+'</p>'+
       (example?'<small>供对照 · 第 '+line+' 行 · '+esc(where)+'</small><blockquote>'+esc(example.slice(0,190))+(example.length>190?'…':'')+'</blockquote>':'')+'</div>';
   }).join('');
   return warnings(r.summary)+prosePanel(r.prose)+`<div class="v-compare"><div><b>指标</b><b>样本区间</b><b>本稿</b><b>提示</b></div>
     ${r.checks.map(c=>`<div><span>${esc(c.title)}</span><span>${c.usable?c.range.join(' – ')+c.unit:'—'}</span><b>${unit(c.actual,c.unit)}</b>${rating(c)}</div>`).join('')}</div>
     ${findings}<p class="tip">参考区间依据这份档案的章间差异估算。场景不同，风格可以变化。举例只供定位，不代表该段写错。</p>`;
 }
 function feedback(r,text){
   if(!r)return '';
   const assessed=r.checks.filter(c=>c.level!=='few').length;
   const headline=assessed?(r.count?'有 '+r.count+' 项值得对照':'已比较 '+assessed+' 项，均在参考区间内'):'材料偏短，暂不判断偏差';
   return `<details class="v-feedback"><summary>${icon('quill',16)} 文风对照 · ${headline}</summary>${reportBody(r,text)}</details>`;
 }
 function rhythm(s){
   if(s.thirds.includes(null))return '<p class="tip">分段样本不足</p>';
   const y=s.thirds.map(v=>Math.round(67-47*v/Math.max(...s.thirds,1)));
   const d='M30 '+y[0]+' L130 '+y[1]+' L230 '+y[2];
   return `<svg role="img" aria-label="章首中尾句长中位数 ${s.thirds.join('、')} 字" viewBox="0 0 260 91">
     <defs><linearGradient id="cadence-fill" x2="0" y2="1"><stop stop-color="#9883da" stop-opacity=".33"/><stop offset="1" stop-color="#c5b6ff" stop-opacity="0"/></linearGradient></defs>
     <path d="M5 27H255M5 46H255M5 65H255" stroke="#dcd5ef" stroke-dasharray="3 4"/>
     <path d="${d} V71 H30Z" fill="url(#cadence-fill)"/><path d="${d}" stroke="#7155b9" stroke-width="2.5" fill="none" stroke-linejoin="round"/>
     ${y.map((v,i)=>`<circle cx="${30+i*100}" cy="${v}" r="4" fill="#fff" stroke="#7155b9" stroke-width="2.4"/>
     <text x="${30+i*100}" y="${v-8}" text-anchor="middle" fill="#624c99" font-size="12" font-weight="600">${s.thirds[i]}</text>
     <text x="${30+i*100}" y="86" text-anchor="middle" fill="#796f92" font-size="11">${['章首','章中','章末'][i]}</text>`).join('')}</svg>`;
 }
 function summary(s){
   const v=s.values;
   const personas=s.pronouns.map((n,i)=>['第一','第二','第三'][i]+'人称 '+n+' 次');
   const list=[
     ['voice',s.voice,personas.join('　')],
     ['syntax','句长中位数 '+unit(v.sentence,' 字'),'短句 '+unit(v.short,'%')+'　每百字 '+unit(v.comma,' 个逗号')],
     ['dialogue','引语占 '+unit(v.talk,'%'),'引语中位数 '+unit(v.turn,' 字')+'　纯引语 '+s.solo+' 段　夹叙 '+(s.quoted-s.solo)+' 段'],
     ['detail','感官词覆盖 '+unit(v.sense,'%'),entries(s.senses).map(([key,num])=>key+' '+num+' 段').join('　')],
     ['pace','段长中位数 '+unit(v.paragraph,' 字'),'单句成段 '+unit(v.single,'%')+'　共 '+s.paragraphs+' 段']
   ];
   return `<div class="v-lines">${list.map(([cat,title,detail])=>`<div class="v-item">
      <span class="v-icon v-${cat}">${icon(symbols[cat],19)}</span>
      <b>${groups[cat]}</b><span class="grow"><strong>${esc(title)}</strong><small>${esc(detail)}</small></span></div>`).join('')}</div>`;
 }
 function castLines(guide){
   return (guide.cast||[]).map(p=>[p.name,p.count+(guide.castUnit?' 次明确发言':' 段旧版引语'),p.length!=null?'长度中位数 '+p.length+' 字':'不足 3 次',
     p.questions!=null?'含问号 '+p.questions+'%':'',p.speech?'说话 · '+p.speech:'',p.action?'动作 · '+p.action:''].filter(Boolean).join('　'));
 }
 function behaviors(guide){
   return (guide.behavior||[]).map(p=>p.name+' · 在意 '+p.aim+'　遇到 '+p.when+'　倾向 '+p.choice+
    (p.action?'　「'+p.action+'」每稿至多 '+p.limit+' 次':''));
 }
 function castReport(guide){
   const rows=castLines(guide);
   const choices=behaviors(guide);
   const block=(title,lines,tip)=>lines.length?'<div class="v-cast"><h3>'+title+'</h3>'+lines.map(row=>'<p>'+esc(row)+'</p>').join('')+
    '<small>'+tip+'</small></div>':'';
   return block('人物口吻与动作',rows,guide.castUnit?'按明确发言标记合并同一次发言。满 3 次看长度，满 5 次看问号比例。':'旧版人物统计暂不用于比较或发送。编辑档案并重新分析即可更新。')+
    block('人物行为参考',choices,'只在触发情境成立时参考。上限不要求用满，也可以一次都不用。');
 }
 function method(){
   return `<details class="v-method"><summary>统计口径与局限</summary><p>字数按汉字、字母和数字计。每个非空行作为一段，句号、问号、叹号、省略号和段末分句，12 字及以下为短句。</p>
   <p>引语按成对的中文双引号和英文双引号统计，可选识别「」。人称只数引号外的代词。人称分布不足以判断叙述者身份或全知视角。</p>
   <p>感官词覆盖率指含词表命中项的叙述段占比。短语匹配存在遗漏和误判。节奏图按各章字数三等分，整段归入段落中点所在区间。</p></details>`;
 }
 async function refresh(){
   if(!(key==='example'&&data.demo)&&!data.voices.some(p=>p.id===key)){
     key=data.voices.find(p=>p.state==='ready')?.id||data.voices[0]?.id||(data.demo?'example':'');
   }
   profile=key?await api('voice-get',{id:key}):null;
 }
 function show(){
   const area=$('#screen');area.className='workspace v-area';
   if(!profile){
     area.innerHTML='<div class="chat-pane v-empty">'+empty('从几章有代表性的正文开始','可为不同叙述者或场景分别建档。正文留在本机，分析不需要模型。',
      finalDocs().length?btn('v-new','选择正文','','primary','add'):btn('nav','先导入正文','docs','primary','docs'))+'</div>';
     return;
   }
   const p=profile,s=p.summary,ready=p.state==='ready';
   const sampleList=p.samples.map((r,i)=>`<button class="v-source" data-act="v-source" data-id="${esc(r.id)}" ${ready?'':'disabled'}>
     <span>${String(i+1).padStart(2,'0')}</span><span class="grow"><b>${esc(!demo()&&chapters.has(r.id)?chap(r.id):r.title)}</b><small>${r.summary.chars} 字 · ${r.summary.sentences} 句 · 引语 ${unit(r.summary.values.talk,'%')}</small></span>
     ${p.changed.includes(r.id)?label('变化','check'):icon('arrow',15)}</button>`).join('');
   area.innerHTML=`<section class="chat-pane v-main">
    <div class="v-hero"><div class="grow"><div class="write-book">${icon('quill',17)}${demo()?'独立示例 · 不计入当前作品':'本机分析 · '+esc(data.book)}</div>
      <h2>${esc(p.title)}</h2><p>${p.samples.length} 章　·　${s.chars.toLocaleString()} 字　·　${s.sentences} 句　·　${s.turns} 段引语</p></div>
      <div class="v-chart"><small>各章前中后段 · 句长中位数（字）</small>${rhythm(s)}</div></div>
    ${!ready?'<p class="warning">'+(p.state==='check'?'样本有变化，已暂停引用。下方保留上次分析结果。':'此档案已归档。可重新选择样本并恢复。')+'</p>':''}
    ${warnings(s)}
    <div class="v-flex"><h3>五项文风特征</h3>${demo()?label('示例分析','person'):tag(p)}</div>${summary(s)}
    ${castReport(p.guide)}${method()}
    <div class="v-actions">${ready?btn('v-compare','对照候选稿','','','check'):''}
      ${!demo()&&ready?btn('v-write','按此文风试写','','primary','quill'):''}
      ${btn('v-export','导出报告','','plain','export')}</div></section>
    <section class="write-options v-side">
      <div><div class="settings-title">${icon('layers',17)}选择档案</div>
       <select id="v-switch" aria-label="选择文风档案">${data.voices.map(c=>opt(c.id,c.title+(c.state==='ready'?'':c.state==='archived'?'（归档）':'（需更新）'),key)).join('')}${data.demo?opt('example','夜班来信 · 离线示例',key):''}</select>
      </div>
      <div class="v-block"><div class="v-flex"><h3>样本章节</h3><small>${p.count} 章</small></div>
      <div class="v-sources">${sampleList}</div></div>
      <div class="v-block"><h3>试写参考</h3><div class="v-tags">${p.guide.groups.map(k=>label(groups[k],'person')).join('')}</div>
      <p class="raw">${esc(p.guide.note||'未填写作者备注')}</p></div>
      ${demo()?'<p class="tip">此处展示独立虚构样本的分析结果。新建自己的档案后，即可在作者视角使用。</p>':
      '<div class="v-actions">'+btn('v-edit',ready?'调整样本与备注':'重新分析','','','edit')+(p.archived?'':btn('v-archive','归档','','plain'))+'</div>'}
      <p class="write-hint">${icon('lock',15)}只在作者主动选择后附加统计和备注，文风档案不附样本原文。</p></section>`;
 }
 function openEdit(existing=false){
   const docs=finalDocs();
   if(!docs.length){modal('先准备样本','<p>只使用非空的正式章节。请先导入正文。</p>',btn('close','返回'));return}
   const p=existing?profile:null;
   edit={op:'voice-save',id:p?.id,rev:p?.rev,fields:{title:p?.title||'',ids:(p?p.samples:docs.slice(-5)).map(d=>d.id),
    cast:(p?.guide.cast||[]).map(row=>[row.name,row.speech,row.action].join('｜').replace(/｜+$/,'')).join('\n'),
    behavior:(p?.guide.behavior||[]).map(r=>[r.name,r.aim,r.when,r.choice,...(r.action?[r.action,r.limit]:[])].join('｜')).join('\n'),
    groups:p?.guide.groups||Object.keys(groups),corner:p?.guide.corner||false,note:p?.guide.note||''}};
   editDialog();
 }
 function editDialog(){
   const f=edit.fields, docs=finalDocs(), ids=new Set(f.ids);
   modal(edit.id?'更新文风档案':'新建文风档案',`
     ${form('档案名','<input id="v-title" maxlength="60" placeholder="例如，第一人称 · 日常委托" value="'+esc(f.title)+'">')}
     <div class="v-flex"><h3>正式章节</h3><small id="v-selected"></small></div>
     <div class="v-actions"><input class="grow" id="v-search" type="search" placeholder="搜索章名或章号">
       ${btn('v-select','选中筛选项')}${btn('v-clear','清空')}</div>
     <div id="v-pick" class="compact">${docs.map(d=>`<label><input type="checkbox" value="${esc(d.id)}" ${ids.has(d.id)?'checked':''}>第 ${chapters.get(d.id).num} 章 · ${esc(d.title)}<small>${d.size} 字符</small></label>`).join('')}</div>
     <p class="tip">建议选择视角、场景相近的几章。草稿和提纲不参与分析。选中较晚的章节会限制可使用的创作断点。</p>
     <label class="w-toggle"><input id="v-corner" type="checkbox" ${f.corner?'checked':''}>将「」内的内容也计作引语</label>
     <h3>用于试写和对照的维度</h3>
     <div class="v-tags">${entries(groups).map(([k,name])=>`<label><input type="checkbox" name="v-group" value="${k}" ${f.groups.includes(k)?'checked':''}>${name}</label>`).join('')}</div>
     ${form('人物口吻与动作 · 选填','<textarea class="editor" id="v-cast" maxlength="2400" placeholder="顾桥｜先问时间，很少解释｜犹豫时把表盘转向掌心">'+esc(f.cast)+'</textarea>')}
     <p class="tip">勾选「对话方式」，每行填一个称呼，最多 12 人。可只填称呼，或写成「称呼｜说话习惯｜动作习惯」。选用文风后，称呼、习惯与可用统计会发给模型。同名者请分开选样本。</p>
     ${form('人物行为参考 · 选填','<textarea class="editor" id="v-behavior" maxlength="3000" placeholder="顾桥｜不冤枉人｜对方说法有出入｜先核对时间再追问｜看表｜1">'+esc(f.behavior)+'</textarea>')}
     <p class="tip">每人一行，填「称呼｜在意的事｜触发情境｜应对选择」。可在末尾加「｜动作短语｜每稿上限」，上限 0 至 9。最多 12 人。行为参考随选定文风发送，只有明确称呼紧接动作的写法能在本机计数。</p>
     ${form('作者备注 · 随选定文风发给模型','<textarea class="editor" id="v-note" maxlength="800" placeholder="如，叙述保持第三人称，让动作承接人物的停顿。">'+esc(f.note)+'</textarea>')}`,
     btn('close','取消')+btn('v-analyze','分析并预览','','primary','quill'),true);
   recount();
 }
 function recount(){
   $('#v-selected').textContent='已选 '+panel.querySelectorAll('#v-pick input:checked').length+' 章';
 }
 function confirm(p){
   if(p.archived){
     modal('确认归档','<p>将暂停使用《'+esc(p.title)+'》。引用它的旧任务仍可查阅。</p>',btn('close','返回')+btn('apply','确认归档','','primary'));return;
   }
   modal('核对文风档案',`<h3>${esc(p.title)}</h3><p>样本共 ${p.samples.length} 章，${p.summary.chars} 字。保存后可在作者视角主动选择。</p>
      ${warnings(p.summary)}${summary(p.summary)}${castReport(p.guide)}
      <h3>用于试写和对照</h3><p>${p.guide.groups.map(k=>groups[k]).join('、')}</p><p class="raw">${esc(p.guide.note)}</p>
      <p class="tip">数据不足的指标不会用于引导模型或提示偏差。确认后只保存统计、样本引用和设置，不会改写正文。</p>`,
      btn('v-back','返回编辑')+btn('apply','确认保存','','primary','tick'),true);
 }
 function saved(p){key=p.id;clip='';lastReport=null}
 function compareDialog(){
   const drafts=data.chapters.filter(d=>d.kind==='draft');
   modal('对照候选稿',`<p>与《${esc(profile.title)}》对照。只在本机计算，不保存粘贴的内容。</p>
    ${drafts.length?form('从草稿夹填入','<select id="v-draft">'+opt('','粘贴或手动输入','')+drafts.map(d=>opt(d.id,d.title,null)).join('')+'</select>'):''}
    <textarea class="editor" aria-label="候选稿" id="v-input" maxlength="160000" placeholder="粘贴一段文字，建议至少 200 字、8 句。">${esc(clip)}</textarea>`,
    btn('close','关闭')+btn('v-check','检查文风','','primary','check'),true);
 }
 async function writer(body){
   if(body.length>24000)throw Error('创作要求超过 24000 字符。请缩短片段后再试。');
   closePanel();writingUI.composeWith(key,body);await go('writer');
 }
 function download(){
   const p=profile,s=p.summary;
   const lines=[p.title+' · 文风分析',p.samples.length+' 章，'+s.chars+' 字，'+s.sentences+' 句。',s.voice,
    '前中后段句长中位数　'+s.thirds.map(n=>unit(n,' 字')).join(' / '),
    ...castLines(p.guide),...behaviors(p.guide),
    ...p.guide.metrics.map(m=>m.title+'　'+unit(m.value,m.unit)+(m.usable?'　参考 '+m.range.join('–')+m.unit:'　样本不足')),
    '作者备注　'+p.guide.note,'样本章节',...p.samples.map(r=>r.title+'　'+r.summary.chars+' 字'),
    '人称与感官为词语统计。区间仅供参考，不能衡量文稿质量。'];
   const a=document.createElement('a');a.download='文风档案.txt';
   a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 }
 async function act(action,id){
   if(action.startsWith('v-study'))return studyUI.act(action,id);
   if(action.startsWith('v-editions'))return editionUI.act(action,id);
   switch(action){
    case 'v-new':openEdit();break;
    case 'v-edit':openEdit(true);break;
    case 'v-back':confirmJob=null;editDialog();break;
    case 'v-clear':case 'v-select':
      for(const el of panel.querySelectorAll('#v-pick input')){
        if(action==='v-clear'||!el.parentElement.hidden)el.checked=action==='v-select';
      }
      recount();break;
    case 'v-analyze':{
      const checked=sel=>[...panel.querySelectorAll(sel+':checked')].map(el=>el.value);
      edit.fields={ids:checked('#v-pick input'),groups:checked('[name=v-group]'),title:$('#v-title').value,
        note:$('#v-note').value,cast:$('#v-cast').value,behavior:$('#v-behavior').value,corner:$('#v-corner').checked};
      await preview(edit);break;
    }
    case 'v-archive':await preview({op:'voice-archive',id:key,rev:profile.rev});break;
    case 'v-source':{
      const result=await api('voice-source',{id:key,chapter:id});
      const sample=profile.samples.find(r=>r.id===id);
      modal(result.title,summary(sample.summary)+warnings(sample.summary)+'<h3>回看样本</h3>'+
       result.examples.map(r=>'<p>'+cues[r.group]+' · 第 '+r.line+' 行</p><blockquote class="raw">'+esc(r.text)+(r.truncated?'…':'')+'</blockquote>').join(''),
       btn('close','关闭'),true);break;
    }
    case 'v-compare':compareDialog();break;
    case 'v-check':{
      clip=$('#v-input').value;
      lastReport=await api('voice-compare',{id:key,text:clip});
      modal('文风对照结果',reportBody(lastReport,clip),btn('v-compare','返回修改')+
       (demo()?'':btn('v-polish','带入润色建议','','primary','quill'))+btn('close','关闭'),true);
      break;
    }
    case 'v-polish':{
      const advice=lastReport.checks.filter(c=>c.advice).map(c=>c.title+'　'+c.advice);
      for(const f of lastReport.prose?.findings||[])advice.push('第 '+f.line+' 行 · '+f.title+'　'+f.fix);
      await writer(['请参考所选文风润色下列候选稿。保留剧情、人物关系和知情范围。仅在合适处调整，输出一版候选正文。',
       ...advice,'','候选稿',clip].join('\n'));break;
    }
    case 'v-write':await writer('请按照这份文风档案试写一个场景。保留人物已有的称谓和知情范围。');break;
    case 'v-export':download();break;
   }
 }
 document.addEventListener('input',e=>{
   if(e.target.id==='v-search'){
     const needle=e.target.value.trim().toLowerCase();
     for(const el of panel.querySelectorAll('#v-pick label'))el.hidden=!el.textContent.toLowerCase().includes(needle);
   }
 });
 document.addEventListener('change',e=>{
   const el=e.target;
   if(el.id==='v-switch')run(async()=>{key=el.value;clip='';lastReport=null;await refresh();show()});
   if(el.id==='v-draft'&&el.value)run(async()=>{
     const draft=await api('write-snippet',{id:el.value});
     if(panel.open&&$('#v-input')&&$('#v-draft')?.value===el.value)$('#v-input').value=draft.body;
   });
   if(el.closest('#v-pick'))recount();
 });
 return {toolbar,refresh,show,confirm,saved,act,options,hints,feedback};
})();
