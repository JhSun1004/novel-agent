'use strict';
const assert=require('node:assert/strict');
const {align,merge}=require('../novel_agent/ui/paragraphs.js');
const cases=['','\n','\n\n','🧶','开门。','  ','开门。\n','开门。\n\n灯亮。','\n灯亮。','门\n灯\n门\n窗','<b>字</b>','门\n门\n门'];
let tested=0;
function check(a,b){
 const blocks=align(a,b);
 assert.equal(merge(blocks),a);
 for(const e of blocks)e.choice='yes';
 assert.equal(merge(blocks),b);
 for(const e of blocks)e.choice='no';
 assert.equal(merge(blocks),a);
 tested++;
}
for(const a of cases)for(const b of cases)check(a,b);
check('起\n'+'原\n'.repeat(7000)+'落','起\n'+'新\n'.repeat(7100)+'落');
const hunks=align('一\n二\n三\n四','一\n乙\n三\n丁\n五');
const changed=hunks.filter(b=>!b.keep);
assert.equal(changed.length,3);
changed[0].choice=changed[2].choice='yes';
assert.equal(merge(hunks),'一\n乙\n三\n四\n五');
console.log('Paragraph round trips',tested,'and mixed choice OK');
