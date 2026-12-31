'use strict';
// Work in lines, not formatted HTML. Empty lines are real paragraphs. The empty string has no lines.
const paragraphs=(()=>{
 const split=s=>s===''?[]:s.split('\n');
 function align(before,after){
  const a=split(before),b=split(after),blocks=[];
  let start=0,x=a.length,y=b.length;
  while(start<x&&start<y&&a[start]===b[start])start++;
  while(x>start&&y>start&&a[x-1]===b[y-1]){x--;y--}
  const equal=(i,j)=>{if(j>i)blocks.push({keep:a.slice(i,j)})};
  equal(0,start);
  let i=start,j=start;
  function changes(u,v){
   while(i<u||j<v){
    const left=i<u?[a[i++]]:[],right=j<v?[b[j++]]:[];
    if(left.length&&right.length&&left[0]===right[0])blocks.push({keep:left});
    else blocks.push({left,right,choice:''});
   }
  }
  // Bound memory even for a whole-volume paste. Large unrelated regions pair in order.
  const width=y-start+1;
  if(x>start&&y>start&&(x-start+1)*width<=2000000){
   const scores=new Uint32Array((x-start+1)*width);
   for(let u=x-1;u>=start;u--)for(let v=y-1;v>=start;v--){
    const k=(u-start)*width+v-start;
    scores[k]=a[u]===b[v]?1+scores[k+width+1]:Math.max(scores[k+width],scores[k+1]);
   }
   let u=i,v=j;
   while(u<x&&v<y){
    const k=(u-start)*width+v-start;
    if(a[u]!==b[v]){if(scores[k+width]>=scores[k+1])u++;else v++;continue}
    changes(u,v);
    while(u<x&&v<y&&a[u]===b[v]){u++;v++}
    equal(i,u);i=u;j=v;
   }
  }
  changes(x,y);equal(x,a.length);
  return blocks;
 }
 function merge(blocks){
  return blocks.flatMap(b=>b.keep||(b.choice==='yes'?b.right:b.left)).join('\n');
 }
 return {align,merge};
})();
if(typeof module!=='undefined')module.exports=paragraphs;
