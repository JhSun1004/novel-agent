// Keep both texts in this dialog only. A preference is a separate, reviewed story action.
const editionUI=(()=>{
 const names={insert:'新增',delete:'删去',replace:'改写'};
 function source(kind,title,hint,text){
   const choices=data.chapters.filter(d=>d.kind===kind).map(d=>
     opt(d.id,(kind==='final'?'第 '+chapters.get(d.id).num+' 章 · ':'')+d.title,'')).join('');
   return `<section><label for="ed-${kind}">${title}</label>
     <select id="ed-${kind}">${opt('','粘贴'+title,'')}${choices}</select>
     <textarea id="ed-${kind}-text" aria-label="粘贴${title}" autocomplete="off" spellcheck="false" placeholder="${hint}">${esc(text)}</textarea>
     <p class="tip" hidden></p></section>`;
 }
 function open(text=''){
   modal('定稿对照',`<div id="ed-work">
     <p class="ed-intro">选取本书已有稿件，或粘贴同一段落的两个版本。只在本机对照，关闭或进入偏好编辑后清空粘贴内容。</p>
     <div class="ed-pair">${source('draft','试稿','可粘贴原 Codex 对话中的试写或自己的初稿',text)}
     ${source('final','定稿','粘贴你改好的版本，或从上方选择正式章节','')}</div>
     <p class="tip">按非空行比较，忽略行首行尾空白。每份最多 48,000 字符、1,200 个非空行。</p>
     <div id="ed-output" aria-live="polite"></div></div>`,
     btn('close','关闭')+btn('v-editions-run','对照两稿','','primary','docs'),true);
   panel.classList.add('editions');
   const work=$('#ed-work');
   work.oninput=work.onchange=e=>{
     if(!e.target.closest('.ed-pair'))return;
     const select=e.target.closest('section').querySelector('select');
     const note=select.parentElement.querySelector('p');
     select.nextElementSibling.hidden=!!select.value;
     note.hidden=!select.value;
     note.textContent=select.value?'已选本书稿件 · '+chapters.get(select.value).size+' 字符':'';
     $('#ed-output').replaceChildren();
     panel.querySelector('.err')?.remove();
   };
   panel.addEventListener('close',function clear(){
     if(panel.open&&work.isConnected)return;
     work.remove();
     panel.removeEventListener('close',clear);
   });
   $(text?'#ed-final-text':'#ed-draft-text').focus();
 }
 function read(kind){
   const id=$('#ed-'+kind).value;
   return id?{doc:id}:{text:$('#ed-'+kind+'-text').value};
 }
 function highlight(a,b){
   const x=Array.from(a),y=Array.from(b);
   let i=0,j=0;
   while(i<x.length&&i<y.length&&x[i]===y[i])i++;
   while(j<x.length-i&&j<y.length-i&&x[x.length-j-1]===y[y.length-j-1])j++;
   return [x,y].map(t=>{
     const mid=t.slice(i,t.length-j).join('');
     return esc(t.slice(0,i).join(''))+(mid?'<mark>'+esc(mid)+'</mark>':'')+esc(t.slice(t.length-j).join(''));
   });
 }
 function side(name,part,html){
   const range=part?'第 '+part.first+(part.last===part.first?'':'–'+part.last)+' 行':'无对应行';
   return `<div><small>${name} · ${range}</small><p>${html||'—'}</p></div>`;
 }
 function card(c,i,linked){
   const [a,b]=highlight(c.before?.text||'',c.after?.text||'');
   return `<article class="ed-card"><div class="ed-label"><b>${i+1}　${names[c.kind]}</b>
     <small>${c.chars[0]} → ${c.chars[1]} 字</small>
     ${c.flags.length?'<span>请核对'+c.flags.join('、')+'的变化</span>':''}</div>
     ${c.context&&c.kind!=='replace'?'<small>前文　'+esc(c.context)+'</small>':''}
     <div class="ed-pair">${side('试稿',c.before,a)}${side('定稿',c.after,b)}</div>
     ${c.ideas.length?'<div class="ed-ideas"><small>可考虑</small>'+c.ideas.map(idea=>
       linked?btn('v-editions-idea',idea.title,idea.body,'plain'):esc(idea.title)).join(' ')+'</div>':''}</article>`;
 }
 function report(out){
   const {counts,changes,before,after}=out;
   if(!changes.length)return '<p class="ed-result">两稿在忽略空行和行首行尾空白后相同。</p>';
   const linked=!!data.book;
   const c=Object.keys(names).map(k=>names[k]+' '+counts[k]+' 处').join('　');
   const talk=m=>m.talk==null?'—':m.talk+'%';
   return `<div class="ed-result"><strong>${c}</strong>
     <div>字数 ${before.chars} → ${after.chars}　对白占比 ${talk(before)} → ${talk(after)}</div>
     ${before.missing||after.missing?'<small>检测到未配对的引号，请先核对对白范围。</small>':''}</div>
     ${linked?`${studyUI.form()}<div id="ed-note" data-sample="${esc(out.sample||'')}">
       <b>哪些改动值得下次沿用？</b>
       <p class="tip">如果只是纠正情节，核对后直接关闭。要记住写法，可点下方建议或自己填写。${data.demo?'示例库退出后清空。':''}</p>
       <div class="ed-fields"><input id="ed-title" maxlength="60" aria-label="偏好标题" placeholder="偏好标题">
       <input id="ed-scene" maxlength="120" aria-label="适用场景" placeholder="适用场景，例如两人初次交锋时"></div>
       <textarea id="ed-rule" aria-label="下次怎么写" maxlength="1000" placeholder="下次遇到这类场景，希望怎样写？"></textarea>
       <div class="ed-next">${btn('v-editions-note','编辑写作偏好','','','edit')}</div></div>`:
       '<p class="tip">当前还没有作品。导入章节后可保存本书的写作偏好。</p>'}
     <p class="tip">连续变动合为一处。高亮两端相同文字之间的差异。数字和否定词提示仅供核对。</p>
     ${changes.map((change,i)=>card(change,i,linked)).join('')}`;
 }
 async function act(action,id){
   if(action==='v-editions')return open();
   if(action==='v-editions-run'){
     const box=$('#ed-output'),token=document.createElement('span');
     box.replaceChildren(token);
     panel.querySelector('.err')?.remove();
     const out=await api('voice-diff',{draft:read('draft'),final:read('final')});
     if(!token.isConnected||!panel.open)return;
     box.innerHTML=report(out);
     box.scrollIntoView({block:'start'});
   }
   if(action==='v-editions-idea'){
     const button=[...panel.querySelectorAll('[data-act="v-editions-idea"]')].find(b=>b.dataset.id===id);
     $('#ed-title').value=button.textContent;
     $('#ed-rule').value=id;
     $('#ed-scene').focus();
     $('#ed-note').scrollIntoView({block:'center'});
   }
   if(action==='v-editions-note'){
     const title=$('#ed-title').value.trim(),scene=$('#ed-scene').value.trim(),rule=$('#ed-rule').value.trim();
     if(!title||!scene||!rule)throw Error('请填写偏好标题、适用场景和下次的写法。');
     const note=$('#ed-note');
     const work=$('#ed-work');
     await planningUI.preference(title,scene.replace(/[，。]+$/,'')+'，'+rule,note.dataset.sample||null,note);
     if(!work.isConnected)work.replaceChildren();
   }
 }
 return {open,act,read};
})();
