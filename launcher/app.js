'use strict';
const $=id=>document.getElementById(id), input=window.ArcadeInput;
const frame=$('game-frame'), game=$('game'), dialog=$('confirm'), mapper=$('mapper');
let origin='http://127.0.0.1:8082';const menuGesture=input.gesture();
let token=null,page='library',inGame=false,prev={},lastMove=0,lastBeat=0,gameStats={},deviceStats={},mapping=null,rawProfile=null,lastPadId='',usingMouse=false,confirmAction=null,confirmCancel=null,confirmTimeout=null;
let quality=['ultra','balanced','performance'].includes(localStorage.getItem('arcade.quality'))?localStorage.getItem('arcade.quality'):'performance';
let showDiag=localStorage.getItem('arcade.diag')==='true';
const profiles=()=>{try{return JSON.parse(localStorage.getItem('arcade.controllers')||'{}')}catch{return {}}};
const saveProfile=(id,m)=>localStorage.setItem('arcade.controllers',JSON.stringify({...profiles(),[id]:m}));
const status=s=>{$('status').textContent=s};
async function api(path,data){
 const r=await fetch('/api/'+path,{...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Arcade-Token':token||''},body:JSON.stringify(data)})});
 if(!r.ok)throw Error('Request failed ('+r.status+')');return r.status===204?{}:r.json();
}
function focusables(){const scope=$('wifi').open?$('wifi'):mapper.open?mapper:dialog.open?dialog:document;return [...scope.querySelectorAll('button:not([disabled])')].filter(b=>b.getClientRects().length&&(!inGame||b.id==='back'||mapper.open||dialog.open));}
function move(delta,vertical=false){if(vertical&&moveWifiRow(delta))return;const b=focusables(),i=b.indexOf(document.activeElement);if(b.length)b[(i<0?0:(i+delta+b.length)%b.length)].focus();}
function switchPage(p){page=p;document.querySelectorAll('.page').forEach(s=>s.hidden=s.id!==p);document.querySelectorAll('[data-page]').forEach(b=>b.setAttribute('aria-current',b.dataset.page===p?'page':'false'));if(p==='settings'){refreshDisplay();refreshUpdate();}if(p==='discover'){loadCatalog();}}
function confirm(title,text,action,cancel=()=>{},ms=0){confirmAction=action;confirmCancel=cancel;$('confirm-title').textContent=title;$('confirm-description').textContent=text;dialog.showModal();$('cancel').focus();if(ms)confirmTimeout=setTimeout(()=>closeConfirm(false),ms);}
function closeConfirm(ok){if(!dialog.open)return;clearTimeout(confirmTimeout);dialog.close();const cb=ok?confirmAction:confirmCancel;confirmAction=confirmCancel=null;Promise.resolve(cb?.()).catch(e=>status(e.message));}
function gameSettings(){if(inGame)frame.contentWindow?.postMessage({type:'arcade:settings',profile:rawProfile,quality},origin);}
function play(port=8082){if(inGame||installing||$('wifi').open||dialog.open)return;origin="http://127.0.0.1:"+port;inGame=true;gameStats={};lastBeat=performance.now();game.hidden=false;frame.src=origin+'/?quality='+quality;frame.focus();renderStats();}
function home(msg){if(!inGame)return;inGame=false;frame.src='about:blank';game.hidden=true;switchPage('library');$('play').focus();if(msg)status(msg);}
function back(){if($('wifi').open)closeWifi();else if(mapper.open)endMap(false);else if(dialog.open)closeConfirm(false);else if(inGame)home();else{switchPage('library');$('play').focus();}}
document.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>switchPage(b.dataset.page));
$('play').onclick=()=>play();$('back').onclick=()=>home();frame.addEventListener('load',gameSettings);
window.addEventListener('message',e=>{if(e.origin!==origin||e.source!==frame.contentWindow||!inGame)return;const d=e.data;if(d?.type==='arcade:exit')home();if(d?.type==='arcade:ready'){lastBeat=performance.now();gameSettings();}if(d?.type==='arcade:heartbeat'){lastBeat=performance.now();gameStats={fps:Number.isFinite(d.fps)?Math.max(0,Math.min(240,d.fps)):null,renderer:typeof d.renderer==='string'?d.renderer.slice(0,160):'',size:typeof d.size==='string'?d.size.slice(0,40):'',calls:Number.isFinite(d.calls)?d.calls:null,triangles:Number.isFinite(d.triangles)?d.triangles:null,frameMs:Number.isFinite(d.frameMs)?d.frameMs:null};renderStats();}if(d?.type==='arcade:error')home('Game could not start. Try Performance quality.');});
for(const a of ['restart','shutdown'])$(a).onclick=()=>confirm(a==='restart'?'Restart console?':'Shut down console?','Confirm to proceed. Your saved scores are retained.',async()=>{await api('power',{action:a});status(a==='restart'?'Restarting…':'Shutting down…');});
$('cancel').onclick=()=>closeConfirm(false);$('confirm-action').onclick=()=>closeConfirm(true);dialog.addEventListener('cancel',e=>{e.preventDefault();closeConfirm(false);});
async function refreshDisplay(){try{const d=await api('display');$('current-mode').textContent=d.current?'Current output: '+d.current:'Display mode unavailable';document.querySelectorAll('[data-mode]').forEach(b=>b.disabled=!d.modes?.includes(b.dataset.mode));}catch(e){$('current-mode').textContent='Display unavailable';}}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=async()=>{try{await api('display',{mode:b.dataset.mode});confirm('Keep this display mode?','It will revert automatically in 15 seconds.',async()=>{await api('display-confirm',{});refreshDisplay();},async()=>{await api('display-revert',{});refreshDisplay();},15000);}catch(e){status(e.message);}});
function setQuality(q){quality=q;localStorage.setItem('arcade.quality',q);document.querySelectorAll('[data-quality]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.quality===q)));$('quality-status').textContent=({ultra:'360p internal render · lowest effects',performance:'480p internal render · reduced effects',balanced:'720p internal render · full effects'})[q];}
document.querySelectorAll('[data-quality]').forEach(b=>b.onclick=()=>setQuality(b.dataset.quality));setQuality(quality);
function renderStats(){const s=deviceStats,g=gameStats;const t=['CPU '+(s.cpu??'—')+'%'+(s.cores?.length?' ('+s.cores.join('/ ')+'%)':''),'RAM '+(s.ram??'—')+'%','Temp '+(s.temp??'—')+' °C','Power '+(s.throttle??'—'),'Display '+(s.display??'—')];$('stats').textContent=t.join(' · ');$('game-stats').hidden=!showDiag;$('game-stats').textContent=['FPS '+(g.fps??'—'),'Render '+(g.size||'—'),'GPU '+(g.renderer||'—'),'Frame '+(g.frameMs??'—')+' ms','Draws '+(g.calls??'—'),'Triangles '+(g.triangles??'—'),...t].join(' | ');}
$('diag-toggle').onclick=()=>{showDiag=!showDiag;localStorage.setItem('arcade.diag',String(showDiag));$('diag-toggle').setAttribute('aria-pressed',String(showDiag));renderStats();};
$('diag-toggle').setAttribute('aria-pressed',String(showDiag));
async function metrics(){try{deviceStats=await api('diagnostics');renderStats();}catch{}}
setInterval(metrics,2500);metrics();
let busyGames=false;
function gameButton(label,action){
 const button=document.createElement('button');
 button.textContent=label;
 button.onclick=action;
 return button;
}
async function launchGame(id){
 if(busyGames||inGame)return;
 busyGames=true;
 try{
  const {port}=await api('game-launch',{id});
  if(!Number.isInteger(port)||port<8083||port>=8147)throw Error();
  play(port);
 }catch{status('Could not open this game. Check the installation.');}
 finally{busyGames=false;}
}
function renderGames(data){
 const shelf=$('installed-games'),catalog=$('catalog');
 const current=document.activeElement?.dataset?.game;
 shelf.replaceChildren();catalog.replaceChildren();
 for(const g of data.library){
  const playButton=gameButton('Play '+g.title+' · '+g.version,()=>launchGame(g.id));
  playButton.dataset.game=g.id;
  shelf.append(playButton);
 }
 for(const g of data.games){
  const row=document.createElement('article'),title=document.createElement('h3');
  title.textContent=g.title;
  const installed=g.installed===g.version;
  const action=g.installed?'Update '+g.installed+' → ':'Download ';
  const label=installed?'Play · '+g.version:action+g.version+' · '+(g.size/1e6).toFixed(1)+' MB';
  const b=gameButton(label,()=>installed?launchGame(g.id):installGame(g));
  b.disabled=!installed&&!g.enabled;b.dataset.game=g.id;
  row.append(title,b);catalog.append(row);
  if(page==='discover'&&current===g.id)b.focus();
 }
 $('catalog-status').textContent=data.message;
}
async function loadCatalog(refresh=true){
 if(busyGames)return;
 busyGames=true;
 $('catalog-status').textContent='Checking games…';
 try{renderGames(await api(refresh?'catalog':'library'));}
 catch{$('catalog-status').textContent='Could not refresh. Try again.';}
 finally{busyGames=false;}
}
async function installGame(g){
 if(busyGames)return;
 busyGames=true;
 const message=$('catalog-status');
 message.textContent='Downloading and verifying '+g.title+'…';
 try{
  renderGames(await api('game-install',{id:g.id,version:g.version}));
  message.textContent=g.title+' '+g.version+' ready to play offline.';
 }catch{message.textContent='Download or verification failed. Previous games are unchanged.';}
 finally{busyGames=false;}
}
$('refresh').onclick=()=>loadCatalog();
loadCatalog(false);
let wizard=null,neutral=false;
const instructions={up:'Move up on your stick or D-pad',down:'Move down',left:'Move left',right:'Move right',confirm:'Press your Choose / Play button',back:'Press your Go Back button',pause:'Press your Menu / Pause button'};
function beginMap(){const p=input.pad();if(!p){status('Press a controller button first.');return;}wizard={id:p.id,map:{},index:0,baseline:Array.from(p.axes)};neutral=false;mapper.showModal();mapPrompt();$('map-cancel').focus();}
function mapPrompt(){const a=input.setup[wizard.index];$('map-progress').textContent=(wizard.index+1)+' / '+input.setup.length;$('map-step').textContent=instructions[a];$('map-raw').textContent='Waiting for input…';document.querySelectorAll('[data-control]').forEach(el=>el.classList.toggle('active',el.dataset.control===a));}
function nextMap(b){if(!wizard)return;const a=input.setup[wizard.index];if(b&&Object.values(wizard.map).some(v=>JSON.stringify(v)===JSON.stringify(b))){$('map-raw').textContent='Already used. Release and try another control.';neutral=false;return;}if(b)wizard.map[a]=b;wizard.index++;neutral=false;if(wizard.index===input.setup.length)endMap(true);else mapPrompt();}
function endMap(save){if(!wizard)return;if(save){saveProfile(wizard.id,wizard.map);rawProfile=wizard.map;status('Controller ready. Choose plays; Back returns; hold Menu to leave games.');}wizard=null;mapper.close();$('map').focus();blockUntilNeutral=true;}
let blockUntilNeutral=false,lastHealth=0;
$('map').onclick=beginMap;$('map-skip').onclick=()=>nextMap(null);$('map-cancel').onclick=()=>endMap(false);mapper.addEventListener('cancel',e=>{e.preventDefault();endMap(false);});
$('reset-map').onclick=()=>{const p=input.pad();if(p){const all=profiles();delete all[p.id];localStorage.setItem('arcade.controllers',JSON.stringify(all));rawProfile=null;status('Default mapping restored.');}};
document.addEventListener('mousemove',()=>{usingMouse=true;document.documentElement.classList.remove('controller-mode');});
document.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT'&&e.key!=='Escape')return;if(wizard&&e.key!=='Escape')return;if(['ArrowRight','ArrowDown','ArrowLeft','ArrowUp','Enter','Escape'].includes(e.key))e.preventDefault();if(e.key==='Escape')back();else if(e.key==='Enter')document.activeElement?.click();else if(['ArrowRight','ArrowDown'].includes(e.key))move(1,e.key==='ArrowDown');else if(['ArrowLeft','ArrowUp'].includes(e.key))move(-1,e.key==='ArrowUp');});
function poll(now){const p=input.pad();if((p?.id||'')!==lastPadId){lastPadId=p?.id||'';rawProfile=p?profiles()[p.id]||null:null;usingMouse=false;prev={};gameSettings();}
 $('controller-status').textContent=p?'Controller connected':'Connect a controller or use the keyboard';$('mapping-info').textContent=p?(rawProfile?'Custom mapping saved':'Using default mapping · setup recommended'):'Connect and press a controller button.';
 const next=input.read(p,rawProfile);if(Object.values(next).some(Boolean))usingMouse=false;document.documentElement.classList.toggle('controller-mode',!!p&&!usingMouse);
 if(wizard){if(!p||p.id!==wizard.id){endMap(false);status('Controller disconnected.');}else{const v=input.capture(p,wizard.baseline);if(!v)neutral=true;else if(neutral){$('map-raw').textContent=input.label(v);nextMap(v);}}}
 else if(blockUntilNeutral){if(!Object.values(next).some(Boolean))blockUntilNeutral=false;}
 else if(inGame){if(menuGesture(next.pause,now).exit||next.exit&&!prev.exit)home();else if(now-lastBeat>45000)home('The game stopped responding. Returned to Arcade.');}
 else{menuGesture(false,now);const dir=next.left||next.up?-1:next.right||next.down?1:0;if(dir&&now-lastMove>230){move(dir,next.up||next.down);lastMove=now;}if(next.confirm&&!prev.confirm)document.activeElement?.click();if(next.back&&!prev.back)back();}
 if(token&&window.settingsReady&&(!lastHealth||now-lastHealth>=5000)){lastHealth=now;api('heartbeat',{}).catch(()=>{});}
 prev=next;requestAnimationFrame(poll);}
switchPage('library');$('play').focus();api('session').then(d=>token=d.token).catch(()=>status('Local service unavailable.'));requestAnimationFrame(poll);
