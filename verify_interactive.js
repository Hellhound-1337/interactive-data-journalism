'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), hash=require('node:crypto'), vm=require('node:vm');
const page=fs.readFileSync(process.argv[2],'utf8');
const script=page.match(/<script>([\s\S]+)<\/script>/)[1];
assert(page.includes("script-src 'sha256-"+hash.createHash('sha256').update(script).digest('base64')+"'"));
assert(page.includes('<label for="m06-start">')&&page.includes('role="status"')&&page.includes('scope="col"'));
function el(tag,value=''){
 return {tag,value,textContent:'',children:[],attrs:{},handlers:{},
  append(...kids){this.children.push(...kids);},
  replaceChildren(){this.children=[];},setAttribute(k,v){this.attrs[k]=v;},
  addEventListener(type,f){this.handlers[type]=f;}};
}
const ids=new Map('start end mode chart rows csv figure table-caption status caption reset'.split(' ').map(x=>['m06-'+x,el(x)]));
const get=x=>ids.get('m06-'+x);
const start=get('start'),end=get('end'),mode=get('mode');
start.value='2026-01';end.value='2026-09';mode.value='rates';
const sandbox={document:{getElementById:x=>ids.get(x),createElement:el,createElementNS:(_,tag)=>el(tag)}};
vm.runInNewContext(script,sandbox);
const bars=()=>get('chart').children.filter(x=>x.tag==='rect');
assert.equal(get('rows').children.length,9);assert.equal(bars().length,18);
start.value=end.value='2026-09';start.handlers.change();
assert.equal(bars().length,2);assert.deepEqual(get('rows').children[0].children.map(x=>x.textContent),['2026-09','3.7','4.6','+0.9']);
assert.equal(get('csv').value,fs.readFileSync(process.argv[3],'utf8'));
mode.value='gap';mode.handlers.change();
assert.equal(bars().length,1);assert.equal(Number(bars()[0].attrs.width),216);
assert.match(get('status').textContent,/percentage points.*Active range: 2026-09 through 2026-09/);
assert(page.includes('<p><strong>Archive snapshot:</strong> 2026-01 through 2026-09'));
assert(!page.includes('<p>Selection:'));
end.value='2026-01';end.handlers.change();
assert.equal(get('rows').children.length,0);assert.equal(bars().length,0);
assert.equal(get('csv').value.trim().split('\n').length,1);
assert.equal(get('figure').hidden,true);assert.match(get('status').textContent,/No rows exported/);
get('reset').handlers.click();assert.equal(bars().length,18);assert.equal(mode.value,'rates');
assert.equal(get('csv').value,fs.readFileSync(process.argv[4],'utf8'));
console.log('PASS embedded script/CSP, controls/listeners, nine-to-one range, two-to-one series, invalid range, reset, two Python CSV byte checks.');
