'use strict';
// Loaded after app.js. Only the launcher has a session token and these controls.
let installing=false, sending=false, revision=0;
const updateLabels={
  idle:'Ready to check', disabled:'Updates unavailable', checking:'Checking for updates',
  current:'Up to date', available:'Update available', downloading:'Downloading',
  staging:'Preparing update', ready:'Ready to install', activating:'Restarting',
  failed:'Update failed', rollback:'Previous version restored', confirmed:'Update installed'
};
async function refreshUpdate(){
  if(sending||inGame||page!=='settings'&&!installing)return;
  const request=++revision;
  try{
    const d=await api('update');
    if(request!==revision)return;
    const {state,current,version,progress,message}=d;
    if(state==='activating')installing=true;
    if(state==='failed'||state==='rollback')installing=false;
    const busy=installing||['checking','downloading','staging'].includes(state);
    $('update-version').textContent=[current&&'Installed '+current,
      version&&version!==current&&'Update '+version].filter(Boolean).join(' · ');
    const percent=Number.isInteger(progress)&&['downloading','staging'].includes(state)?' '+progress+'%':'';
    $('update-status').textContent=installing?'Restarting…':(message||updateLabels[state]||'Status unavailable')+percent;
    $('check-update').disabled=busy||state==='disabled'||state==='ready';
    $('stage-update').hidden=busy||state!=='available';
    $('activate-update').hidden=busy||state!=='ready';
  }catch{
    if(request===revision)$('update-status').textContent='Cannot read update status. Installed games still work offline.';
  }
}
async function requestUpdate(action){
  if(sending||installing||inGame||page!=='settings')return;
  sending=true;
  revision++;
  installing=action==='activate';
  $('update-error').textContent='';
  $('update-status').textContent=installing?'Restarting…':'Requesting update…';
  try{
    await api('update',{action});
  }catch{
    installing=false;
    $('update-error').textContent='Could not start the update. Check the connection and try again.';
  }finally{
    sending=false;
    refreshUpdate();
  }
}
$('check-update').onclick=()=>requestUpdate('check');
$('stage-update').onclick=()=>requestUpdate('stage');
$('activate-update').onclick=()=>confirm('Install system update?',
  'The console will restart now. Leave the power connected until the launcher returns.',
  ()=>requestUpdate('activate'));
setInterval(refreshUpdate,2000);

const wifiDialog=$('wifi'), password=$('wifi-password'), keys=$('wifi-keys');
let network='', wifiRevision=0;
function closeWifi(){
  wifiRevision++;
  network='';
  password.value='';
  $('networks').replaceChildren();
  $('wifi-entry').hidden=true;
  wifiDialog.close();
  $('scan-wifi').focus();
}
$('wifi-close').onclick=closeWifi;
wifiDialog.oncancel=e=>{e.preventDefault();closeWifi();};
$('scan-wifi').onclick=async()=>{
  const request=++wifiRevision;
  $('wifi-info').textContent='Looking for WPA2 Personal networks…';
  wifiDialog.showModal();
  $('wifi-close').focus();
  try{
    const d=await api('wifi',{action:'scan'});
    if(request!==wifiRevision)return;
    $('wifi-status').textContent=d.connected?'Connected to '+d.connected:'Wi-Fi disconnected';
    $('wifi-info').textContent=d.networks.length?'Choose a network':'No WPA2 Personal networks found. Close and scan again or use Ethernet.';
    for(const name of d.networks){
      const button=document.createElement('button');
      button.textContent=name+(name===d.connected?' · Connected':'');
      button.onclick=()=>enterPassword(name);
      $('networks').append(button);
    }
    $('networks').firstElementChild?.focus();
  }catch{
    if(request===wifiRevision)$('wifi-info').textContent='Scan unavailable. Try again or connect Ethernet.';
  }
};
const letters='1234567890qwertyuiopasdfghjkl-zxcvbnm,./';
const symbols=Array.from({length:94},(_,i)=>String.fromCharCode(33+i)).filter(c=>!/[a-z0-9]/i.test(c)).join('');
function enterPassword(name){
  network=name;
  $('networks').replaceChildren();
  $('wifi-info').textContent='Password for '+name+' · 8–63 characters or 64 hex digits';
  $('wifi-entry').hidden=false;
  password.value='';
  renderKeys(letters);
  keys.firstElementChild.focus();
}
function appendKey(c){if(password.value.length<64)password.value+=c;}
function renderKeys(chars){
  keys.replaceChildren();
  for(const c of chars){
    const button=document.createElement('button');
    button.textContent=c;
    button.onclick=()=>appendKey(c);
    keys.append(button);
  }
  $('wifi-case').textContent=chars===letters.toUpperCase()?'abc':'ABC';
  $('wifi-symbols').textContent=chars===symbols?'Letters':'Symbols';
}
function moveWifiRow(step){
  if(!wifiDialog.open||$('wifi-entry').hidden)return false;
  const row=[...keys.children], index=row.indexOf(document.activeElement);
  if(index>=0){
    (row[index+10*step]||$(step>0?'wifi-connect':'wifi-close')).focus();
    return true;
  }
  if(step<0&&document.activeElement.closest('#wifi-entry')){
    row.at(-1).focus();
    return true;
  }
  return false;
}
$('wifi-case').onclick=()=>renderKeys($('wifi-case').textContent==='ABC'?letters.toUpperCase():letters);
$('wifi-symbols').onclick=()=>renderKeys($('wifi-symbols').textContent==='Symbols'?symbols:letters);
$('wifi-space').onclick=()=>appendKey(' ');
$('wifi-delete').onclick=()=>{password.value=password.value.slice(0,-1);};
password.onkeydown=e=>{
  if(e.key==='Enter'){e.preventDefault();$('wifi-connect').click();}
};
$('wifi-connect').onclick=async()=>{
  if(!/^(?:[ -~]{8,63}|[a-f0-9]{64})$/i.test(password.value)){
    $('wifi-info').textContent='Use 8–63 printable ASCII characters or 64 hex digits.';
    return;
  }
  const request=++wifiRevision;
  const result=api('wifi',{action:'connect',ssid:network,password:password.value});
  password.value='';
  $('wifi-entry').hidden=true;
  $('wifi-info').textContent='Connecting… You can close this window.';
  $('wifi-close').focus();
  $('scan-wifi').disabled=true;
  try{
    const d=await result;
    $('wifi-status').textContent='Connected to '+d.connected;
    if(request===wifiRevision)$('wifi-info').textContent=$('wifi-status').textContent;
  }catch{
    $('wifi-status').textContent='Could not connect. Check the password and signal, then scan again.';
    if(request===wifiRevision)$('wifi-info').textContent=$('wifi-status').textContent;
  }finally{
    $('scan-wifi').disabled=false;
  }
};
window.settingsReady=true;
