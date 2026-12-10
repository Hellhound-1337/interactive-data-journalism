const test=require('node:test'), a=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const page=fs.readFileSync('article.html','utf8');
const scripts=[...page.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const data=JSON.parse(scripts[0].replace('window.M06_DATA=','').replace(/;$/,''));
const {calculate}=require('./story.js');
const close=(x,y)=>a.ok(Math.abs(x-y)<1e-10);
test('trip counts reconcile',()=>{
 const r=calculate(data);
 a.deepEqual(r.periods.map(x=>[x.k,x.n]),[[960,1100],[745,1100]]);
 close(r.diff,-215/11);
});
test('both corridors gain five points',()=>{
 for(const name of ['Hub','Ridge'])close(calculate(data,name).diff,5);
});
test('equal weights reverse network result',()=>{
 const r=calculate(data,'All','balanced');
 a.deepEqual(r.periods.map(x=>x.val),[75,80]);close(r.diff,5);
});
test('Wilson includes observed rates; empty scope has no interval',()=>{
 for(const r of calculate(data).periods)a.ok(r.interval[0]<r.raw&&r.raw<r.interval[1]);
 a.equal(calculate(data,'none').periods[0].interval,null);
});
test('static markup has keyboard controls, headers, and non-script witness',()=>{
 for(const x of ['label for="corridor"','label for="metric"','scope="col"','role="status"','<noscript>','960/1,100']) a.ok(page.includes(x));
});
test('actual embedded scripts run with small mock DOM and react to both controls',()=>{
 const el=()=>({children:[],style:{},append(p){this.children.push(p)},setAttribute(){},addEventListener(n,f){this[n]=f},replaceChildren(){this.children=[]}});
 const nodes=Object.fromEntries(['corridor','metric','results','summary','method-note'].map(x=>[x,el()]));
 nodes.corridor.value='All';nodes.corridor.options=[{text:'All corridors'},{text:'Hub'}];nodes.corridor.selectedIndex=0;
 nodes.metric.value='rate';
 const context={document:{getElementById:id=>nodes[id],createElement:el}};context.window=context;
 vm.createContext(context);scripts.forEach(s=>vm.runInContext(s,context));
 a.match(nodes.summary.textContent,/-19.55 percentage points/);
 nodes.metric.value='balanced';nodes.metric.change();a.match(nodes.summary.textContent,/\+5.00 percentage points/);
 a.match(nodes["method-note"].textContent,/does not apply/);
 a.equal(nodes.results.children[0].children[4].textContent,'Not calculated');
 nodes.corridor.value='Hub';nodes.corridor.selectedIndex=1;nodes.corridor.change();a.match(nodes.summary.textContent,/Hub: January 90.00%, February 95.00%/);
});
