'use strict';
const creatorUI=(()=>{
 const names={plan:'剧情方案',outline:'场景细纲',draft:'正文试写',audit:'连续性复核',revise:'候选修订',recheck:'修订复核'};
 const hints={plan:'选择走向与代价',outline:'安排场景与转折',draft:'写成候选正文',audit:'核对前提与引文',revise:'最小修补',recheck:'复查修订稿'};
 const prompts=[
  ['让线索推进一步','让主人公主动验证一条线索。行动带来新的代价，最后留一个可以追查的具体问题。暂时保留真相。'],
  ['写一场试探','写一场双方目标不同的对话。让一个人借日常动作试探对方，另一个人有意回避。结束时让读者发现一处破绽。'],
  ['接续章末','接续所选章末，保持叙述视角。先让角色做一个具体选择，用这个选择的后果推动下一场。']
 ];
 const badge=()=>'<span class="modelicon">'+icon('compass',21)+'</span>';
 const types={ruling:'作者裁定',excerpt:'章末原文'};
 let task=null,setup=null,info,proposal,active=-1,incoming=null,cutoff='';
 function defaults(){
   return {at:cutoff||data.chapters.filter(c=>c.kind==='final').at(-1)?.id||null,view:'author',focus:'',excerpt:false,plans:false,goal:'',stop:'audit',repair:false,loop:false,polish:false,castRules:'',initial:''};
 }
 function enter(at){if(at)cutoff=at}
 function fromWriter(scope,goal){incoming={...scope,goal}}
 async function refresh(){
   info=await api('agent-list');
   if(incoming||cutoff||!setup){
     task=null;setup={...defaults(),...incoming};incoming=null;cutoff='';
   }else if(task){
     task=await api('agent-get',{id:task.id});
     active=Math.min(active,task.steps.length-1);
   }
 }
 const toolbar=()=>btn('c-history','任务记录','','','clock')+btn('c-new','新任务','','primary','add');
 function model(){
   const cfg=info.profile;
   return `<div class="modelbar">${badge()}<div class="grow"><span class="modelname">${info.routed?'按任务自动选模':esc(cfg.model||'尚未配置模型')}</span><small>${info.routed?'预览时逐步核对':modelTarget(cfg)}</small></div>${btn('c-settings','设置','','plain')}</div>`;
 }
 function options(){
   const s=setup,selected=s.at!==null;
   const all=orderedCards().filter(([,c])=>writingUI.available(c,s.at));
   return `<section class="write-options creator-options">${model()}<div>
    <div class="settings-title">${icon('layers',16)}检索范围</div>
    ${s.workRev?'<p class="tip">附带工作稿 · 版本 '+s.workRev+'　'+btn('c-detach','移除工作稿','','plain')+'</p>':''}
    ${form('章节断点','<select id="c-at">'+opt('','不引用档案',s.at||'')+data.chapters.filter(c=>c.kind==='final').map(c=>opt(c.id,'第 '+chapters.get(c.id).num+' 章　'+c.title,s.at)).join('')+'</select>')}
    ${selected?form('创作视角','<select id="c-view">'+writingUI.viewOptions(s,false)+'</select>'):''}
    ${selected&&s.view==='author'?form('聚焦实体','<select id="c-focus">'+opt('','根据目标自动检索',s.focus)+all.map(([k,c])=>opt(k,cardName(c)+' · '+k.slice(-4),s.focus)).join('')+'</select>')+
     '<label class="w-toggle"><input type="checkbox" id="c-excerpt" '+(s.excerpt?'checked':'')+'>附上本章末尾原文</label>'+
     (!s.focus?'<label class="w-toggle"><input type="checkbox" id="c-recall" '+(s.recall?'checked':'')+'>检索前文时间与线索</label><p class="tip">随每步发送截至断点的正文片段，最多 14 条。可在预览中查看。</p>':'')+
     (s.recall&&!s.focus?'<label class="w-toggle"><input type="checkbox" id="c-cognition" '+(s.cognition?'checked':'')+'>追踪人物判断与行动</label><p class="tip">每步另附最多 8 条前文原句，核对人物之前相信、怀疑或排除过什么。</p>':'')+
     '<label class="w-toggle"><input type="checkbox" id="c-plans" '+(s.plans?'checked':'')+'>包含已采纳提案</label>':''}
     ${s.view==='author'&&(selected||!data.chapters.some(c=>c.kind==='final'))?planningUI.options(s,'c'):''}
     ${voiceUI.options(s,'c')}
    </div><div class="materials"><div class="settings-title">${icon('flag',16)}运行到</div>
    <label class="c-choice"><input type="radio" name="stop" value="outline" ${s.stop==='outline'?'checked':''}><span>场景细纲<small>最多 2 次生成</small></span></label>
    <label class="c-choice"><input type="radio" name="stop" value="audit" ${s.stop==='audit'?'checked':''}><span>试写与复核<small>基础流程最多 4 次生成</small></span></label>
    ${s.stop==='audit'&&s.view==='author'?`<label class="w-toggle"><input type="checkbox" id="c-loop" ${s.loop?'checked':''}>创作闭环 · 局部修订一次</label>
      <p class="tip">可直接粘贴原稿。先核对人物与篇幅，再按引文修改并复核，保留两版。</p>`:''}
    ${s.loop?`<label class="w-toggle"><input type="checkbox" id="c-polish" ${s.polish?'checked':''}>允许按文学建议修改原句</label>
      <p class="tip">默认只展示文学建议。勾选后也只允许修改经定位的引文。</p>`:s.stop==='audit'?'<label class="w-toggle"><input type="checkbox" id="c-repair" '+(s.repair?'checked':'')+'>冲突时修订并复核一次</label><p class="tip">仅在报告引用了稿中原句和有效依据时追加 2 次生成，保留原稿。</p>':''}</div>
    <p class="write-hint">${icon('lock',14)}<span>每步单独保存，正文和档案事实保持原样。可随时暂停。</span></p></section>`;
 }
 function route(stages,done=0,live=false){
   return '<div class="c-path">'+stages.map((n,i)=>`<div class="c-node ${i<done?'ok':live&&i===done?'now':''}">
     <b>${i<done?icon('tick',15):'0'+(i+1)}</b><div><strong>${names[n]}</strong><small>${hints[n]}</small></div></div>`).join('')+'</div>';
 }
 function sequence(){
   const pasted=setup.loop&&setup.initial.length>0, end=setup.stop==='outline'?2:setup.loop?6:4;
   const path=Object.keys(names).slice(pasted?3:0,end);
   return `<div class="c-title"><h3>执行顺序</h3>${label('最多 '+(path.length+(setup.repair?2:0))+' 次生成','person')}</div>
    ${route(path)}${setup.loop?'<p class="tip">没有可执行目标时，初审后停止。未改动则跳过复核。</p>':''}
    ${info.runs.some(r=>r.id==='wooden-box')?btn('c-example','查看离线示例','','plain','book'):''}`;
 }
 function create(){
   return `<section class="chat-pane c-form"><div class="write-hero c-hero">${crane}
    <div class="write-book">${icon('book',16)}${esc(data.book||'自由创作')}</div>
    <h2>这一章，要发生什么？</h2><p>给出目标和不能改变的条件。Agent 会先检索档案，再沿着你的要求推进到指定阶段。</p></div>
    <div class="c-title"><h3>创作目标</h3><small id="c-size">${setup.goal.length} / 4000</small></div>
    <textarea class="editor" id="c-goal" aria-label="创作目标" maxlength="4000" placeholder="写下人物、困境、想保留的悬念和篇幅。例如，让两人争夺同一条线索，结尾停在其中一人认出笔迹的瞬间。">${esc(setup.goal)}</textarea>
    <div class="c-samples"><small>从这里开始</small>${prompts.map(([t],i)=>btn('c-sample',t,i)).join('')}</div>
    ${setup.loop?`<div class="c-title"><h3>本章人物约束</h3><small>可选 · 每行一人</small></div>
    <p class="tip">称呼｜身份｜知情边界｜行动条件｜禁用称呼（可省略）。目标中用“正文 800 至 1200 字”指定篇幅。</p>
    <textarea class="editor" id="c-rules" aria-label="人物约束" maxlength="3000" placeholder="林牧｜值班员｜只有他看了背面的柜号｜翻单后才能读出号码｜林木">${esc(setup.castRules)}</textarea>
    ${setup.workRev?'':`<div class="c-title"><h3>已有原稿</h3><small>留空则从方案开始</small></div>
    <textarea class="editor" id="c-initial" aria-label="已有原稿" maxlength="24000" placeholder="粘贴正文后直接从初审开始。原稿和修改会保存在任务里。">${esc(setup.initial)}</textarea>`}`:''}
    <div id="c-sequence">${sequence()}</div>
    <div class="c-bottom"><span class="grow">${icon('search',16)}${info.profile.model?'先核对引用材料，再决定运行方式。':'未配置模型，可预览材料或手动录入各步结果。'}</span>${btn('c-preview','检索并预览','','primary','compass')}</div></section>${options()}`;
 }
 const viewName=j=>j.view==='author'?'作者':j.view.replace(/^character:/,'人物 · ');
 function range(j){
   return esc((j.spec.at?chap(j.spec.at):'自由创作')+' · '+viewName(j)+(j.spec.focus?' · '+titleOf(j.spec.focus):''));
 }
 function evidence(j,filter=null){
   const fragment=j.evidence.map((r,i)=>filter&&!filter.includes(r.ref)?'':`<div class="c-ref">
    <div class="meta">${label(r.ref,'person')}<small>${esc(layers[r.layer]||types[r.layer])} · ${esc(j.reasons[i])}</small>
    ${r.id&&!j.stale&&note(r.id)?btn('c-source','原文',r.id,'plain'):''}</div>
    <div class="raw">${esc(r.text??r.ruling)}</div>
    ${r.reason?'<small>'+esc(r.reason)+'</small>':''}
    ${r.doc?'<small>'+esc(r.doc && !j.stale?chap(r.doc):r.doc)+' · 第 '+r.line+' 行</small>':''}
    </div>`).join('');
   return fragment||(j.narrativeMemory?.entries?.length?'':'<p class="tip">未附档案，只核对作者目标与候选内容。</p>');
 }
 function claim(r){
   const who=r.speaker||(r.mentioned?.length?'同段提及 '+r.mentioned.join('、'):'归属待核');
   return `<p class="raw"><b>${esc(r.title||'本稿')} · 第 ${r.line} 行 · ${esc(r.state)}</b>
    <small>${esc([r.context,who].filter(Boolean).join(' · '))}</small><br>${esc(r.quote)}</p>`;
 }
 function beliefs(j){
   const m=j.cognitiveMemory;
   if(!m)return '';
   return `<details class="c-beliefs"><summary>人物认知 · 附带 ${m.entries.length} 条原句</summary>
    <p class="tip">同段出现的名字只供定位。人物的推测和转述均需结合上下文核对。</p>
    <div class="compact">${m.entries.map(claim).join('')}</div></details>`;
 }
 function shifts(r){
   if(!r)return '';
   const pairs=[...r.changes,...r.actions];
   const prerequisites=r.prerequisites||[], chains=r.chains||[];
   const count=pairs.length+prerequisites.filter(p=>p.state==='待核').length;
   if(!pairs.length&&!r.claims.length&&!prerequisites.length&&!chains.length)return '';
   return `<details class="handoff c-shifts" ${count?'open':''}><summary>判断与行动 · ${count} 处待对读 · ${chains.length} 组行动过程</summary>
     ${prerequisites.map(p=>`<section class="c-ref"><strong>${esc(p.topic)} · 前提${esc(p.state)}</strong>
       ${p.before?claim(p.before):'<p>本稿与所附前文中未定位到前提。</p>'}${claim(p.after)}<p>${esc(p.reason)}</p></section>`).join('')}
     ${chains.map(p=>`<section class="c-ref"><strong>${esc(p.topic)} · 行动过程</strong>${claim(p.before)}${claim(p.during)}${claim(p.after)}</section>`).join('')}
     ${pairs.map(p=>`<section class="c-ref"><strong>${esc(p.topic)} · ${esc(p.reason)}</strong>${claim(p.before)}${claim(p.after)}</section>`).join('')}
     ${r.claims.length?`<details><summary>本稿识别片段 · ${r.claims.length} 条</summary>${r.claims.map(claim).join('')}</details>`:''}
     <small>对读只提供核对线索，不会自动改稿。</small></details>`;
 }
 function readings(r){
   if(!r)return '';
   return `<details class="c-events" ${r.disputed?'open':''}><summary>事件核对 · ${r.supplied?'定位 '+r.events.length+' 条':'本轮未附结构化事件'}</summary>
     ${r.events.map(e=>`<p><b>第 ${e.line} 行 · ${esc([e.actor||'主体待核',e.action,e.object].join(' · '))}</b><br>${esc(e.quote)}<br>
     审稿判断　${esc(e.state)}　程序识别　${esc(e.local)}${e.note?'<br>'+esc(e.note):''}</p>`).join('')}
     <small>${r.excluded?'有 '+r.excluded+' 条无效事件，已隔离。':''}只有能定位的事件参与对读。事件本身不授予修改权限。</small></details>`;
 }
 function recall(j){
   const m=j.narrativeMemory;
   if(!m)return '';
   return beliefs(j)+`<details class="c-recall" open><summary>前文检索 · ${m.chapters} 章中选出 ${m.entries.length} 条</summary>
     <p class="tip">按原文顺序排列。时间和状态由程序识别，核对时请以原句为准。</p>
     <div class="compact">${m.entries.map(r=>`<div class="c-ref">
       <div class="meta">${label(esc(r.kind),'person')}<small>${esc(r.title)} · 第 ${r.line} 行 · ${esc(r.reason)}</small></div>
       <strong>${esc([r.name,r.value,r.action,r.context].filter(Boolean).join(' · '))}</strong>
       <div class="raw">${esc(r.quote)}</div>
       ${r.offer?`<small>前置动作 · 第 ${r.offerLine} 行 · ${esc(r.offer)}</small>`:''}</div>`).join('')}</div></details>`;
 }
 function preflight(j){
   const p=j.preflight;
   if(!p)return '';
   const length=j.lengths.draft, draft=j.steps.find(s=>s.stage==='draft')?.output;
   const wrong=Object.keys(p.avoid).filter(w=>draft?.includes(w));
   const outside=p.bounds&&(length<p.bounds[0]||length>p.bounds[1]);
   const details=p.rules.slice(1).map(c=>`<p><b>${c.id}　${esc(c.title)}</b> · ${esc(c.role||'身份未填')}<br>
    知情　${esc(c.knowledge||'未指定')}<br>行动　${esc(c.trigger||'未指定')}${c.avoid?'<br>禁用　'+esc(c.avoid):''}</p>`).join('');
   return `<details class="c-loop" open><summary>创作前核对 · ${p.rules.length-1} 人</summary>
    <p>${p.bounds?'正文 '+p.bounds.join(' 至 ')+' 字符':'未识别明确篇幅区间'} · ${p.polish?'可局部修改已定位的文学建议和重复表述':'重复表述和文学建议仅供阅读'}</p>
    ${p.objectRule?`<p>${esc(p.objectRule.name)} · 只改变一次状态${p.objectRule.standalone?'，关键动作独立成句':''}</p>`:''}
    ${draft?`<p class="${outside||wrong.length?'warning':'tip'}">原稿 ${length} 字符${outside?'，篇幅超出范围':''}${wrong.length?'，发现禁用称呼「'+esc(wrong.join('」「'))+'」':''}。本轮最多改动 ${j.loopReport.limit} 字符。</p>`:''}
    ${details||'<p>未单列人物约束，按目标与材料审读。</p>'}
    ${p.behavior.length?'<p>行为档案　'+esc(p.behavior.join('、'))+'</p>':''}
    ${p.knowledge.length?'<p>知情材料　'+esc(p.knowledge.join('、'))+'</p>':''}
    <small>本次人物约束随任务发送，不写入事实档案。</small></details>`;
 }
 function findings(report){
   if(!report.checks)return '';
   const states={ok:'符合',issue:'有问题',uncertain:'不确定',unverified:'未核实',missing:'未提交',excluded:'引文无效',insufficient:'依据不足',located:'已定位'};
   const rows=[...report.checks,...report.readings].map(r=>`<p><b>${esc(r.id||'')} ${esc(r.title)}</b> · ${states[r.state]}
    ${r.before?'<br>第 '+r.beforeLine+' 行「'+esc(r.before)+'」':''}${r.quote?'<br>第 '+r.line+' 行「'+esc(r.quote)+'」':''}
    ${r.reason||r.error?'<br>'+esc(r.reason||r.error):''}${r.fix?'<br>建议　'+esc(r.fix):''}</p>`).join('');
   return `<details class="c-loop" open><summary>目标、人物与文学语义</summary>${rows}</details>
    ${report.targets?.length?`<details open class="c-loop"><summary>允许修改 · ${report.targets.length} 项</summary>
     ${report.targets.map(t=>`<p><b>${t.id}　${esc(t.title)}</b>${t.line?' · 第 '+t.line+' 行「'+esc(t.quote)+'」':''}<br>${esc(t.reason)}　${esc(t.fix)}</p>`).join('')}</details>`:''}`;
 }
 function decisionPanel(r){
   if(!r.levels)return '';
   const lanes=[['block','阻断项'],['review','待核疑点'],['literary','文学建议']];
   return `<div class="c-lanes">${lanes.map(([id,label])=>{
     const items=r.levels[id];
     return items.length?`<details class="lane-${id}" ${id==='block'?'open':''}><summary>${label} · ${items.length}</summary>${items.map(t=>`<p>${esc(t)}</p>`).join('')}</details>`:'';
   }).join('')}</div>${r.naturalNotes?.length?`<details open><summary>表达对照 · ${r.naturalNotes.length} 处</summary>
    ${r.naturalNotes.map(n=>`<p><b>${esc(n.title)}</b>${n.added?' · 修改后新增':''}<br>第 ${n.firstLine} 行「${esc(n.firstQuote)}」 → 第 ${n.line} 行「${esc(n.quote)}」<br>${esc(n.fix)}${n.shorter?'<br>叙述试读　'+esc(n.shorter):''}</p>`).join('')}</details>`:''}`;
 }
 function comparison(j,s){
   const r=j.loopReport;
   if(!r)return '';
   if(s.stage==='audit'&&j.steps.some(k=>k.stage==='recheck'))return rulingPanel(r.initialRuling)+readings(r.initialEvents);
   const versions=j.steps.map((s,i)=>['draft','revise'].includes(s.stage)&&!s.skipped?
     btn('c-stage',(s.stage==='draft'?'查看原稿':'查看修订稿')+' · '+j.lengths[s.stage]+' 字符',i,'plain'):'').join('');
   return `<div class="c-loop c-comparison"><strong>${esc(r.verdict)}</strong>
     ${repairPanel(r)}
     ${(r.localRetry||[]).map(t=>`<p class="tip">第 ${esc(String(t.line))} 行按已授权的关联原句匹配 ${esc(t.source)} → ${esc(t.target)}。整批已通过本地校验，无额外请求。</p>`).join('')}
     ${r.excludedSites?`<p class="warning">${esc(String(r.excludedSites))} 处关联建议未能定位，未授权修改。</p>`:''}
     ${decisionPanel(r)}
     ${readings(r.eventReview)}
     ${rulingPanel(r.ruling,r.quality)}
     ${r.objectTrace?`<details open><summary>${esc(r.objectTrace.name)} · ${r.objectTrace.valid?'状态变化已定位':'状态变化待核'}（${r.objectTrace.changes.length} 次）</summary>${r.objectTrace.changes.map(t=>`<p>第 ${t.line} 行 · ${esc(t.text)}<br>${esc(t.value)} · ${t.standalone?'独立成句':'复合句'}</p>`).join('')}</details>`:''}
     <div class="reply-ops">${versions}</div>
     ${r.changes.length?`<details open><summary>逐行对照 · ${r.changes.length} 行${r.cost!=null?' · 改动量 '+r.cost+' / '+r.limit:' · 作者分支'}</summary>
     ${r.changes.map(d=>`<p>第 ${d.line} 行</p><div class="c-old">原　${esc(d.before)}</div><div class="c-new">改　${esc(d.after)}</div>`).join('')}
     <small>切换到想保留的版本，再选择“带回工作稿”或“另存到草稿夹”。</small></details>`:''}
     ${r.outcomes.map(o=>`<p><b>${o.id}　${esc(o.title)}</b> · ${o.resolved?'已核对':'待核'}<br>${esc(o.reason)}</p>`).join('')}
     ${!r.levels&&r.flags.length?`<details open><summary>待作者判断 · ${r.flags.length} 项</summary>${r.flags.map(f=>'<p>'+esc(f)+'</p>').join('')}</details>`:''}
    </div>`;
 }
 function audit(report,j){
   return `<div class="c-audit">${excludedNotice(report.excluded)}<p>${esc(report.summary)}</p>${report.issues.map(item=>`<section class="c-finding">${label(item.kind==='conflict'?'模型标记冲突':'疑点待核','check')}
     ${item.citation?.priorQuote?`<small>前章原句 · ${esc(item.citation.priorRefs.join('、'))}</small><blockquote class="raw">${esc(item.citation.priorQuote)}</blockquote><small>本章原句</small>`:''}
     <blockquote class="raw">${esc(item.quote)}</blockquote><p>${esc(item.reason)}</p><p><strong>建议　</strong>${esc(item.fix)}</p>
     ${item.evidence.length?'<details><summary>核对材料 '+esc(item.evidence.join(' · '))+'</summary>'+evidence(j,item.evidence)+'</details>':''}</section>`).join('')}
     ${findings(report)}<small>程序已检查引用编号和引文字面匹配。是否构成矛盾仍需作者判断。</small></div>`;
 }
 function output(s){
   const isText=typeof s.output==='string';
   const stage=({audit:'draft',recheck:'revise'})[s.stage]||s.stage;
   const hints=task.continuityChecks?.[stage]?.issues||[];
   const size=task.lengths?.[stage],range=['draft','revise'].includes(stage)?task.draftRange:null;
   const limit=task.stageLimits?.[stage];
   const outside=range&&(size<range[0]||size>range[1]);
   const count=size?'<p class="'+(outside||size>limit?'warning':'tip')+'">'+names[stage]+'实测 '+size+' 字符（含标点，不含空白）'+(limit?'，上限 '+limit+' 字。':'')+
      (range?'。识别到的篇幅要求为 '+range.join(' 至 ')+' 字。':'')+(outside?'当前篇幅超出范围，请核对。':'')+'</p>':'';
   return `<div class="c-title"><h2>${names[s.stage]}</h2>${label(s.sample?'预设示例 · 未调用模型':s.model||'作者录入','person')}</div>
    ${count}
    ${hints.length?`<details open class="warning handoff"><summary>离线衔接待核 · ${names[stage]} ${hints.length} 处</summary>${hints.map(h=>`<p><b>第 ${h.line} 行 · ${esc(h.title)}</b><br>「${esc(h.quote)}」<br>${esc(h.reason)} ${esc(h.fix)}</p>`).join('')}<small>仅供核对，不触发自动修订。</small></details>`:''}
    ${s.checked?'<p class="tip">本次复核收到 '+s.checked.map(k=>names[k]+' '+task.lengths[k]+' 字符').join(' · ')+'</p>':''}
    ${s.refs?.length?'<p class="tip">模型引用 '+esc(s.refs.join(' · '))+'</p>':''}
    ${s.proposals?.length?`<details class="warning c-proposals"><summary>待定设定 · ${s.proposals.length} 条，未传给后续步骤</summary><ul>${s.proposals.map(t=>'<li>'+esc(t)+'</li>').join('')}</ul><small>如需采用，请核对后编辑本步并保存新分支。</small></details>`:''}
    ${isText?'<div class="answer-body">'+esc(s.output)+'</div>':audit(s.output,task)}
    ${narrativePanel(task.narrativeReports?.[stage])}
    ${shifts(task.cognitiveReports?.[stage])}
    ${voiceUI.feedback(task.styleReports?.[s.stage],s.output)}
    ${prosePanel(task.proseReports?.[stage])}
    <div class="reply-ops">${btn('c-copy','复制','','plain','docs')}
    ${['draft','revise'].includes(s.stage)&&task.view==='author'&&!task.stale?btn('c-judge','自主审稿','','plain','proof')+btn('c-desk','带回工作稿','','plain','home'):''}
    ${isText&&!task.stale?btn('c-edit','编辑为新分支','','plain','tree'):''}
    ${isText?btn('c-keep','另存到草稿夹','','plain','edit'):''}
    ${isText&&!task.stale&&task.view==='author'?btn('c-pin','提炼为记忆','','plain','layers'):''}</div>`;
 }
 function narrativePanel(report){
   if(!report||(!report.thread&&!report.clocks.length))return '';
   const t=report.thread;
   const quote=r=>`<p class="raw"><b>第 ${r.line} 行 · ${esc(r.action)}${r.context?' · '+esc(r.context):''}</b><br>${esc(r.quote)}</p>`;
   return `<details class="handoff c-timeline"><summary>对读前文与当前稿 · 时间和线索</summary>
     ${t?`<p>“${esc(t.marker)}” · ${esc(t.status)}</p>
      <small>前文　${t.prior.map(p=>esc(task.stale?p.doc:chap(p.doc))+' 第 '+p.line+' 行').join('、')}</small>
      ${t.matches.map(quote).join('')}`:''}
     ${report.clocks.map(quote).join('')}
     <small>相邻段落供对读，因果关系和跨日情况需要结合上下文确认。</small></details>`;
 }
 function result(){
   const j=task,s=j.steps[active],done=!j.remaining.length;
   const last=j.steps.at(-1)?.output,check=j.continuityChecks?.[({audit:'draft',recheck:'revise'})[s?.stage]||s?.stage];
   const current=j.continuityChecks?.revise||j.continuityChecks?.draft||j.continuityChecks?.outline;
   const issues=(last?.issues?.length||0)+(last?.excluded?.length||0)+(current?.issues?.length||0);
   const pending=j.steps.some(s=>s.proposals?.length);
   const state=j.stale?'依据已变化':j.loopReport?.verdict||(!done?'等待继续':issues?issues+' 处待核':pending?'有待定设定':'已完成');
   const choices=j.path.map((key,i)=>`<button class="${i===active?'chosen':''}" data-act="c-stage" data-id="${i}" ${i<j.steps.length?'':'disabled'}>${i<j.steps.length?icon('tick',15):'0'+(i+1)} ${names[key]}</button>`).join('');
   return `<section class="chat-pane"><div class="c-goal">
     <div class="meta">${label(state,j.stale||issues||pending?'check':done?'ready':'person')}<span>${range(j)}</span>
     ${j.parent?btn('c-open','查看原任务',j.parent,'plain','tree'):''}</div>
     <details><summary>${esc(j.spec.goal.slice(0,84))}${j.spec.goal.length>84?'…':''}</summary><p class="raw">${esc(j.spec.goal)}</p></details>
    </div><div class="tabs mode-tabs c-tabs">${choices}</div>
    <div class="conversation">${['audit','recheck'].includes(s?.stage)||s?.skipped?comparison(j,s):s?.stage==='revise'?repairPanel(j.loopReport):''}${s?output(s):empty('已保存创作目标','可以继续生成，或在预览中录入本步结果。')}</div>
    <div class="c-bottom"><span class="grow">${j.stale?'旧任务仅供回看，请重新检索。':done?'各步结果仅作为候选，尚未写入正文。':'下一步 · '+names[j.remaining[0]]+'　最多剩余 '+j.budget+' 次'}</span>
    ${btn('c-download','导出任务','','','export')}${j.retryCitations?btn('c-recheck','仅重新复核','','','refresh'):''}${!done&&!j.stale?btn('c-preview','继续任务','','primary','arrow'):btn('c-reuse','复用目标','','primary','refresh')}</div>
    </section><section class="write-options">${model()}<div><div class="material-title"><strong>任务依据</strong>${label(j.used+' / '+j.total+' 条','person')}</div>
    <p class="tip">引用编号仅在当前任务中有效</p>${preflight(j)}${handoff(j.continuity,check)}${pending?'<p class="warning">方案或细纲中有待定设定。请切回对应步骤查看，未传入后续创作。</p>':''}${voiceUI.hints(j.styleHints)}${planningUI.memory(j.memory)}${recall(j)}${evidence(j)}</div></section>`;
 }
 function show(){
   const area=$('#screen');area.className='workspace write-area c-area';
   area.innerHTML=task?result():create();
 }
 async function history(){
   info=await api('agent-list');
   const rows=info.runs.map(t=>`<button class="thread" data-act="c-open" data-id="${esc(t.id)}"><div class="grow"><strong>${esc(t.title)}</strong><small>任务 ${esc(t.id.slice(-6))} · ${t.progress} / ${t.total} 步${t.progress===t.total?' · 已完成':''}</small></div>${icon('arrow')}</button>`).join('');
   modal('任务记录',rows||empty('还没有任务','运行或保存任务后，可从这里继续。'),btn('close','关闭'));
 }
 function display(j){task=j;active=j.steps.length-1;closePanel();show()}
 async function open(id){display(await api('agent-get',{id}))}
 async function source(id){
   const src=await api('source',{id}),n=note(id);
   const lines=src.lines.map((line,i)=>'<div><small>'+(src.start+i)+'</small><span>'+(src.start+i===n.line?highlight(line,n.quote):esc(line))+'</span></div>').join('');
   if(panel.open){
     const ref=[...panel.querySelectorAll('[data-act=c-source]')].find(b=>b.dataset.id===id).closest('.c-ref');
     ref.querySelector('.excerpt')?.remove();ref.insertAdjacentHTML('beforeend','<div class="excerpt">'+lines+'</div>');
   }else modal('核对原文','<p>'+esc(chap(n.doc))+'</p><div class="excerpt">'+lines+'</div>',btn('close','返回'));
 }
 async function preview(retryCitations=false){
   const request=task?{id:task.id,count:task.steps.length,retryCitations}:setup.loop?setup:{...setup,initial:'',castRules:'',polish:false};
   proposal=await api('agent-preview',request);
   const {config,job:j,messages,instructions}=proposal;
   const next=names[j.remaining[0]];
   modal('核对创作任务',`<div class="meta">${label(next,'person')}${range(j)}</div>
    <blockquote class="raw">${esc(j.spec.goal)}</blockquote>
    ${j.work?'<details><summary>工作稿 · 版本 '+j.spec.workRev+' · 仅供方案、细纲和试写使用</summary><div class="compact raw">'+esc(j.work)+'</div></details>':''}
    <p>接下来依次执行 ${j.remaining.map(n=>names[n]).join(' → ')}。</p>
    ${modelUI.stages(proposal.estimate,names)}
    ${j.reviewRetry?'<p class="tip">原复核有 '+esc(String(j.reviewRetry))+' 条引文未能定位。保留原任务，在新分支上用同一份修订稿独立复核全部项目。最多一次请求。</p>':''}
    ${j.remaining[0]==='revise'?repairPanel(j.loopReport):''}
    ${j.spec.loop?preflight(j)+(j.remaining.includes('audit')?'<p class="tip">有可执行目标时，最多再做一次局部修订和一次独立复核。</p>':''):j.spec.repair&&j.steps.length<4?'<p class="warning">若复核标记有依据的冲突，再生成一个修订稿和一次复核。保留各版本。</p>':''}
    ${handoff(j.continuity)}${planningUI.memory(j.memory)}${voiceUI.hints(j.styleHints)}${recall(j)}
    <h3>检索材料 · ${j.used} / ${j.total} 条记录</h3>
    <div class="compact">${evidence(j)}</div>
    <details><summary>查看本步完整消息和后续指令</summary><pre class="request-body">${esc(JSON.stringify({messages,instructions},null,2))}</pre>
    ${btn('c-copy-request','复制本步消息','','','docs')}</details>
    <details><summary>手动录入本步结果</summary><p class="tip">手动填写方案、细纲时只粘贴本步文字，不含待定设定。复核步骤须符合上方消息里的 JSON 格式。</p>
     ${j.spec.loop&&j.remaining[0]==='revise'?'<p>本步仅接受 edits 补丁 JSON。需要自由编辑全文时，请返回原稿并选择“编辑为新分支”。</p>':''}
     <textarea id="c-manual" class="editor" aria-label="本步结果"></textarea>${btn('c-start','保存本步','manual')}</details>
    <p class="tip">${config.model?'首步发送至 '+modelTarget(config)+' · '+esc(config.model)+'。连续运行最多调用 '+j.budget+' 次，按上方分工发送，可能收费。':'目前可保存任务或手动录入。模型设置好后可接着运行。'}任务及所选材料保存在当前档案库。</p>`,
    btn('close','返回')+(!task?btn('c-start','保存任务','save'):'')+
    (config.model?btn('c-start','只运行本步','once')+(j.budget>1?btn('c-start','连续运行','auto','primary','compass'):''):btn('c-settings','配置模型','','primary')),true);
 }
 async function start(mode){
   const manual=mode==='manual'?$('#c-manual').value:undefined;
   let result=await api('agent-start',{mode,ticket:proposal.ticket,answer:manual});
   if(!result.ticket){display(result.job);return}
   let stopped=false,token,controller;
   document.body.classList.add('creating');
   try{
     while(result.ticket&&!stopped){
       const j=result.job;
       token=result.ticket;controller=new AbortController();
       modal('正在生成 · '+names[j.remaining[0]],`<div aria-live="polite" class="c-running">${route(j.path,j.steps.length,true)}
        <p>已完成 ${j.steps.length} 步。暂停后保留已完成的结果，正在返回的内容会丢弃。服务方可能仍会处理请求并计费。</p>
        <button id="c-pause">暂停任务</button></div>`,'',true);
       panel.querySelector('[data-act=close]').disabled=true;
       $('#c-pause').addEventListener('click',async e=>{
         stopped=true;e.currentTarget.disabled=true;
         const pending=controller;
         try{const r=await api('agent-cancel',{ticket:token});if(r.canceled)pending.abort()}
         catch(err){problem(err)}
       });
       result=await api('agent-step',{ticket:token},controller.signal);
     }
     if(stopped&&result.ticket)await api('agent-cancel',{ticket:result.ticket});
     display(result.job);
     if(stopped)notify('已暂停，已完成的步骤仍在任务记录中。');
   }catch(err){
     if(!stopped&&result.job.remaining[0]==='revise'){
       try{result.job=await api('agent-get',{id:result.job.id})}catch{/* Keep the last complete view. */}
     }
     display(result.job);
     if(stopped&&controller.signal.aborted)notify('已暂停，未保存本步结果。');
     else modal('任务已暂停',`<p>${esc(err.message)}</p>${repairPanel(result.job.loopReport)}<p class="tip">本次已完成 ${result.job.steps.length} 步。请核对档案、模型和任务记录后继续，未自动重试。</p>`,btn('close','返回任务')+btn('c-settings','模型设置'));
   }finally{document.body.classList.remove('creating')}
 }
 function asText(s){return typeof s.output==='string'?s.output:JSON.stringify(s.output,null,2)}
 function download(){
   const title='自主创作任务 '+task.id.slice(-6);
   const body=['# '+title,task.spec.goal,'## 引用材料',...task.evidence.map(r=>r.ref+' · '+(layers[r.layer]||types[r.layer])+'　'+(r.text??r.ruling)),...task.steps.flatMap(s=>['## '+names[s.stage]+'（'+(s.sample?'预设示例':s.model||'作者录入')+'）',asText(s)])];
   if(task.memory)body.splice(2,0,'## 本次长期记忆',JSON.stringify(task.memory,null,2));
   if(task.narrativeMemory)body.splice(2,0,'## 前文检索与时间线',JSON.stringify(task.narrativeMemory,null,2));
   if(task.narrativeReports)body.push('## 稿件时间与线索对读',JSON.stringify(task.narrativeReports,null,2));
   if(task.cognitiveMemory)body.push('## 前文人物判断',JSON.stringify(task.cognitiveMemory,null,2));
   if(task.cognitiveReports)body.push('## 人物认知与行动对读',JSON.stringify(task.cognitiveReports,null,2));
   if(task.loopReport)body.push('## 本章约束与修订对照',JSON.stringify({preflight:task.preflight,report:task.loopReport,edits:task.steps.find(s=>s.stage==='revise')?.edits},null,2));
   if(task.continuity?.states)body.push('## 断点交接',...handoffLines(task.continuity));
   for(const [stage,p] of entries(task.proseReports||{}))body.push('## '+names[stage]+' · 文学审读',...proseLines(p));
   for(const [stage,check] of entries(task.continuityChecks||{})){
     if(check.issues.length||check.changes.length)body.push('## '+names[stage]+' · 离线衔接核对',
       ...handoffLines(null,check), ...check.issues.map(h=>'第 '+h.line+' 行 · '+h.title+'「'+h.quote+'」'+h.reason+h.fix));
   }
   for(const s of task.steps)if(s.proposals?.length)body.push('## '+names[s.stage]+' · 待定设定（未传入后续步骤）',...s.proposals);
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([body.join('\n\n')],{type:'text/plain;charset=utf-8'}));
   a.download=title+'.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 }
 async function act(action,id){
   const s=task?.steps[active];
   switch(action){
    case 'c-judge':await editorUI.openText(s.output,task.spec,names[s.stage]);break;
    case 'c-desk':await deskUI.receive(s.output,task.spec);break;
    case 'c-settings':await writingUI.config(info.profile);break;
    case 'c-new':setup=defaults();task=null;show();break;
    case 'c-detach':delete setup.workRev;show();break;
    case 'c-reuse':setup={...defaults(),goal:task.spec.goal,at:null};task=null;show();notify('已复用目标，请重新选择引用范围。');break;
    case 'c-sample':{
      const goal=[setup.goal,prompts[Number(id)][1]].filter(Boolean).join('\n');
      if(goal.length>4000)throw Error('请输入 4000 字符以内的目标');
      setup.goal=goal;if(id==='2'&&setup.at&&setup.view==='author')setup.excerpt=true;
      show();$('#c-goal').focus();break;
    }
    case 'c-history':await history();break;
    case 'c-example':await open('wooden-box');active=2;show();break;
    case 'c-open':await open(id);break;
    case 'c-stage':active=Number(id);show();break;
    case 'c-source':await source(id);break;
    case 'c-preview':await preview();break;
    case 'c-recheck':await preview(true);break;
    case 'c-copy-request':await writingUI.copyText(JSON.stringify(proposal.messages,null,2));break;
    case 'c-start':await start(id);break;
    case 'c-download':download();break;
    case 'c-copy':await writingUI.copyText(asText(s));break;
    case 'c-keep':writingUI.keep({title:names[s.stage]+' · '+task.id.slice(-6),body:s.output,kind:['plan','outline'].includes(s.stage)?'outline':'draft'});break;
    case 'c-pin':await planningUI.pin(s.output,task.spec.at,task.spec.focus);break;
    case 'c-edit':
      modal('编辑'+names[s.stage],'<p>会保留原任务。新分支沿用此前的步骤，从这里的修改继续，后续内容需要重新生成。</p><textarea class="editor" id="c-edit" aria-label="编辑结果">'+esc(s.output)+'</textarea>',
       btn('close','取消')+btn('c-branch','保存新分支','','primary','tree'),true);break;
    case 'c-branch':display(await api('agent-branch',{id:task.id,count:task.steps.length,index:active,answer:$('#c-edit').value}));break;
   }
 }
 document.addEventListener('input',e=>{
   if(e.target.id==='c-goal'){setup.goal=e.target.value;$('#c-size').textContent=setup.goal.length+' / 4000'}
   if(e.target.id==='c-rules')setup.castRules=e.target.value;
   if(e.target.id==='c-initial'){setup.initial=e.target.value;$('#c-sequence').innerHTML=sequence()}
 });
 document.addEventListener('change',e=>{
   const field=e.target;
   if(page!=='creator'||task||panel.open)return;
   if(['c-at','c-view'].includes(field.id))delete setup.workRev;
   if(['c-at','c-view','c-focus','c-recall'].includes(field.id))setup.cognition=false;
   if(field.id==='c-at')Object.assign(setup,{at:field.value||null,view:'author',focus:'',plans:false,excerpt:false,recall:false,memory:false,target:null,style:''});
   else if(field.id==='c-view')Object.assign(setup,{view:field.value,focus:'',plans:false,excerpt:false,recall:false,memory:false,target:null,style:''});
   else if(field.id==='c-style')setup.style=field.value;
   else if(field.id==='c-memory')Object.assign(setup,{memory:field.checked,target:null});
   else if(field.id==='c-target')setup.target=Number(field.value);
   else if(field.id==='c-focus')Object.assign(setup,{focus:field.value,recall:false});
   else if(field.name==='stop'){setup.stop=field.value;if(setup.stop==='outline')setup.repair=false}
   else if(field.id==='c-loop')Object.assign(setup,{loop:field.checked,repair:false});
   else if(['c-plans','c-excerpt','c-recall','c-cognition','c-repair','c-polish'].includes(field.id))setup[field.id.slice(2)]=field.checked;
   else return;
   if(setup.stop!=='audit'||setup.view!=='author')setup.loop=false;
   if(!setup.loop)setup.polish=false;
   show();
 });
 return {enter,fromWriter,refresh,toolbar,show,act};
})();
