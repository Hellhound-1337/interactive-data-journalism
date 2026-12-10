(function(root){
'use strict';
function calculate(data,corridor='All',metric='rate'){
 const fmt=(n)=>n.toFixed(2)+'%';
 const set=data.filter(r=>corridor==='All'||r.corridor===corridor);
 const periods=['January','February'].map(m=>{
  const rows=set.filter(r=>r.month===m);
  const n=rows.reduce((a,r)=>a+r.scheduled,0);
  const k=rows.reduce((a,r)=>a+r.on_time,0);
  const raw=n?100*k/n:null;
  const balanced=rows.length?100*rows.reduce((a,r)=>a+r.on_time/r.scheduled,0)/rows.length:null;
  const p=n?k/n:0,z=1.95996398454,d=1+z*z/n;
  const c=(p+z*z/(2*n))/d,s=z*Math.sqrt((p*(1-p)+z*z/(4*n))/n)/d;
  return {m,n,k,raw,balanced,val:metric==='balanced'?balanced:raw,interval:n?[100*(c-s),100*(c+s)]:null};
 });
 const diff=periods[1].val===null||periods[0].val===null?null:periods[1].val-periods[0].val;
 return {periods,diff,fmt};
}
function bind(doc,data){
 const corridor=doc.getElementById('corridor'), metric=doc.getElementById('metric');
 function draw(){
  const {periods,diff,fmt}=calculate(data,corridor.value,metric.value);
  const body=doc.getElementById('results');
  body.replaceChildren();
  for(const p of periods){
   const row=doc.createElement('tr'), head=doc.createElement('th');
   head.scope='row';head.textContent=p.m;row.append(head);
   const bar=doc.createElement('span');bar.className='bar';bar.setAttribute('aria-hidden','true');bar.style.width=(p.val??0)+'%';
   const visual=doc.createElement('span');visual.className='track';visual.setAttribute('aria-hidden','true');visual.append(bar);
   for(const value of [String(p.k),String(p.n),p.val===null?'Unavailable':fmt(p.val),
     metric.value==='rate'&&p.interval?p.interval.map(fmt).join(' to '):'Not calculated']){
    const td=doc.createElement('td');td.textContent=value;row.append(td);
   }
   row.children[3].append(visual);
   body.append(row);
  }
  doc.getElementById('summary').textContent=diff===null?'No comparable periods.':
   corridor.options[corridor.selectedIndex].text+': '+periods[0].m+' '+fmt(periods[0].val)+', '+periods[1].m+' '+fmt(periods[1].val)+
   '. Change: '+(diff>=0?'+':'')+diff.toFixed(2)+' percentage points.';
  doc.getElementById('method-note').textContent=metric.value==='rate'?
    'Trip-weighted share. Wilson ranges illustrate binomial sampling only; the fictional complete counts do not need sampling intervals, and actual trips can be dependent.':
    'Equal-weight corridor average. This is a mix-adjusted comparison, not the share of all trips. A simple Wilson range does not apply.';
 }
 corridor.addEventListener('change',draw);metric.addEventListener('change',draw);draw();return draw;
}
if(typeof module==='object')module.exports={calculate,bind};
else bind(root.document,root.M06_DATA);
})(typeof globalThis==='object'?globalThis:this);
