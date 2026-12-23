// First-party adapter for the bundled title; message source is the trusted launcher.
'use strict';
(() => {
 const host='http://127.0.0.1:8080', input=window.ArcadeInput;
 const menu=input.gesture();
 let profile=null, prev={}, selected=0,lastMove=0,lastScreen='',lastBeat=performance.now(),frames=0,renderer='',mouse=false,paused=false;
 const send=d=>{if(parent!==window)parent.postMessage(d,host);};
 const exit=()=>send({type:'arcade:exit'});
 window.__arcadeInput=()=>input.read(input.pad(),profile);
 const q=new URLSearchParams(location.search).get('quality');window.__arcadeQuality=['ultra','performance','balanced'].includes(q)?q:'performance';
 const names={confirm:'Choose',back:'Back',primary:'Choose',secondary:'Back',pause:'Menu',up:'Up',down:'Down',left:'Left',right:'Right'};
 const label=a=>input.pad()?(names[a]||a)+' ('+input.label(input.profile(profile)[a])+')':null;
 window.ArcadeHost=Object.freeze({input:Object.freeze({isDown:a=>!!window.__arcadeInput()[a],label}),quality:window.__arcadeQuality,requestExit:exit});
 addEventListener('message',e=>{if(e.source===parent&&e.origin===host&&e.data?.type==='arcade:settings')profile=e.data.profile;});
 addEventListener('mousemove',()=>{mouse=true;document.documentElement.classList.remove('controller-mode');});
 const css=document.createElement('style');css.textContent='html.controller-mode,html.controller-mode *{cursor:none!important}';document.head.append(css);
 addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();exit();}});
 addEventListener('error',e=>{if(!window.game&&e.error)send({type:'arcade:error'});});
 addEventListener('unhandledrejection',()=>{if(!window.game)send({type:'arcade:error'});});
 const canvas=document.querySelector('#game-canvas');canvas?.addEventListener('webglcontextlost',e=>{e.preventDefault();send({type:'arcade:error'});});
 function poll(now){
   const p=input.pad(), state=window.game?.state, next=input.read(p,profile);frames++;
   if(Object.values(next).some(Boolean))mouse=false;
   document.documentElement.classList.toggle('controller-mode',!!p&&!mouse);
   const m=menu(next.pause,now);if(m.exit||next.exit&&!prev.exit)exit();
   if(state?.screen==='playing'&&m.pause){paused=!paused;paused?window.game.pause():window.game.resume();}
   if(state?.screen!==lastScreen){selected=0;paused=false;lastScreen=state?.screen;}
   if(state?.screen==='title'&&next.confirm&&!prev.confirm)document.querySelector('#btn-start:not(:disabled)')?.click();
   if(state?.screen==='gameover'&&next.confirm&&!prev.confirm)document.querySelector('#btn-restart')?.click();
   if(state?.screen==='augment'){
     const cards=[...(document.querySelector('#augment-cards')?.children||[])];
     if(cards.length){if((next.left||next.right)&&now-lastMove>225){selected=(selected+(next.left?-1:1)+cards.length)%cards.length;lastMove=now;}
     cards.forEach((card,i)=>card.style.outline=i===selected?'4px solid #67e7d7':'');
     if(next.confirm&&!prev.confirm)window.game.selectAugment(selected);}
   }
   if(window.game&&!renderer){if(window.__arcadeRenderer)renderer=window.__arcadeRenderer;else try{const gl=canvas?.getContext('webgl2');const ext=gl?.getExtension('WEBGL_debug_renderer_info');renderer=gl?(ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)):'Unavailable';}catch{renderer='Unavailable';}}
   if(now-lastBeat>1500){const r=window.__arcadeRenderStats||{};document.querySelectorAll('[data-arcade-action]').forEach(el=>{el.textContent=label(el.dataset.arcadeAction)||el.dataset.arcadeKey||'';});send({type:'arcade:heartbeat',fps:r.fps??Math.round(frames*1000/(now-lastBeat)),renderer,size:canvas?canvas.width+'x'+canvas.height:'',calls:r.calls,triangles:r.triangles,frameMs:r.frameMs});frames=0;lastBeat=now;}
   prev=next;requestAnimationFrame(poll);
 }
 send({type:'arcade:ready'});requestAnimationFrame(poll);
})();
