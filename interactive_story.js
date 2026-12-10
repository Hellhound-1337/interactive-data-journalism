(function(root){
'use strict';
const ns='http://www.w3.org/2000/svg';
function selection(data,start,end){
 if(start>end) return [];
 return data.data.filter(r=>r.period>=start&&r.period<=end);
}
function csv(model,rows){
 const labels=['period','austin_pct','houston_pct','houston_minus_austin_pp','vintage_utc','seasonal_adjustment','austin_series','houston_series','source_subset_sha256'];
 const lines=rows.map(r=>[r.period,r.austin_pct,r.houston_pct,r.houston_minus_austin_pp,model.vintage_utc,model.seasonal_adjustment,model.sources.austin.series,model.sources.houston.series,model.source_subset_sha256].join(','));
 return [labels.join(','),...lines].join('\n')+'\n';
}
function bind(doc,model){
 const id=n=>doc.getElementById('m06-'+n);
 const start=id('start'),end=id('end'),mode=id('mode'),chart=id('chart'),body=id('rows');
 function svg(kind,attrs,label){
  const e=doc.createElementNS(ns,kind);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));
  if(label!==undefined)e.textContent=label;
  chart.append(e);
 }
 function draw(){
  const rows=selection(model,start.value,end.value),gap=mode.value==='gap';
  body.replaceChildren();chart.replaceChildren();
  id('csv').value=csv(model,rows);
  id('figure').hidden=!rows.length;
  id('table-caption').textContent=rows.length?'Selected BLS observations and calculated gap: '+start.value+' through '+end.value:'No months selected';
  id('status').textContent=rows.length?rows.length+' matched '+(rows.length===1?'month':'months')+'; '+(gap?'gap comparison, percentage points.':'metro rate comparison, percent.')+' Active range: '+start.value+' through '+end.value+'.':'First month must not be later than last month. No rows exported.';
  if(!rows.length)return rows;
  id('caption').textContent=gap?'Houston minus Austin, percentage points. Zero-based axis from 0 to 2.':'Austin and Houston unemployment rates. Zero-based axis from 0% to 6%. Austin is the upper bar; Houston is the lower bar.';
  const max=gap?2:6,left=84,width=480,rowH=38,h=34+rowH*rows.length;
  chart.setAttribute('viewBox','0 0 620 '+h);
  for(let n=0;n<=max;n++){
   const x=left+n*width/max;
   svg('line',{x1:x,y1:16,x2:x,y2:h-10,stroke:'#8994a7'});
   svg('text',{x,y:13,'text-anchor':'middle',fill:'#172033','font-size':12},String(n)+(gap?'':'%'));
  }
  rows.forEach((r,i)=>{
   const tr=doc.createElement('tr'),th=doc.createElement('th');th.scope='row';th.textContent=r.period;tr.append(th);
   for(const k of ['austin_pct','houston_pct','houston_minus_austin_pp']){
    const td=doc.createElement('td');td.textContent=r[k];tr.append(td);
   }
   body.append(tr);
   const y=24+i*rowH;
   svg('text',{x:4,y:y+15,fill:'#172033','font-size':13},r.period);
   const bars=gap?[[r.houston_minus_austin_pp,'#6340a6']]:[[r.austin_pct,'#15605d'],[r.houston_pct,'#534292']];
   bars.forEach(([v,color],j)=>{
    const w=Number(v)*width/max;
    svg('rect',{x:left,y:y+j*14,width:w,height:11,fill:color});
    svg('text',{x:left+w+5,y:y+10+j*14,fill:'#172033','font-size':12},v+(gap?' pp':'%'));
   });
  });
  return rows;
 }
 for(const el of [start,end,mode])el.addEventListener('change',draw);
 id('reset').addEventListener('click',()=>{start.value=model.data[0].period;end.value=model.data.at(-1).period;mode.value='rates';draw();});
 draw();return draw;
}
if(typeof module==='object') module.exports={selection,csv,bind};
else bind(root.document,root.M06_OFFICIAL_STORY);
})(globalThis);
