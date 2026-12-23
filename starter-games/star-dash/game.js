'use strict';
const canvas=document.querySelector('canvas'),c=canvas.getContext('2d'),screen=document.querySelector('#screen'),keys=new Set();
const W=canvas.width,H=canvas.height,host=window.ArcadeHost;
let state={screen:'title'},paused=false,x=W/2,score=0,rocks=[],spawn=0,last=0,frames=0,report=0;
window.__arcadeRenderer='Canvas 2D';
window.game={get state(){return state},pause(){paused=true},resume(){paused=false}};
const start=()=>{state.screen='playing';paused=false;screen.hidden=true;x=W/2;score=0;rocks=[];spawn=0};
document.querySelector('#btn-start').onclick=start;document.querySelector('#btn-restart').onclick=start;
addEventListener('keydown',e=>{keys.add(e.key);if(e.key==='Enter'&&state.screen!=='playing')start();if(e.key==='p')paused=!paused;});addEventListener('keyup',e=>keys.delete(e.key));addEventListener('blur',()=>keys.clear());
function end(){state.screen='gameover';screen.hidden=false;document.querySelector('#title').textContent='Nice flight!';document.querySelector('#message').textContent='Survived '+Math.floor(score)+' seconds';document.querySelector('#btn-start').hidden=true;document.querySelector('#btn-restart').hidden=false}
function frame(now){requestAnimationFrame(frame);const dt=Math.min((now-last)/1000||0,.1);last=now;
 if(state.screen==='playing'&&!paused){score+=dt;const dir=(keys.has('ArrowRight')||keys.has('d')||host.input.isDown('right')?1:0)-(keys.has('ArrowLeft')||keys.has('a')||host.input.isDown('left')?1:0);x=Math.max(24,Math.min(W-24,x+dir*320*dt));spawn-=dt;if(spawn<=0){rocks.push({x:20+Math.random()*(W-40),y:-25,r:12+Math.random()*15});spawn=Math.max(.2,.75-score*.008)}for(const r of rocks){r.y+=(145+Math.min(score*3,190))*dt;if(Math.hypot(r.x-x,r.y-(H-53))<r.r+16)end()}rocks=rocks.filter(r=>r.y<H+40)}
 c.fillStyle='#08101f';c.fillRect(0,0,W,H);c.fillStyle='#8aa8ca';for(let i=0;i<90;i++)c.fillRect((i*137)%W,(i*67+now*.035)%H,2,2);
 c.fillStyle='#f9a86e';for(const r of rocks){c.beginPath();c.arc(r.x,r.y,r.r,0,Math.PI*2);c.fill()}c.fillStyle='#67e7d7';c.beginPath();c.moveTo(x,H-74);c.lineTo(x+22,H-29);c.lineTo(x,H-39);c.lineTo(x-22,H-29);c.closePath();c.fill();c.fillStyle='white';c.font='22px system-ui';c.fillText('Time '+Math.floor(score)+'s',20,32);if(paused)c.fillText('Paused',W/2-40,H/2);
 frames++;if(now-report>1000){window.__arcadeRenderStats={fps:Math.round(frames*1000/(now-report)),frameMs:Math.round((now-report)/frames*10)/10};report=now;frames=0}}
requestAnimationFrame(frame);
