'use strict';
const intakeUI=(()=>{
 let scan=null, known='',pending='',auto='',message='',lastScope='',timer,checking=false;
 const titles={add:'新增',edit:'改动',link:'关联',same:'相同',hold:'待核'};
 const changed=r=>r.status!=='same';
 const menu=()=>!data.demo&&data.book?'<section id="i-monitor" aria-label="来稿与同步"></section>':'';
 const count=rows=>entries(titles).filter(([k])=>k!=='same').map(([key,t])=>{
  const n=rows.filter(r=>r.status===key).length;
  return n?n+' 篇'+t:'';
 }).filter(Boolean).join(' · ');
 function paint(){
  const node=$('#i-monitor');if(!node)return;
  const src=data.origin;
  if(!src){
   node.innerHTML=`<div class="i-line"><div>${icon('docs',17)} <b>已经有稿件？</b></div>${btn('i-connect','连接原稿','','plain','arrow')}</div>`;
   return;
  }
  const text=message||(src.watch?'已关联 · 自动检查本机文件':'已关联 · 按需读取，不会写回妙笔');
  node.innerHTML=`<div class="i-line"><div>${icon('docs',17)} <b>${esc(src.label)}</b></div>${btn('x-scan','检查来稿','','','refresh')}</div>
    <div class="i-line"><small aria-live="polite">${esc(text)}</small>
    ${src.watch?btn('i-watch',auto?'停止自动收录':'自动收新章','','plain'):''}</div>`;
 }
 function collect(result){
  const src=result.origin;
  if(src.scope!==lastScope){auto='';lastScope=src.scope}
  data.origin=src;
  message=count(result.rows)||(result.rows.length?'共 '+result.rows.length+' 篇，稿件与档案一致。':'没有找到可读的稿件。');
  if(auto)message+=' · 仅自动收录末尾新章';
  paint();
 }
 async function open(first=false){
  let progressTimer;
  if(data.origin?.kind==='library'){
   modal('正在读取妙笔文档库','<p id="i-progress" aria-live="polite">正在核对妙笔目录…</p><p>首次检查会逐篇读取，请保持启动器运行，暂时不要切换妙笔文档库。确认同步前不会导入正文。</p>');
   const node=$('#i-progress');
   let busy=false;
   progressTimer=setInterval(async()=>{
    if(busy||!node.isConnected||!panel.open)return;
    busy=true;
    try{
     const {progress}=await api('source-status');
     if(progress){
      const [done,total]=progress;
      node.textContent=done===total?'正在复核文档库和章节顺序…':'已检查 '+done+' / '+total+' 篇';
     }
    }catch{/* The scan reports its own error. */}
    finally{busy=false}
   },1000);
  }else if(first){
   modal('正在检查稿件','<p>正在本机读取稿件并核对章节。请保持启动器运行。</p>');
  }
  try{scan=await api('source-scan')}
  catch(e){
   modal('暂时无法检查来稿','<p class="warning">'+esc(e.message)+'</p><p>本机档案已保留。可回到启动器「加入书架与关联稿件」重新选择来源。</p>',
    btn('close','回到首页')+btn('x-scan','重新检查','','primary'));
   return;
  }finally{clearInterval(progressTimer)}
  collect(scan);review(first);
 }
 function review(first=false){
  const rows=scan.rows.filter(changed),ok=rows.filter(r=>r.status!=='hold');
  const choose=first&&scan.origin.watch&&!data.chapters.length&&
    !scan.origin.hint.includes('未识别')&&!rows.some(r=>r.status==='hold');
  const markup=rows.map(r=>`<div class="i-file">
    <label>${r.status!=='hold'?'<input type="checkbox" data-file="'+esc(r.key)+'" '+(choose&&!r.reason&&!r.title.endsWith('卷首文字')?'checked':'')+'>':''}
    <span><b>${esc(r.title)}</b> ${label(titles[r.status],r.status==='hold'?'check':'person')}<small>${r.prior?r.prior+' → ':''}${r.size} 字符 ${esc(r.reason)}</small></span></label>
    ${r.sample?'<details><summary>看开头</summary><p>'+esc(r.sample)+'</p></details>':''}</div>`).join('');
  modal(first?'第 3 步 · 核对章节':'检查来稿',`<div class="i-line"><strong>${esc(scan.label)}</strong><small>共 ${scan.rows.length} 篇 · ${scan.rows.length-rows.length} 篇未变</small></div>
    <p class="i-hint">${esc(scan.origin.hint)}</p>
    ${ok.length?'<p>勾选正式章节。新章按下列顺序追加，更新保留原位置。请排除草稿、目录和设定。</p>':''}
    ${rows.length>=8?'<input type="search" id="i-search" placeholder="按卷名或章标题筛选" aria-label="按卷名或章标题筛选">':''}
    ${ok.length?'<div class="i-line">'+btn('x-toggle',rows.length>=8?'全选 / 清除当前列表':'全选 / 清除','','plain')+'<b id="i-total"></b></div>':''}
    <div class="i-list">${markup||'<p>'+(scan.rows.length?'所有章节均已同步。':'未找到稿件。请在启动器检查来源。')+'</p>'}</div>
    ${ok.length?'<label class="i-build"><input type="checkbox" id="x-build" checked> 同步后自动离线建档</label><p class="i-hint">含此前待建档的章节。只生成候选，事实仍由你确认，不调用模型。</p>':''}`,
    btn('close',first?'稍后再看':'关闭')+(ok.length?btn('x-sync','预览同步','','primary','arrow'):''),true);
  if(ok.length){
   $('#panel .i-list').addEventListener('change',selection);
   selection();
  }
  $('#i-search')?.addEventListener('input',e=>{
   const query=e.target.value.trim().toLowerCase();
   for(const el of document.querySelectorAll('.i-file'))el.hidden=!el.querySelector('b').textContent.toLowerCase().includes(query);
   $('.i-list').scrollTop=0;
   if(ok.length)selection();
  });
 }
 const boxes=()=>[...document.querySelectorAll('[data-file]')];
 function selection(){
  const keys=boxes().filter(v=>v.checked);
  const hidden=keys.filter(c=>c.closest('.i-file').hidden).length;
  $('#i-total').textContent='已选 '+keys.length+' 篇'+(hidden?'（含列表外 '+hidden+' 篇）':'');
  $('[data-act=x-sync]').disabled=!keys.length;
 }
 function reset(){
  known=pending=message='';
  clearTimeout(timer);
  timer=setTimeout(poll,400);
 }
 async function start(){
  if(page!=='desk')return;
  if(data.start==='write')await deskUI.act('d-edit');
  else if(data.start==='organize'&&data.chapters.some(c=>c.kind==='final'&&c.size))await go('smart');
  else if(data.start==='intake')await open(true);
 }
 function connected(){
  paint();
  clearTimeout(timer);timer=setTimeout(poll,1000);
 }
 async function poll(){
  clearTimeout(timer);
  try{
   if(checking||!data||!data.book||data.demo||page!=='desk'||working||panel.open||document.hidden)return;
   checking=true;
   const next=(await api('source-status')).origin;
   if(!next||next.scope!==lastScope){
    data.origin=next;lastScope=next?.scope||'';known=pending=message=auto='';paint();
   }
   if(!next?.watch||next.stamp===known||working||panel.open)return;
   const stamp=next.stamp;
   if(auto&&pending!==stamp){
    pending=stamp;message='发现文件变化，等待写入稳定后再检查。';paint();return;
   }
   const state=data;
   const result=await api('source-scan');
   if(state!==data||working||panel.open||page!=='desk'||result.origin.scope!==next.scope)return;
   known=stamp;pending='';collect(result);
   if(!auto||auto!==next.scope||!result.rows.some(changed))return;
   if(!result.canAppend||data.queue.length){
    auto='';message=count(result.rows)+' · 自动收录已暂停，请核对。';paint();return;
   }
   const action={op:'source-sync',automatic:true,build:true,signature:result.signature,
    keys:result.rows.filter(r=>r.status==='add').map(r=>r.key)};
   await run(async()=>{
    try{
     const dry=await api('preview',{action});
     if(!auto||auto!==next.scope||dry.held?.length||dry.tracking?.length||dry.impact.some(r=>r.state==='check'))
      throw Error('相关档案需要核对，请手动检查来稿。');
     const saved=await api('apply',{action,ticket:dry.ticket});
     message='已自动收录 '+saved.count+' 章 · 新增 '+(saved.added||0)+' 条候选';
     await load();notify(message);
    }catch(e){auto='';message='自动收录已暂停。'+e.message;paint()}
   });
  }catch(e){auto='';known=pending='';message='检查未完成。'+e.message;paint()}
  finally{checking=false;clearTimeout(timer);timer=setTimeout(poll,15000)}
 }
 async function act(action){
  if(action==='x-scan')return open();
  if(action==='i-connect'){
   modal('连接原稿','<p>切回打开 Novel Agent 时的启动器，点击「加入书架与关联稿件」，选一本文件、一个分章目录或妙笔文档库。</p><p>选好后回到此处，点「检查来稿」。也可以通过「导入章节」手动添加文件。</p>',
     btn('close','关闭')+btn('import','导入章节')+btn('x-scan','检查来稿','','primary'));
   return;
  }
  if(action==='x-toggle'){
   const els=boxes().filter(c=>!c.closest('.i-file').hidden),check=els.some(e=>!e.checked);
   els.forEach(e=>e.checked=check);selection();return;
  }
  if(action==='x-sync'){
   const b=$('[data-act=x-sync]');b.textContent=$('#x-build').checked?'正在试算建档…':'正在核对…';
   for(const el of document.querySelectorAll('#panel input'))el.disabled=true;
   try{await preview({op:'source-sync',keys:boxes().filter(e=>e.checked).map(el=>el.dataset.file),
     signature:scan.signature,build:$('#x-build').checked})}
   finally{if(b.isConnected){b.textContent='预览同步';for(const el of document.querySelectorAll('#panel input'))el.disabled=false}}
   return;
  }
  if(action==='i-back'){
   confirmJob=null;const saved=new Set(scan.chosen||[]);
   review();boxes().forEach(e=>e.checked=saved.has(e.dataset.file));$('#x-build').checked=scan.build;selection();return;
  }
  if(action==='i-watch'){
   if(auto){auto='';reset();paint();return}
   const res=await api('source-scan');
   collect(res);
   if(!res.origin.watch||!res.canAppend||res.rows.some(changed))throw Error('请先同步并建档，确认来源和正式章节完全一致后再开启。');
   modal('本次打开自动收新章',`<p>来源　${esc(res.label)}</p><p>创作首页可见且没有编辑窗口时，每 15 秒检查一次。检测到变化后等待下一轮确认。仅自动追加末尾的新章并离线建档。</p>
     <p class="warning">请确保来源只含正式章节。已有章节修改、文件缺失或顺序异常会暂停。不会接受候选、调用模型或写回原稿。刷新或关闭本页后失效。</p>`,
     btn('close','取消')+btn('i-enable','本次开启','','primary'));
  }
  if(action==='i-enable'){
   auto=data.origin.scope;closePanel();reset();message='自动收录已开启 · 仅限本次打开';paint();
  }
 }
 function remember(action){if(scan){scan.chosen=action.keys;scan.build=action.build}}
 return {act,menu,start,connected,reset,remember,poll};
})();
