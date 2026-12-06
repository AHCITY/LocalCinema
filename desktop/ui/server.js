"use strict";
const $=s=>document.querySelector(s);let state,dirty=false,updating=false,busy=false,keyBusy=false,toastTimer;
function toast(text){$('#toast').textContent=text;$('#toast').classList.remove('hidden');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.add('hidden'),6000);}
async function request(action,value){const r=await window.pywebview.api.request(action,value);if(!r.ok)throw Error(r.error||'Could not finish this action.');return r;}
async function action(name,value){try{return await request(name,value);}catch(e){toast(e.message);return null;}}
function page(){
  const pages={overview:'Overview',library:'Library',network:'Connection',metadata:'Movie details',
    resources:'Manage media',diagnostics:'Diagnostics',preferences:'Settings'};
  const requested=location.hash.slice(1);
  const id=Object.prototype.hasOwnProperty.call(pages,requested)?requested:'overview';
  document.querySelectorAll('[data-page]').forEach(e=>e.classList.toggle('hidden',e.dataset.page!==id));
  document.querySelectorAll('nav a').forEach(a=>{
    const selected=a.hash==='#'+id;
    a.classList.toggle('selected',selected);
    if(selected)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
  });
  $('#page-title').textContent=pages[id];
  $('#save-bar').classList.toggle('hidden',!['library','network'].includes(id));
}
function render(s,initial=false){state=s;$('#prepare-compatible').disabled=s.preparing||dirty;$('#compatibility-status').textContent=s.compatibility||'';$('#background-note').textContent=s.background?'Closing this window keeps the server in the system tray. Use Exit to stop it.':'Keep this window minimized to continue sharing. Closing will ask to stop the server.';document.querySelectorAll('.version').forEach(x=>x.textContent='v'+s.version);$('#boot').classList.add('hidden');const starting=s.owned&&!s.online&&!s.error;
const status=s.error?'Needs attention':starting?'Starting…':s.online?(s.owned?'Running':'Running separately'):'Stopped';if($('#status-text').textContent!==status)$('#status-text').textContent=status;$('#status-dot').style.background=s.error?'#ed6277':s.online?'#65c696':starting?'#ebba68':'#8b8d99';$('#status-title').textContent=s.online?'Your library is available':starting?'Getting your library ready…':'Server is stopped';$('#status-detail').textContent=s.online?'Ready to watch on your connected devices.':starting?'Large libraries may take a moment to scan.':'Choose a library folder, then start sharing.';$('#toggle-server').textContent=busy?'Please wait…':s.owned?'Stop server':'Start server';$('#toggle-server').disabled=busy||(s.online&&!s.owned);$('#toggle-server').classList.toggle('secondary',s.owned);$('#watch').disabled=!s.online;$('#metadata-tag').textContent=s.metadata?'KEY SAVED':'NOT CONFIGURED';$('#thumbnail-tag').textContent=s.thumbnails?'Thumbnail generator is available.':'FFmpeg is optional; install it to generate video thumbnails.';$('#server-error').textContent=s.error;$('#server-error').classList.toggle('hidden',!s.error);$('#library-summary').textContent=s.config.media;$('#connection-summary').textContent=s.urls[0]||s.localUrl;
for(const id of ['media','data','tools','port','autostart']){$('#'+id).disabled=s.owned||busy;if(initial||!dirty){if(id==='autostart')$('#'+id).checked=s.config[id];else $('#'+id).value=s.config[id];}}document.querySelectorAll('[data-browse],#use-default').forEach(b=>b.disabled=s.owned||busy);$('#save').hidden=true;$('#advanced-effects').checked=s.config.advancedEffects;document.body.classList.toggle('effects-off',!s.config.advancedEffects);if(s.owned)$('#save-note').textContent='Stop sharing to change folders or the port.';
const urls=JSON.stringify([s.localUrl,...s.urls]);if($('#addresses').dataset.urls!==urls){$('#addresses').dataset.urls=urls;$('#addresses').replaceChildren();for(const [url,label] of [[s.localUrl,'This computer'],...s.urls.map(x=>[x,'Home network'])]){const row=document.createElement('div');row.className='address';const text=document.createElement('div'),small=document.createElement('small'),strong=document.createElement('strong'),copy=document.createElement('button');small.textContent=label;strong.textContent=url;text.append(small,strong);copy.type='button';copy.className='quiet';copy.textContent='Copy';copy.setAttribute('aria-label','Copy '+label.toLowerCase()+' address');copy.onclick=async()=>{try{await navigator.clipboard.writeText(url);toast('Address copied.');}catch(_){toast(url);}};row.append(text,copy);$('#addresses').append(row);}}}
async function refresh(initial=false){if(updating)return;updating=true;try{render(await request('state'),initial);}catch(e){toast(e.message);}finally{updating=false;}}
let saveTimer, revision=0, writing=false;
const settingFields=['media','data','tools','port','autostart'];
function queueSave(immediate=false){
  clearTimeout(saveTimer);
  dirty=true;revision++;$('#save-note').textContent='Saving…';
  saveTimer=setTimeout(saveSettings,immediate?0:650);
}
async function saveSettings(){
  if(writing||!dirty||state.owned)return;
  if(settingFields.some(id=>!$('#'+id).checkValidity())){
    $('#save-note').textContent='Enter a valid port and folder paths.';
    return;
  }
  writing=true;
  const attempt=revision;
  const values=Object.fromEntries(settingFields.map(id=>[id,id==='autostart'?$('#'+id).checked:$('#'+id).value]));
  const result=await action('save',values);
  writing=false;
  if(attempt!==revision){saveSettings();return;}
  dirty=false;
  $('#save-note').textContent=result?'Settings saved':'Could not save. Restored the last saved settings.';
  await refresh();
}
$('#settings-form').addEventListener('input',event=>{if(settingFields.includes(event.target.id))queueSave(event.target.type==='checkbox');});
$('#settings-form').onsubmit=event=>{event.preventDefault();saveSettings();};
$('#advanced-effects').onchange=async event=>{
  const input=event.target;const requested=input.checked;input.disabled=true;
  if(!await action('save',{advancedEffects:requested}))input.checked=!requested;
  document.body.classList.toggle('effects-off',!input.checked);input.disabled=false;
  await refresh();
};
document.querySelectorAll('[data-browse]').forEach(button=>button.onclick=async()=>{
  const field=$('#'+button.dataset.browse);
  button.disabled=true;
  const result=await action('browse',field.value);
  if(result?.path){field.value=result.path;queueSave(true);}
  button.disabled=false;
});
$('#prepare-compatible').onclick=async()=>{if(dirty||writing){toast('Wait for settings to finish saving.');return;}$('#prepare-compatible').disabled=true;await action('prepare');await refresh();};
$('#use-default').onclick=async()=>{const result=await action('default');if(result?.path){$('#media').value=result.path;queueSave(true);}};
$('#toggle-server').onclick=async()=>{if(busy)return;if(dirty&&!state.owned){toast('Wait for settings to finish saving.');return;}busy=true;render(state);await action(state.owned?'stop':'start');busy=false;await refresh();setTimeout(()=>refresh(),1500);};$('#watch').onclick=()=>action('watch');$('#logs').onclick=()=>action('logs');$('#ffmpeg').onclick=()=>action('ffmpeg');$('#exit').onclick=()=>action('exit');
async function metadata(test){if(keyBusy)return;keyBusy=true;$('#save-key').disabled=$('#test-key').disabled=true;const feedback=$('#metadata-feedback');feedback.classList.remove('hidden','error');feedback.textContent=test?'Checking TMDB…':'Saving…';try{await request(test?'validate':'key',$('#tmdb-key').value);feedback.textContent=test?'Connected to TMDB successfully.':'Key saved. New metadata requests will use it automatically.';if(!test){$('#tmdb-key').value='';await refresh();}}catch(e){feedback.classList.add('error');feedback.textContent=e.message;}finally{keyBusy=false;$('#save-key').disabled=$('#test-key').disabled=false;}}
$('#metadata-form').onsubmit=e=>{e.preventDefault();metadata(false);};$('#test-key').onclick=()=>metadata(true);$('#show-key').onclick=()=>{const show=$('#tmdb-key').type==='password';$('#tmdb-key').type=show?'text':'password';$('#show-key').textContent=show?'Hide':'Show';$('#show-key').setAttribute('aria-pressed',String(show));};
addEventListener('hashchange',()=>{page();$('#page-title').focus({preventScroll:true});refreshCurrentPage(true);});
page();
window.addEventListener('pywebviewready',async()=>{
  await refresh(true);
  const dialog=$('#naming-dialog');
  if(state && !state.config.serverName){
    dialog.showModal();
    dialog.oncancel=event=>event.preventDefault();
  }
  await refreshCurrentPage(true);
  refreshUpdate().catch(()=>{});
  setInterval(()=>{if(!document.hidden)refreshUpdate().catch(()=>{});},30000);
  setInterval(async()=>{
    if(document.hidden||busy)return;
    await refresh();
    refreshCurrentPage(false);
  },5000);
});

async function clipboard(value){
  try{await navigator.clipboard.writeText(value);return true;}
  catch(_){
    const input=document.createElement('textarea');
    input.value=value;input.style.position='fixed';input.style.opacity='0';
    document.body.append(input);input.select();
    const copied=document.execCommand('copy');input.remove();return copied;
  }
}

$('#get-key').onclick=()=>action('tmdb');
$('#logs').onclick=()=>{location.hash='diagnostics';};
$('#log-folder').onclick=()=>action('logs');
$('#copy-address').onclick=async()=>{
  if(!state)return;
  const url=state.urls[0]||state.localUrl;
  toast(await clipboard(url)?'Address copied.':url);
};

$('#naming-form').onsubmit=async event=>{
  event.preventDefault();
  const message=$('#name-error');
  message.classList.add('hidden');
  try{
    await request('rename',$('#first-server-name').value);
    $('#naming-dialog').close();
    await refresh();
    if(state.config.autostart && !state.owned)await action('start');
  }catch(error){
    message.textContent=error.message;
    message.classList.remove('hidden');
  }
};
$('#rename-form').onsubmit=async event=>{
  event.preventDefault();
  const result=await action('rename',$('#rename-server').value);
  if(result){$('#rename-server').value=result.name;toast('Server name saved.');await refresh();}
};
$('#system-startup').onchange=async event=>{
  const input=event.target;
  input.disabled=true;
  const requested=input.checked;
  const result=await action('system-startup',requested);
  input.checked=result?result.enabled:!requested;
  input.disabled=false;
};

let diagnostics=[];
let displayedDiagnostics='';
function logLines(){
  const text=$('#log-search').value.toLowerCase(), level=$('#log-level').value;
  return diagnostics.filter(entry=>(!level||entry.level===level)&&
    (!text||entry.message.toLowerCase().includes(text)||entry.time.toLowerCase().includes(text)));
}
function renderLogs(){
  const filtered=logLines(), preview=filtered.map(x=>x.time+x.level+x.message).join('\n');
  if(preview===displayedDiagnostics && $('#diagnostic-log').firstChild)return;
  displayedDiagnostics=preview;
  const log=$('#diagnostic-log');
  const scroll=log.scrollTop, atEnd=log.scrollHeight-log.clientHeight-scroll<12;
  if(!filtered.length){log.textContent='No events match this view.';return;}
  const fragment=document.createDocumentFragment();
  filtered.forEach(entry=>{
    const row=document.createElement('div'),level=document.createElement('strong'),message=document.createElement('span');
    level.textContent=entry.level;
    level.dataset.level=entry.level;
    const time=document.createElement('time');time.textContent=entry.time.replace('T',' ').slice(0,19);
    message.textContent=entry.message;
    row.append(time,level,message);fragment.append(row);
  });
  log.replaceChildren(fragment);
  log.scrollTop=atEnd?log.scrollHeight:scroll;
}
$('#log-search').oninput=renderLogs;
$('#log-level').onchange=renderLogs;
$('#copy-logs').onclick=async()=>{
  const selection=window.getSelection(), log=$('#diagnostic-log');
  const selected=selection && log.contains(selection.anchorNode) && log.contains(selection.focusNode) && selection.toString();
  const value=selected||logLines().map(x=>[x.time,x.level,x.message].join('  ')).join('\n');
  if(value)toast(await clipboard(value)?'Logs copied.':'Could not copy logs.');
};
$('#export-logs').onclick=async()=>{const result=await action('export-diagnostics');if(result&&result.saved)toast('Diagnostic report exported.');};

function fileSize(bytes){
  const value=Number(bytes)||0;
  if(value>=1073741824)return (value/1073741824).toFixed(1)+' GB';
  if(value>=1048576)return (value/1048576).toFixed(1)+' MB';
  if(value>=1024)return (value/1024).toFixed(1)+' KB';
  return value+' B';
}
let changingPage=false;
let loadedProfiles=false;
let profileKey='';
async function refreshCurrentPage(first){
  if(!state||changingPage)return;
  changingPage=true;
  try{
    const page=location.hash;
    if(page==='#diagnostics'){
      const result=await request('diagnostics');
      diagnostics=result.entries;
      $('#diagnostic-system').textContent=result.platform+' · '+(result.running?'Serving':'Stopped')+
        (result.availableBytes===null?'':' · '+fileSize(result.availableBytes)+' free');
      renderLogs();
    }else if(page==='#resources'){
      const enabled=state.owned&&state.online;
      for(const id of ['rescan-main','main-order'])$('#'+id).disabled=!enabled;
      for(const id of ['choose-master','remove-master','personal-order','clear-personal-cache'])$('#'+id).disabled=!enabled||!$('#folder-profile').value;
      if(!enabled){
        loadedProfiles=false;
        $('#index-state').textContent='Start the server to manage its library.';
        return;
      }
      const {result}=await request('status');
      $('#index-state').textContent=result.indexing+' · '+result.items+' titles'+
        (result.pending?' · '+result.pending+' thumbnails queued':'')+
        ' · '+result.streamingDevices+' devices receiving media now'+
        (result.activeImports?' · '+result.activeImports+' imports in progress':'');
      if(first||!loadedProfiles){
        const profiles=(await request('profiles')).result;
        const select=$('#folder-profile'), active=select.value;
        select.replaceChildren(...profiles.map(profile=>new Option(profile.name,profile.id)));
        if(profiles.some(profile=>profile.id===active))select.value=active;
        loadedProfiles=true;
        await showMaster();
      }
    }else if(page==='#preferences'){
      if(first){
        $('#rename-server').value=state.config.serverName;
        const result=await action('system-startup');
        if(result)$('#system-startup').checked=result.enabled;
      }
      await refreshUpdate();
    }
  }catch(error){
    if(first)toast(error.message);
  }finally{changingPage=false;}
}

async function showMaster(){
  const profile=$('#folder-profile').value;
  const noProfile=!profile || !state.owned || !state.online;
  for(const id of ['choose-master','remove-master','personal-order','clear-personal-cache'])$('#'+id).disabled=noProfile;
  if(noProfile){
    $('#master-folder').textContent='Create a viewing profile before choosing a folder.';
    $('#personal-usage').textContent='';
    return;
  }
  const result=await action('personal-info',{profile});
  if(!result || profile!==$('#folder-profile').value)return;
  const {folder,usage,catalog}=result.result;
  $('#remove-master').disabled=!folder;
  const masterState=catalog.master&&catalog.master.state;
  $('#master-folder').textContent=folder?folder.path+(masterState==='offline'?' · Unavailable':(catalog.indexing?' · Indexing…':'')):'No server folder selected.';
  $('#personal-usage').textContent=fileSize(usage.uploads)+' imported · '+fileSize(usage.thumbnails+(usage.displayCache||0))+' preview cache';
}
$('#folder-profile').onchange=()=>showMaster();
$('#choose-master').onclick=async()=>{const result=await action('personal-folder-pick',$('#folder-profile').value);if(result&&result.saved){toast('Folder selected. Indexing runs in the background.');showMaster();}};
$('#remove-master').onclick=async()=>{if(await action('personal-folder-remove',$('#folder-profile').value)){toast('Folder disconnected. Original files are kept.');showMaster();}};
$('#clear-personal-cache').onclick=async()=>{if(await action('personal-cache',{profile:$('#folder-profile').value})){toast('Thumbnail cache cleared.');showMaster();}};
$('#rescan-main').onclick=async()=>{if(await action('rescan'))refreshCurrentPage(true);};

let dismissedUpdate='';
$('#server-update-badge').onclick=()=>{location.hash='preferences';refreshUpdate().catch(()=>{});};
$('#server-update-open').onclick=()=>{$('#server-update-dialog').close();location.hash='preferences';};
$('#server-update-later').onclick=()=>$('#server-update-dialog').close();
async function refreshUpdate(){
  const info=await request('update_state');
  const version=info.release&&info.release.version;
  const visible=Boolean(version);
  $('#update-status').textContent=info.message||
    (info.status==='checking'?'Checking GitHub releases…':info.status==='downloading'?'Downloading '+info.percent+'%':
      info.verified&&visible?'Update '+version+' is verified and ready.':visible?'LocalCinema '+version+' is available.':
      info.status==='current'?'You have the latest release.':'');
  $('#update-download').classList.toggle('hidden',!visible||!info.canDownload||!!info.verified||info.status==='downloading');
  $('#update-install').classList.toggle('hidden',!visible||!info.verified);
  $('#update-later').classList.toggle('hidden',!visible||version===dismissedUpdate);
  $('#server-update-badge').hidden=!visible;
  if(version&&version!==dismissedUpdate&&!document.hidden&&!document.querySelector('dialog[open]')){
    dismissedUpdate=version;$('#server-update-title').textContent='LocalCinema '+version+' is available';$('#server-update-dialog').showModal();
  }
}
for(const [id,name] of [['check-updates','update_check'],['update-page','update_page'],['update-download','update_download'],['update-install','update_install']])
  $('#'+id).onclick=async()=>{if(await action(name))await refreshUpdate();};
$('#update-later').onclick=async()=>{
  const state=await request('update_state');
  dismissedUpdate=state.release&&state.release.version;
  await refreshUpdate();
};

const sequenceDialog=$('#sequence-dialog'), sequenceList=$('#sequence-list'), sequenceFolder=$('#sequence-folder');
const sequenceStatus=$('#sequence-status');
const pageSize=80;
let sequenceKind='', sequenceProfile='', sequenceRows=[], savedRows=[], allSequenceRows=[], visibleRows=0;
let sequenceGeneration=0, draggedId=null, dropRow=null;
const thumbnails=new Map(), thumbnailRequests=[];
let thumbnailBusy=false;
const enqueueThumbnail=element=>{
  thumbnailRequests.push({target:element,id:element.dataset.id,generation:sequenceGeneration});
  fetchThumbnails();
};
const thumbnailObserver=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
  for(const entry of entries){
    if(!entry.isIntersecting)continue;
    thumbnailObserver.unobserve(entry.target);
    enqueueThumbnail(entry.target);
  }
},{root:sequenceList,rootMargin:'96px'}):null;

async function fetchThumbnails(){
  if(thumbnailBusy)return;
  thumbnailBusy=true;
  try{
    while(thumbnailRequests.length){
      const row=thumbnailRequests.shift();
      if(row.generation!==sequenceGeneration||!row.target.isConnected)continue;
      const key=sequenceKind+':'+sequenceProfile+':'+row.id;
      try{
        if(!thumbnails.has(key)){
          const {result}=await request(sequenceKind+'-thumbnail',{profile:sequenceProfile,id:row.id});
          if(thumbnails.size>=120)thumbnails.delete(thumbnails.keys().next().value);
          thumbnails.set(key,result);
        }
        if(thumbnails.get(key)&&row.target.isConnected)row.target.src=thumbnails.get(key);
      }catch(_){}
    }
  }finally{thumbnailBusy=false;}
}

function sequenceChanged(){
  return sequenceRows.length!==savedRows.length || sequenceRows.some((row,index)=>row.id!==savedRows[index].id);
}
function sequenceActions(){
  $('#sequence-undo').disabled=!sequenceChanged();
  $('#sequence-save').disabled=!sequenceChanged();
}
function loadSequenceFolder(){
  sequenceRows=allSequenceRows.filter(row=>sequenceKind==='main'||row.folder===sequenceFolder.value);
  savedRows=sequenceRows.slice();
  visibleRows=pageSize;
  renderSequence(true);
}
function sequenceButton(label, text, click){
  const control=document.createElement('button');
  control.type='button';control.className='quiet';control.textContent=text;control.setAttribute('aria-label',label);
  control.onclick=click;return control;
}
function renderSequence(reset=false){
  sequenceGeneration++;
  if(thumbnailObserver)thumbnailObserver.disconnect();
  const scroll=reset?0:sequenceList.scrollTop;
  sequenceList.replaceChildren();
  const fragment=document.createDocumentFragment();
  sequenceRows.slice(0,visibleRows).forEach((row,index)=>{
    const item=document.createElement('div');item.className='sequence-row';item.dataset.id=row.id;
    const handle=document.createElement('span');handle.className='sequence-handle';handle.textContent='⠿';
    handle.title='Drag to move';handle.draggable=true;
    handle.ondragstart=event=>{
      draggedId=row.id;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',row.id);
      if(event.dataTransfer.setDragImage)event.dataTransfer.setDragImage(item,24,24);
    };
    handle.ondragend=clearDrag;
    const number=document.createElement('span');number.className='sequence-position';number.textContent=index+1;
    const image=document.createElement('img');image.className='sequence-thumb';image.alt='';image.dataset.id=row.id;
    const title=document.createElement('div');title.className='sequence-name';
    const primary=document.createElement('strong');primary.textContent=row.title||row.name;
    const secondary=document.createElement('small');secondary.textContent=row.filename||row.name||'';
    title.append(primary,secondary);
    const up=sequenceButton('Move item '+(index+1)+' up','↑',()=>moveSequence(index,index-1,'up'));
    const down=sequenceButton('Move item '+(index+1)+' down','↓',()=>moveSequence(index,index+1,'down'));
    up.dataset.move='up';down.dataset.move='down';
    up.disabled=index===0;down.disabled=index===sequenceRows.length-1;
    item.append(handle,number,image,title,up,down);fragment.append(item);
    if(thumbnailObserver)thumbnailObserver.observe(image);
  });
  if(visibleRows<sequenceRows.length){
    const more=sequenceButton('Show more items','Show more',()=>{visibleRows+=pageSize;renderSequence();});
    more.classList.add('sequence-more');fragment.append(more);
  }
  if(!sequenceRows.length){const empty=document.createElement('p');empty.textContent='There are no media items here yet.';fragment.append(empty);}
  sequenceList.append(fragment);sequenceList.scrollTop=scroll;
  if(!thumbnailObserver)Array.from(sequenceList.querySelectorAll('img')).slice(0,12).forEach(enqueueThumbnail);
  sequenceStatus.textContent=sequenceRows.length+' items';
  sequenceActions();
}
function moveSequence(from,to,restoreFocus){
  if(from<0||to<0||to>=sequenceRows.length||to===from)return;
  const [row]=sequenceRows.splice(from,1);sequenceRows.splice(to,0,row);
  if(to>=visibleRows)visibleRows+=pageSize;
  renderSequence();
  if(restoreFocus){
    const next=sequenceList.children[to];
    const target=next.querySelector('[data-move="'+restoreFocus+'"]:not(:disabled)')||
      next.querySelector('[data-move]:not(:disabled)');
    if(target)target.focus();
  }
  sequenceStatus.textContent=(row.title||row.name)+' moved to position '+(to+1)+'.';
}
function clearDrag(){
  draggedId=null;
  if(dropRow)dropRow.classList.remove('drop-before','drop-after');
  dropRow=null;
}
sequenceList.ondragover=event=>{
  if(!draggedId)return;
  event.preventDefault();event.dataTransfer.dropEffect='move';
  const bounds=sequenceList.getBoundingClientRect();
  if(event.clientY-bounds.top<46)sequenceList.scrollTop-=13;
  if(bounds.bottom-event.clientY<46)sequenceList.scrollTop+=13;
  const target=event.target.closest('.sequence-row');
  if(dropRow)dropRow.classList.remove('drop-before','drop-after');
  dropRow=target;
  if(target){
    const rect=target.getBoundingClientRect();
    target.classList.add(event.clientY<rect.top+rect.height/2?'drop-before':'drop-after');
  }
};
sequenceList.ondrop=event=>{
  event.preventDefault();
  if(dropRow&&draggedId){
    const from=sequenceRows.findIndex(row=>row.id===draggedId);
    let to=sequenceRows.findIndex(row=>row.id===dropRow.dataset.id)+Number(dropRow.classList.contains('drop-after'));
    if(from<to)to--;
    moveSequence(from,to);
  }
  clearDrag();
};

async function openSequence(kind){
  sequenceKind=kind;
  sequenceProfile=$('#folder-profile').value;
  $('#sequence-title').textContent=kind==='main'?'Arrange Main Library':'Arrange Personal Media';
  sequenceFolder.hidden=kind==='main';
  $('#sequence-folder-label').hidden=kind==='main';
  sequenceList.replaceChildren();
  sequenceStatus.textContent='Loading media…';
  for(const id of ['sequence-save','sequence-reset','sequence-undo'])$('#'+id).disabled=true;
  sequenceDialog.showModal();
  try{
    if(kind==='main'){
      allSequenceRows=(await request('main-list')).result;
    }else{
      const catalog=(await request('personal-info',{profile:sequenceProfile})).result.catalog;
      allSequenceRows=catalog.items;
      sequenceFolder.replaceChildren(new Option('Collection root',''),...catalog.folders.map(folder=>new Option(folder,folder)));
    }
    loadSequenceFolder();
    $('#sequence-reset').disabled=false;
  }catch(error){sequenceStatus.textContent=error.message;}
}
async function saveSequence(reset=false){
  const data={profile:sequenceProfile,folder:sequenceFolder.value,ids:reset?[]:sequenceRows.map(row=>row.id)};
  await request(sequenceKind+'-order',data);
  toast(reset?'Default order restored.':'Media order saved.');
  sequenceDialog.close();
}
$('#main-order').onclick=()=>openSequence('main');
$('#personal-order').onclick=()=>openSequence('personal');
sequenceFolder.onchange=()=>loadSequenceFolder();
$('#sequence-undo').onclick=()=>{sequenceRows=savedRows.slice();renderSequence();};
$('#sequence-save').onclick=()=>saveSequence().catch(error=>{sequenceStatus.textContent=error.message;});
$('#sequence-reset').onclick=()=>saveSequence(true).catch(error=>{sequenceStatus.textContent=error.message;});
$('#sequence-close').onclick=()=>sequenceDialog.close();
sequenceDialog.onclose=()=>{sequenceGeneration++;if(thumbnailObserver)thumbnailObserver.disconnect();clearDrag();};
