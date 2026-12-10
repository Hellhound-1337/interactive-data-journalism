"use strict";
for (const [picker,target,label,limit] of [["recipe-pick","recipe","recipe-status",50000],["reopen-data-pick","reopen-data","reopen-data-status",262144]]) {
 const input=document.getElementById(picker), field=document.getElementById(target), state=document.getElementById(label);
 let generation=0;
 input.addEventListener("change",async()=>{
   const ticket=++generation,f=input.files[0]; if(!f)return;
   if(f.size>limit){state.textContent="File exceeds local size limits; previous text kept.";return;}
   try {
     const selected=new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer());
     if(ticket!==generation)return;
     field.value=selected;state.textContent="Loaded locally. Choose Check source and reopen.";
   }catch(_){if(ticket===generation)state.textContent="Invalid UTF-8; previous text kept.";}
 });
}
