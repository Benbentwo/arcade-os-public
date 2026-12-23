// Shared logical controller mapping. Raw indices are only the fallback profile.
'use strict';
window.ArcadeInput = (() => {
 const actions=['up','down','left','right','confirm','back','primary','secondary','pause','exit'];
 const defaults={up:{a:1,s:-1,b:12},down:{a:1,s:1,b:13},left:{a:0,s:-1,b:14},right:{a:0,s:1,b:15},confirm:{b:0},back:{b:1},primary:{b:0},secondary:{b:1},pause:{b:9},exit:{b:16}};
 const pad=()=>Array.from(navigator.getGamepads?.()||[]).find(p=>p?.connected!==false&&p);
 const valid=b=>b&&((Number.isInteger(b.b)&&b.b>=0&&b.b<128)||(Number.isInteger(b.a)&&b.a>=0&&b.a<32&&[-1,1].includes(b.s)));
 const profile=p=>Object.fromEntries(actions.map(k=>{const b=k==='primary'?p?.confirm:k==='secondary'?p?.back:p?.[k];return [k,valid(b)?b:defaults[k]];}));
 const setup=['up','down','left','right','confirm','back','pause'];
 function gesture(){let start=null,held=false;return (down,now)=>{let pause=false,exit=false;if(down){if(start===null){start=now;held=false;}if(!held&&now-start>=1400){held=true;exit=true;}}else if(start!==null){pause=!held;start=null;}return {pause,exit};};}
 function read(p,m){const v=profile(m); const out={};for(const a of actions){const b=v[a];out[a]=!!(b.b!==undefined&&p?.buttons[b.b]?.pressed)||!!(b.a!==undefined&&(p?.axes[b.a]??0)*b.s>.55);} if(!m?.exit)out.exit=out.exit||!!(p?.buttons[8]?.pressed&&p?.buttons[9]?.pressed);return out;}
 function capture(p,baseline=[]){if(!p)return null;const b=Array.from(p.buttons).findIndex(b=>b.pressed);if(b>=0)return {b};const a=Array.from(p.axes).findIndex((v,i)=>Math.abs(v-(baseline[i]??0))>.7);return a>=0?{a,s:Math.sign(p.axes[a])}:null;}
 function label(b){return b?.b!==undefined?'Button '+(b.b+1):b?.a!==undefined?'Axis '+(b.a+1)+(b.s<0?' −':' +'):'Default';}
 return {actions,setup,gesture,defaults,pad,profile,read,capture,label};
})();
