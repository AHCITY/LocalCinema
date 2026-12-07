(() => {
  const $ = selector => document.querySelector(selector);
  const grid = $('#grid'), status = $('#status'), search = $('#search'), sort = $('#sort');
  const filters = $('.library-filters'), library = $('#library'), topbar = $('.topbar');
  const video = $('#video'), player = $('#player'), toast = $('#toast');
  const gate = $('#profile-gate'), profileForm = $('#profile-form');
  const pageSize = 72;
  const titleOrder = new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
  let visibleLimit = pageSize;
  let videos = [], query = '', libraryFilter = 'all', active = null, toastTimer, progress = {}, recent = {}, durations = {}, featuredId = null;
  let videoFitMode='auto', profileSettings={volume:1,fitMode:'auto'}, profileEpoch=0, profileStorageSupported=false, suppressVolumeSave=false;
  let usingCompatible=false;
  let videojsPlayer = null, videojsLoad = null, playerMode = 'uninitialized', resumeRestore = null, videoPlayerElement = null;
  let profiles = [], currentProfile = null, gateMode = 'select', selectedProfile = null, selectedAvatar='fox', lastProgressSave = 0, playbackEnded = false, playerHistory = false;
  let selectedArtworkItem = null, posterPreviewUrl = '', metadataEnriching = new Set();
  let browseReturnScroll=0, resizeTimer=0, volumeSaveTimer=0, artworkTimer=0, controlsTimer=0, preferencesQueue=Promise.resolve();
  let browseReturnFocus = null, searchTimer = 0;
  let personalView = false, personalQueue = [], personalReturnFocus = null, personalScroll = 0, mainScroll = 0;
  let libraryLoaded = false;
  let portraitTimer = 0, portraitShown = false;
  $('#library-view').after($('#personal-library-template').content);
  $('#video-wrap').append($('#personal-next-template').content);
  const personal = window.LocalCinemaPersonal({
    view: () => personalView && !active,
    player,
    playVideo: (item, queue) => openVideo(item.id, false, item, queue),
    onProfileLost: () => { if (currentProfile) invalidateProfile(); },
  });
  window.LocalCinemaImportActive = personal.importing;
  const requestedPlayer=new URLSearchParams(location.search).get('player');
  const fmtSize = n => n < 1024 ** 3 ? `${(n / 1024 ** 2).toFixed(0)} MB` : `${(n / 1024 ** 3).toFixed(1)} GB`;
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const thumbUrl = item => `/api/artwork/${item.id}?v=${item.thumbnailVersion || 0}`;
  const displayTitle = item => item.movie?.title || item.name;
  function notify(message) { toast.textContent=message; toast.classList.add('show'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>toast.classList.remove('show'),2400); }

  function supportsVideoJs8() {
    const probe=document.createElement('video');
    if(typeof Promise==='undefined'||typeof Object.assign!=='function'||!probe.canPlayType) return false;
    try { new Function('class LocalCinemaPlayerSupport {}'); }
    catch (_) { return false; }
    return Boolean(probe.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"'));
  }
  function supportsVideoJs10() {
    if(!supportsVideoJs8()||!window.customElements||!window.CSS||!CSS.supports||!('noModule' in document.createElement('script')))return false;
    try {
      new Function('class ModernPlayerSupport { #privateField=1 }; const value={...{a:1}}; return value?.a ?? 0;');
      const style=document.createElement('style'); document.head.append(style);
      try { style.sheet.insertRule('@layer localcinema-player-check {}'); } finally { style.remove(); }
      return CSS.supports('selector(:has(*))')&&CSS.supports('container-type:inline-size')&&
        CSS.supports('color','color-mix(in srgb, red 10%, blue)')&&CSS.supports('color','oklch(0.5 0.1 20)')&&
        Boolean('adoptedStyleSheets' in ShadowRoot.prototype&&typeof CSSStyleSheet.prototype.replaceSync==='function');
    } catch (_) { return false; }
  }
  const playerAssets=new Map(),playerDiagnostics=[];
  function playerDiagnostic(stage,error){const entry={stage,message:String(error?.message||error||'').slice(0,200),time:new Date().toISOString()};playerDiagnostics.push(entry);if(playerDiagnostics.length>12)playerDiagnostics.shift();console.warn('[LocalCinema player]',entry.stage,entry.message);}
  window.localCinemaPlayerStatus=()=>({engine:playerMode,requested:requestedPlayer||'auto',events:playerDiagnostics.slice()});
  function loadStylesheet(url) {
    if(playerAssets.has(url))return playerAssets.get(url);
    const pending=loadPlayerStylesheet(url).catch(error=>{playerAssets.delete(url);throw error;});
    playerAssets.set(url,pending);return pending;
  }
  function loadPlayerStylesheet(url) {
    return new Promise((resolve,reject)=>{const link=document.createElement('link');const timer=setTimeout(()=>{link.remove();reject(new Error('Player styles timed out'));},8000);link.rel='stylesheet';link.href=url;link.onload=()=>{clearTimeout(timer);resolve();};link.onerror=()=>{clearTimeout(timer);reject(new Error('Player styles unavailable'));};document.head.appendChild(link);});
  }
  function loadScript(url,module=false) {
    return new Promise((resolve,reject)=>{const script=document.createElement('script');const timer=setTimeout(()=>{script.remove();reject(new Error('Player script timed out'));},8000);script.src=url;script.async=true;if(module)script.type='module';script.onload=()=>{clearTimeout(timer);resolve();};script.onerror=()=>{clearTimeout(timer);reject(new Error('Player script unavailable'));};document.head.appendChild(script);});
  }
  async function loadVideoJs10() {
    await Promise.all([loadStylesheet('/vendor/videojs/v10/global.css'),loadStylesheet('/vendor/videojs/v10/video.css')]);
    if(!customElements.get('video-player')||!customElements.get('video-skin'))await loadScript('/vendor/videojs/v10/video.js',true);
    if(!customElements.get('video-player')||!customElements.get('video-skin'))throw new Error('Player components unavailable');
    const host=$('#video-wrap'), skin=document.createElement('video-skin');
    videoPlayerElement=document.createElement('video-player');
    videoPlayerElement.style.cssText='display:block;width:100%;height:100%;--media-object-fit:contain;--media-object-position:center center;--media-accent-color:#e50914;--media-accent-text-color:#fff';
    skin.style.cssText='display:block;width:100%;height:100%;aspect-ratio:auto';
    host.insertBefore(videoPlayerElement,video); skin.append(video); videoPlayerElement.append(skin);
    video.controls=false;
    $('#fullscreen').classList.add('hidden');
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    videojsPlayer={requestFullscreen:()=>videoPlayerElement?.requestFullscreen?.(),dispose:()=>{if(videoPlayerElement){host.insertBefore(video,videoPlayerElement);videoPlayerElement.remove();videoPlayerElement=null;}}};
    const settingsIntegrated=installVideoJs10DisplayMenu(skin);
    const container=skin.shadowRoot?.querySelector('media-container');
    if(!container)throw new Error('Player container unavailable');
    // Keep touch gestures, but use fullscreen across the entire mouse surface.
    for(const gesture of skin.shadowRoot.querySelectorAll('media-gesture[type="doubletap"]'))gesture.setAttribute('pointer','touch');
    const mouseGesture=document.createElement('media-gesture');mouseGesture.setAttribute('type','doubletap');mouseGesture.setAttribute('action','toggleFullscreen');mouseGesture.setAttribute('pointer','mouse');container.append(mouseGesture);
    const mouseTap=skin.shadowRoot.querySelector('media-gesture[type="tap"][pointer="mouse"]');mouseTap?.removeAttribute('region');
    const layout=document.createElement('style');
    layout.textContent='media-container{width:100%;height:100%;min-width:0;min-height:0;border-radius:0!important;--media-video-border-radius:0;--media-frame-border:transparent}media-container:fullscreen{width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;--media-scale:1}::slotted(video){position:absolute;inset:0;width:100%;height:100%;max-height:none;max-width:none}.video-controls{padding-bottom:env(safe-area-inset-bottom)}';
    layout.textContent+='media-container{--media-control-size:44px;--media-popover:#202020f5;--media-scale-unit:16px}.media-button:disabled,.media-button[aria-disabled=true]{display:none}.local-display-options button{min-width:44px;min-height:44px}@media(max-width:480px){.media-container{--media-scale-unit:16px}.video-controls-pip-button{display:none}}.local-player-nav{position:absolute;z-index:15;top:0;left:0;right:0;display:flex;align-items:center;gap:16px;padding:max(14px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) 20px max(16px,env(safe-area-inset-left));background:linear-gradient(#0009,transparent);pointer-events:none;opacity:0;transition:opacity .18s}.local-player-nav button{pointer-events:auto;width:44px;height:44px;display:grid;place-items:center;color:white;background:#1616169c;border:0;border-radius:50%;cursor:pointer}.local-player-nav button:focus-visible{outline:2px solid white}.local-player-nav svg{width:26px;height:26px;fill:none;stroke:currentColor;stroke-width:2}.local-player-nav span{font:600 14px system-ui;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.media-container[data-controls-visible] .local-player-nav,.local-player-nav:focus-within{opacity:1}';
    skin.shadowRoot.append(layout);
    layout.textContent+=' .lc-rotate{display:none}@media(pointer:coarse){.lc-rotate{display:grid;place-items:center;min-width:41px;height:40px;color:white;background:none;border:0;padding:3px}.lc-rotate svg{width:23px;height:23px;fill:none;stroke:currentColor;stroke-width:1.7}}';
    const errorDialog=skin.shadowRoot.querySelector('media-error-dialog');
    const errorDescription=errorDialog?.querySelector('media-dialog-description');
    const retry=errorDialog?.querySelector('media-dialog-close');
    if(errorDescription)errorDescription.textContent='Playback could not start. Try again or return to the library.';
    if(retry){
      retry.textContent='Retry';
      retry.addEventListener('click',()=>{if(video.error)queueMicrotask(retryPlayback);});
      const back=document.createElement('button');
      back.type='button';back.className='media-button media-dialog-close';back.textContent='Back to library';
      back.addEventListener('click',()=>closePlayer());
      retry.after(back);
    }
    const rotation=document.createElement('button');rotation.type='button';rotation.className='lc-rotate';
    rotation.setAttribute('aria-label','Switch portrait or landscape');
    rotation.innerHTML='<svg viewBox="0 0 24 24"><rect x="8" y="5" width="9" height="14" rx="2"/><path d="M4 13a8 8 0 0 1 4-7m-4 7-2-2m2 2 2-2m14 0a8 8 0 0 1-4 7m4-7-2 2m2-2 2 2"/></svg>';
    rotation.onclick=changeOrientation;
    const settings=skin.shadowRoot.querySelector('.video-controls-settings-button');
    const controls=skin.shadowRoot.querySelector('.video-controls');
    if(settings)settings.before(rotation);else controls?.append(rotation);
    const nav=document.createElement('div');nav.className='local-player-nav';
    nav.innerHTML='<button type="button" aria-label="Back to library"><svg viewBox="0 0 24 24"><path d="m15 18-6-6 6-6"/></svg></button><span></span>';
    nav.querySelector('span').textContent=active?displayTitle(active):'';
    nav.querySelector('button').addEventListener('click',()=>closePlayer());container.append(nav);
    // The skin's container is the fullscreen target; its local variable overrides
    // the upstream fullscreen default, which otherwise resets Crop to contain.
    container.addEventListener('fullscreenchange',()=>{applyVideoFitMode();if(document.fullscreenElement)tryLockLandscape();});
    $('#fallback-settings').classList.toggle('hidden',settingsIntegrated);
    playerMode='videojs10';
    player.dataset.engine=playerMode; applyVideoFitMode();
    restoreResumePosition();
    applyVideoFitMode();
    return videojsPlayer;
  }
  async function loadVideoJs8() {
    if(!supportsVideoJs8())throw new Error('Legacy Video.js requirements are not available');
    await loadStylesheet('/vendor/videojs/dist/video-js.min.css?v=8.24.1');
    await loadScript('/vendor/videojs/dist/video.core.min.js?v=8.24.1');
    if(!window.videojs)throw new Error('Video.js 8 did not initialize');
    video.classList.add('video-js','vjs-big-play-centered');
    videojsPlayer=window.videojs(video,{controls:true,autoplay:false,preload:'metadata',fluid:false,responsive:true,playsinline:true,persistTextTrackSettings:false,inactivityTimeout:2500});
    videojsPlayer.controlBar.fullscreenToggle.handleClick=toggleFullscreen;
    playerMode='videojs8';
    player.dataset.engine=playerMode;
    $('#fullscreen').classList.remove('hidden');
    $('#fallback-settings').classList.remove('hidden');
    video.controls=false;
    videojsPlayer.on('error',showPlaybackError);
    videojsPlayer.ready(()=>{restoreResumePosition();applyVideoFitMode();if(active)videojsPlayer.play().catch(()=>{});});
    return videojsPlayer;
  }
  function useNativePlayer() {
    const source=video.getAttribute('src'),position=video.currentTime,volume=video.volume,wasPlaying=!video.paused;
    const pendingResume=resumeRestore&&active&&resumeRestore.id===active.id?{...resumeRestore}:null;
    if(videojsPlayer){try{videojsPlayer.dispose();}catch(_){} videojsPlayer=null;}
    const host=$('#video-wrap'), wrapper=video.closest('.video-js');
    if(wrapper&&wrapper!==video&&wrapper.parentNode===host){host.insertBefore(video,wrapper);wrapper.remove();}
    else if(!video.isConnected)host.appendChild(video);
    video.classList.remove('video-js','vjs-big-play-centered','vjs-tech');
    if(videoPlayerElement?.isConnected){host.insertBefore(video,videoPlayerElement);videoPlayerElement.remove();}
    videoPlayerElement=null;
    $('#fullscreen').classList.remove('hidden');
    $('#fallback-settings').classList.remove('hidden');
    video.id='video';video.controls=true;video.volume=volume;
    if(source&&video.getAttribute('src')!==source){video.src=source;if(active)resumeRestore=pendingResume||{id:active.id,time:position||0};video.load();if(wasPlaying)video.play().catch(()=>{});}
    playerMode='native';player.dataset.engine=playerMode;applyVideoFitMode();
  }
  function loadVideoJs() {
    if(videojsLoad)return videojsLoad;
    if(playerMode==='videojs10'||(requestedPlayer==='v8'&&playerMode==='videojs8'))return Promise.resolve(videojsPlayer);
    if(playerMode==='videojs8'&&!supportsVideoJs10())return Promise.resolve(videojsPlayer);
    playerMode='loading';
    // This promise describes one attempt, never a permanent fallback decision.
    videojsLoad=(async()=>{
      if(!['v8','native'].includes(requestedPlayer)&&supportsVideoJs10()){
        if(videojsPlayer)useNativePlayer();
        try{return await loadVideoJs10();}catch(error){playerDiagnostic('videojs10 initialization',error);useNativePlayer();}
      }else if(!requestedPlayer)playerDiagnostic('capabilities','Required Video.js 10 browser APIs are unavailable.');
      if(requestedPlayer!=='native'&&supportsVideoJs8()){
        if(playerMode==='videojs8'&&videojsPlayer)return videojsPlayer;
        try{return await loadVideoJs8();}catch(error){playerDiagnostic('videojs8 initialization',error);useNativePlayer();}
      }
      useNativePlayer();return null;
    })().finally(()=>{videojsLoad=null;});
    return videojsLoad;
  }

  async function loadPreferences() {
    const expectedProfile=currentProfile?.id, epoch=profileEpoch;
    try { const r=await fetch('/api/preferences',{cache:'no-store',headers:{'X-Profile-ID':expectedProfile||''}}); if(r.ok) { const data=await r.json(); if(epoch!==profileEpoch||!currentProfile||(data.profileId&&expectedProfile!==data.profileId))return; profileStorageSupported=typeof data.profileId==='string'&&data.profileId===expectedProfile; progress=data.progress&&typeof data.progress==='object'?data.progress:{}; recent=data.recent&&typeof data.recent==='object'?data.recent:{}; durations=data.durations&&typeof data.durations==='object'?data.durations:{}; const settings=profileStorageSupported?(data.settings||{}):{}; profileSettings={volume:Number.isFinite(settings.volume)&&settings.volume>=0&&settings.volume<=1?settings.volume:1,fitMode:['auto','fit','crop','stretch'].includes(settings.fitMode)?settings.fitMode:'auto'}; videoFitMode=profileSettings.fitMode; applyVideoFitMode(); render(); } else if(r.status===409||r.status===401){invalidateProfile();} }
    catch (_) { if(epoch===profileEpoch){profileStorageSupported=false;progress={};recent={};durations={};profileSettings={volume:1,fitMode:'auto'};videoFitMode='auto';} }
  }
  async function saveProgress(force=false, finished=false) {
    if(!active || !Number.isFinite(video.currentTime)) return;
    if(!force && performance.now()-lastProgressSave<30000) return;
    lastProgressSave=performance.now();
    const profileId=currentProfile?.id, epoch=profileEpoch, id=active.id;
    const current=downloadWaiting?downloadPosition:video.currentTime;
    const position=finished||playbackEnded||current<=2?0:current;
    if(active.personal)return personal.progress(id, position);
    if(position)progress[id]=position;else delete progress[id];
    recent[id]=Date.now()/1000;
    if(Number.isFinite(video.duration)&&video.duration>0)durations[id]=video.duration;
    const update=profileStorageSupported?{progressItem:{id,seconds:position,duration:durations[id]},currentId:id}:{progress,currentId:id};
    try { await writePreferences(update,profileId,epoch); } catch (_) {}
    if(epoch!==profileEpoch||profileId!==currentProfile?.id)return;
    if(!active){renderRecent();renderFeatured();}
  }

  async function saveProfileSettings(changes,owner=currentProfile?.id,ownerEpoch=profileEpoch) {
    if(!currentProfile||owner!==currentProfile.id||ownerEpoch!==profileEpoch)return;
    profileSettings={...profileSettings,...changes};
    if(['auto','fit','crop','stretch'].includes(profileSettings.fitMode))videoFitMode=profileSettings.fitMode;
    if(!profileStorageSupported){notify('Restart the LocalCinema server to save playback settings.');return;}
    const profileId=currentProfile.id, epoch=profileEpoch;
    try { await writePreferences({settings:changes},profileId,epoch); }
    catch (_) { if(epoch===profileEpoch&&profileId===currentProfile?.id)notify('Could not save this profile’s playback setting.'); }
  }

  function writePreferences(update,profileId,epoch) {
    const body=JSON.stringify(update);
    const pending=preferencesQueue.catch(()=>{}).then(async()=>{
      if(epoch!==profileEpoch||profileId!==currentProfile?.id)return;
      const r=await fetch('/api/preferences',{method:'POST',headers:{'Content-Type':'application/json','X-Profile-ID':profileId},body,cache:'no-store',keepalive:true});
      if(r.status===401||r.status===409){if(epoch===profileEpoch)invalidateProfile();throw new Error('Profile changed');}
      if(!r.ok)throw new Error('Preferences could not be saved');
    });
    preferencesQueue=pending;return pending;
  }
  function invalidateProfile(){clearTimeout(volumeSaveTimer);profileEpoch++;currentProfile=null;libraryLoaded=false;personal.setOwner(null);progress={};recent={};durations={};profileSettings={volume:1,fitMode:'auto'};profileStorageSupported=false;active=null;video.pause();video.removeAttribute('src');video.load();player.classList.add('hidden');document.body.classList.remove('watching');topbar.removeAttribute('inert');updateView();updateProfileButton();render();showGate('select');notify('Your profile changed in another tab. Choose a profile to continue.');}

  function installVideoJs10DisplayMenu(skin) {
    const root=skin.shadowRoot;
    if(!root)return false;
    const content=root.querySelector('.media-menu-popup > .media-menu-content');
    if(!content)return false;
    if(content.querySelector('.local-display-settings'))return true;
    const style=document.createElement('style');
    style.textContent='.local-display-settings{padding:10px 12px 12px;border-top:1px solid #ffffff18}.local-display-settings strong{display:block;margin:0 0 8px;color:#c5c8c2;font:600 11px/1.3 system-ui,sans-serif}.local-display-options{display:flex;gap:4px}.local-display-options button{min-height:32px;flex:1;padding:0 7px;border:1px solid transparent;border-radius:5px;background:#ffffff0c;color:#eceee9;font:600 11px system-ui,sans-serif;cursor:pointer}.local-display-options button:hover{background:#ffffff1a}.local-display-options button[aria-pressed=true]{border-color:#e50914;background:#e5091424;color:#fff}.local-display-options button:focus-visible{outline:2px solid #fff;outline-offset:1px}';
    root.append(style);
    const section=document.createElement('section');section.className='local-display-settings';
    section.innerHTML='<strong>Display mode</strong><div class="local-display-options" role="group" aria-label="Video display mode"><button type="button" data-local-fit="auto">Auto</button><button type="button" data-local-fit="fit">Fit</button><button type="button" data-local-fit="crop">Crop</button><button type="button" data-local-fit="stretch">Stretch</button></div>';
    content.append(section);
    section.addEventListener('click',event=>{const mode=event.target.closest('[data-local-fit]')?.dataset.localFit;if(mode)selectVideoFitMode(mode);});
    syncVideoFitControls();
    return true;
  }

  function selectVideoFitMode(mode) {
    if(!['auto','fit','crop','stretch'].includes(mode))return;
    videoFitMode=mode; profileSettings.fitMode=mode; applyVideoFitMode(); saveProfileSettings({fitMode:mode});
  }

  function syncVideoFitControls() {
    document.querySelectorAll('[data-fit-mode],[data-local-fit]').forEach(button=>button.setAttribute('aria-pressed',String((button.dataset.fitMode||button.dataset.localFit)===videoFitMode)));
    const root=videoPlayerElement?.querySelector('video-skin')?.shadowRoot;
    root?.querySelectorAll('[data-local-fit]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.localFit===videoFitMode)));
  }

  function showGate(mode='select', initial=false) {
    gate.classList.toggle('initial',initial);
    $('#profile-close').classList.toggle('hidden',initial||!currentProfile);
    profileForm.classList.add('hidden'); $('#profile-list').classList.remove('hidden'); $('#profile-add').classList.toggle('hidden',initial||profiles.length===0);
    $('#profile-heading').textContent=initial?'Create your profile':"Who's watching?";
    $('#profile-description').textContent=initial?'Set a name and a 4–12 digit PIN.':'Choose a profile to continue.';
    $('#profile-error').textContent=''; gateMode=mode;
    $('#profile-list').innerHTML=profiles.map(p=>`<div class="profile-choice-card"><button class="profile-choice" type="button" data-profile="${p.id}"><img class="profile-avatar" src="/avatars/${esc(p.avatar||'fox')}.svg?v=17.0.3" alt=""><span>${esc(p.name)}</span></button><button class="profile-avatar-edit" type="button" data-edit-avatar="${p.id}">Edit avatar</button></div>`).join('');
    if (!gate.open) gate.showModal();
    if(initial && profiles.length===0) showProfileForm('setup');
    else ($('#profile-list button') || $('#profile-add')).focus();
  }

  function showProfileForm(mode, profile=null) {
    gateMode=mode; selectedProfile=profile; $('#profile-list').classList.add('hidden'); profileForm.classList.remove('hidden'); $('#profile-add').classList.add('hidden'); $('#profile-error').textContent='';
    const isLogin=mode==='login'||mode==='avatar', editAvatar=mode==='avatar'; $('#profile-name-input').parentElement.classList.toggle('hidden',isLogin);
    $('#profile-name-input').required=!isLogin; $('#profile-name-input').value=isLogin?'':($('#profile-name-input').value||'');
    $('#profile-heading').textContent=editAvatar?`Edit ${profile.name}'s avatar`:mode==='login'?`Enter ${profile.name}'s PIN`:mode==='create'?'Add a profile':'Create your profile';
    $('#profile-description').textContent=isLogin?'Enter the profile PIN to continue.':'Choose a profile name, avatar, and a 4–12 digit PIN.';
    $('#profile-submit').textContent=editAvatar?'Save avatar':mode==='login'?'Continue':'Create profile'; $('#profile-pin-input').value='';
    selectedAvatar=profile?.avatar||'fox'; $('#profile-avatar-input').value=selectedAvatar; renderAvatarPicker(!isLogin||editAvatar);
    $('#profile-back').classList.toggle('hidden',mode==='setup');
    $(isLogin ? '#profile-pin-input' : '#profile-name-input').focus();
  }

  function renderAvatarPicker(show) {
    const picker=$('#avatar-picker');picker.classList.toggle('hidden',!show);
    if(!show)return;
    picker.innerHTML=['fox','panda','cat','owl','tiger','frog','bear','rabbit'].map(name=>`<button type="button" class="avatar-option${name===selectedAvatar?' selected':''}" data-avatar="${name}" aria-label="${name}" aria-pressed="${name===selectedAvatar}"><img src="/avatars/${name}.svg?v=17.0.3" alt=""></button>`).join('');
  }

  function updateProfileButton() {
    const name=currentProfile?.name||'Profile'; $('#profile-name').textContent=name;
    $('#profile-avatar').innerHTML=`<img src="/avatars/${esc(currentProfile?.avatar||'fox')}.svg?v=17.0.3" alt="">`;
  }

  async function initializeProfiles() {
    try {
      const r=await fetch('/api/profiles',{cache:'no-store'}); const data=await r.json(); profiles=data.profiles||[];
      currentProfile=profiles.find(p=>p.id===data.currentId)||null;
      if(!currentProfile) { updateProfileButton(); showGate('select',profiles.length===0); return; }
      profileEpoch++; progress={};recent={};durations={};profileSettings={volume:1,fitMode:'auto'};videoFitMode='auto';updateProfileButton();
      personal.setOwner(currentProfile.id); await loadPreferences(); await loadActiveLibrary();
    } catch (_) { status.classList.remove('hidden'); status.classList.add('error'); status.textContent='The profile service could not be reached. Restart the server and refresh this page.'; }
  }

  async function submitProfile(event) {
    event.preventDefault();
    const button = $('#profile-submit');
    if (button.disabled) return;
    button.disabled = true;
    const isLogin=gateMode==='login'||gateMode==='avatar';
    const payload={pin:$('#profile-pin-input').value};
    if(gateMode==='avatar'||!isLogin)payload.avatar=$('#profile-avatar-input').value;
    if(!isLogin) payload.name=$('#profile-name-input').value.trim();
    if(isLogin) payload.id=selectedProfile.id;
    const route=isLogin?'/api/profile/login':gateMode==='setup'?'/api/profile/setup':'/api/profile/create';
    clearTimeout(volumeSaveTimer); await preferencesQueue.catch(()=>{}); profileEpoch++;
    $('#profile-error').textContent='';
    try {
      const r=await fetch(route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),cache:'no-store'}); const data=await r.json();
      if(!r.ok) throw new Error(data.error||'Could not open this profile.');
      currentProfile={id:data.id,name:data.name,avatar:data.avatar||payload.avatar||'fox'};
      const list=await fetch('/api/profiles',{cache:'no-store'}).then(x=>x.json()); profiles=list.profiles||[];
      profileEpoch++; progress={};recent={};durations={};profileSettings={volume:1,fitMode:'auto'};videoFitMode='auto';updateProfileButton(); gate.close();
      libraryLoaded=false;personal.setOwner(currentProfile.id); await loadPreferences(); await loadActiveLibrary();
    } catch(error) { $('#profile-error').textContent=error.message; }
    finally { button.disabled=false; }
  }

  function filteredVideos() {
    const needle=query.trim().toLocaleLowerCase();
    const list=videos.filter(item=>{
      const series=item.movie?.type==='tv';
      if ((libraryFilter==='tv'&&!series)||(libraryFilter==='movie'&&series)) return false;
      return !needle||`${displayTitle(item)} ${item.name} ${item.path}`.toLocaleLowerCase().includes(needle);
    });
    if(sort.value==='added') list.sort((a,b)=>b.modified-a.modified);
    else if(sort.value==='size') list.sort((a,b)=>b.size-a.size);
    else list.sort((a,b)=>(sort.value==='sequence' ?
      (a.sequence ?? Number.MAX_SAFE_INTEGER) - (b.sequence ?? Number.MAX_SAFE_INTEGER) : 0) ||
      titleOrder.compare(displayTitle(a),displayTitle(b)) || a.id.localeCompare(b.id));
    return list;
  }

  function showPosterFallback(poster,item) {
    if(!poster.isConnected) return;
    poster.querySelector('.poster-fallback')?.remove();
    const fallback=document.createElement('span'); fallback.className='poster-fallback';
    const title=document.createElement('strong'); title.textContent=displayTitle(item); fallback.append(title);
    poster.prepend(fallback);
  }

  function addPoster(poster,item,loading='lazy',source=thumbUrl(item)) {
    const hasArtwork=poster.classList.contains('recent-poster')?item.hasPreview:item.hasArtwork;
    source=hasArtwork?source:'';
    if((poster.dataset.artSource||'')===source)return;
    poster.dataset.artSource=source;
    poster.classList.remove('has-artwork');
    poster.querySelector('.artwork')?.remove();
    if(!source){showPosterFallback(poster,item);return;}
    const image=new Image(); image.alt=''; image.loading=loading; image.decoding='async'; image.className='artwork';
    image.onerror=()=>{if(image.isConnected){image.remove();showPosterFallback(poster,item);}};
    image.onload=()=>{if(image.isConnected)poster.classList.add('has-artwork');};
    poster.prepend(image); image.src=source;
  }

  function renderRecent() {
    const section=$('#recent-section'), shelf=$('#recent-grid');
    let items=videos.filter(v=>progress[v.id]>0&&recent[v.id]&&(!query||`${displayTitle(v)} ${v.name} ${v.path}`.toLocaleLowerCase().includes(query.toLocaleLowerCase())));
    items.sort((a,b)=>Number(recent[b.id])-Number(recent[a.id])); items=items.slice(0,6);
    shelf.replaceChildren(); section.classList.toggle('hidden',items.length===0);
    items.forEach(item=>{
      const card=document.createElement('button'); card.type='button'; card.className='recent-card'; card.dataset.resume=item.id; card.setAttribute('aria-label',`Resume ${displayTitle(item)} at ${clockTime(progress[item.id])}`);
      const art=document.createElement('span'); art.className='recent-poster';
      if(!item.hasPreview){art.classList.add('recent-fallback');const fallbackTitle=document.createElement('strong');fallbackTitle.textContent=displayTitle(item);art.append(fallbackTitle);}
      const info=document.createElement('span'); info.className='recent-info';
      const title=document.createElement('span'); title.className='recent-title'; title.textContent=displayTitle(item);
      const action=document.createElement('span'); action.className='recent-action'; action.setAttribute('aria-hidden','true');
      action.innerHTML='<svg viewBox="0 0 24 24"><path d="M9 5v14l11-7z"/></svg>';
      info.append(title); art.append(action); card.append(art,info);
      const duration=Number(durations[item.id])||(item.movie?.type==='movie'?Number(item.movie.runtime)*60:0);
      if(duration>0){const bar=document.createElement('progress');bar.className='resume-progress';bar.max=duration;bar.value=Math.min(Number(progress[item.id])||0,duration);bar.setAttribute('aria-label','Playback progress');art.append(bar);}
      card.addEventListener('click',()=>openVideo(item.id));
      shelf.append(card); addPoster(art,item,'eager',`/api/preview/${item.id}?v=${item.backdropVersion||item.thumbnailVersion||0}`);
    });
  }

  function cardMetadata(item){
    const movie=item.movie;if(!movie)return [];
    return [movie.year,movie.certification,movie.type==='tv'&&movie.seasons?`${movie.seasons} ${movie.seasons===1?'season':'seasons'}`:movie.runtime?`${movie.runtime} min`:null].filter(Boolean);
  }

  function libraryFocus(element) {
    for (const key of ['play', 'details', 'menu', 'resume']) {
      if (element.dataset[key]) return `[data-${key}="${CSS.escape(element.dataset[key])}"]`;
    }
    return element.id ? `#${CSS.escape(element.id)}` : null;
  }

  function render() {
    const focused=document.activeElement;
    const focusSelector=grid.contains(focused)||$('#recent-grid').contains(focused)||cardMenu?.contains(focused)
      ? libraryFocus(menuAnchor||focused) : null;
    closeCardMenu();
    const list=filteredVideos(); grid.innerHTML=''; $('#library-count').textContent=`${videos.length} ${videos.length===1?'title':'titles'}`;
    $('#library-more').classList.toggle('hidden',list.length<=visibleLimit);
    const countText=`${list.length} ${list.length===1?'title':'titles'}`;
    if ($('#results-count').textContent!==countText) $('#results-count').textContent=countText;
    if(!videos.length) { status.classList.add('hidden'); grid.innerHTML='<div class="empty"><strong>Your library is empty</strong><p>Add supported videos to the media folder, then choose Rescan.</p></div>'; renderRecent(); renderFeatured(); return; }
    if(!list.length) { status.classList.add('hidden'); grid.innerHTML='<div class="empty"><strong>No matches</strong><p>Try a different search or library filter.</p></div>'; renderRecent(); renderFeatured(); return; }
    status.classList.add('hidden');
    appendCards(list.slice(0,visibleLimit));
    renderRecent(); renderFeatured();
    if (focusSelector) ($(focusSelector)||library).focus({preventScroll:true});
  }

  function appendCards(items) {
    const rows=document.createElement('template');
    rows.innerHTML=items.map(item=>`<article class="card ${item.movie?'card-movie':'card-video'}" data-id="${item.id}"><button type="button" class="poster" aria-label="Play ${esc(displayTitle(item))}" data-play="${item.id}"><span class="poster-fallback"><strong>${esc(displayTitle(item))}</strong></span><span class="play-badge" aria-hidden="true"><span>▶</span></span></button><div class="file-info"><div class="title-row"><button class="title" title="${esc(displayTitle(item))}" data-details="${item.id}">${esc(displayTitle(item))}</button><button class="more" aria-haspopup="menu" aria-expanded="false" aria-label="Options for ${esc(displayTitle(item))}" data-menu="${item.id}">···</button></div><div class="metadata">${cardMetadata(item).map(value=>`<span>${esc(value)}</span>`).join('<i class="dot"></i>') }</div></div></article>`).join('');
    const firstPage=grid.childElementCount===0;
    const posters=rows.content.querySelectorAll('[data-play]');
    grid.append(rows.content);
    posters.forEach((poster,index)=>addPoster(poster,items[index],firstPage&&index<6?'eager':'lazy'));
    return posters[0];
  }

  async function scan() {
    const owner=currentProfile?.id,epoch=profileEpoch;
    $('#refresh').disabled=true; status.classList.remove('hidden','error'); status.textContent='Scanning your media folder…'; grid.innerHTML='';
    try {
      const response=await fetch('/api/library',{cache:'no-store'}); const data=await response.json();
      if(owner!==currentProfile?.id||epoch!==profileEpoch)return;
      if(!response.ok) throw new Error(data.error||'The library could not be scanned.');
      videos=data.videos||[]; libraryLoaded=true; scheduleArtworkRefresh(); chooseFeatured(); showServerName(data.serverName); render();
    } catch(error) { status.classList.remove('hidden'); status.classList.add('error'); status.textContent=error.message; }
    finally { $('#refresh').disabled=false; }
  }

  function showServerName(name){
    $('#root-label').textContent=name||'Local media library';
  }

  async function refreshLibrary(query) {
      const epoch=profileEpoch;
      try {
        const response=await fetch('/api/library?'+query,{cache:'no-store'});
        if(!response.ok)return;
        const data=await response.json();
        if(epoch!==profileEpoch||active||personalView||document.hidden||document.querySelector('dialog[open]')||cardMenu)return;
        const rows=data.videos||[];
        const libraryChanged=rows.length!==videos.length||rows.some((row,index)=>{
          const previous=videos[index];
          return row.id!==previous.id||row.modified!==previous.modified||row.sequence!==previous.sequence
            ||JSON.stringify(row.movie)!==JSON.stringify(previous.movie);
        });
        const artworkChanged=libraryChanged||rows.some((row,index)=>row.thumbnailVersion!==videos[index].thumbnailVersion
          ||row.backdropVersion!==videos[index].backdropVersion||row.hasPreview!==videos[index].hasPreview);
        videos=rows;
        showServerName(data.serverName);
        if(artworkChanged){
          chooseFeatured();
          if(libraryChanged)render();
          else{
            const byId=new Map(videos.map(item=>[item.id,item]));
            grid.querySelectorAll('[data-play]').forEach((poster,index)=>{
              addPoster(poster,byId.get(poster.dataset.play),index<6?'eager':'lazy');
            });
            $('#recent-grid').querySelectorAll('[data-resume]').forEach(card=>{
              const item=byId.get(card.dataset.resume);
              addPoster(card.querySelector('.recent-poster'),item,'eager',`/api/preview/${item.id}?v=${item.backdropVersion||item.thumbnailVersion||0}`);
            });
            renderFeatured();
          }
        }
      }catch(_){}
  }
  function scheduleArtworkRefresh(){
    clearTimeout(artworkTimer);
    if(!videos.some(v=>v.thumbnailPending))return;
    artworkTimer=setTimeout(async()=>{
      artworkTimer=0;
      if(!currentProfile||active||personalView||document.hidden)return;
      await refreshLibrary('artwork=1');
      scheduleArtworkRefresh();
    },4000);
  }

  async function liveRefresh(){
    if(!document.hidden&&currentProfile&&!active){
      if(personalView) personal.refresh();
      else if(libraryLoaded&&!artworkTimer&&!document.querySelector('dialog[open]')&&!cardMenu) await refreshLibrary('live=1');
    }
    setTimeout(liveRefresh,25000);
  }

  let cardMenu=null,menuAnchor=null;
  function closeCardMenu(restoreFocus=false){
    if(menuAnchor){menuAnchor.setAttribute('aria-expanded','false');if(restoreFocus&&menuAnchor.isConnected)menuAnchor.focus();}
    cardMenu?.remove();cardMenu=null;menuAnchor=null;
  }
  function positionCardMenu(){
    if(!cardMenu||!menuAnchor?.isConnected){closeCardMenu();return;}
    const r=menuAnchor.getBoundingClientRect(),v=window.visualViewport;
    const left=v?.offsetLeft||0,top=v?.offsetTop||0,width=v?.width||innerWidth,height=v?.height||innerHeight,pad=12;
    if(r.bottom<top||r.top>top+height){closeCardMenu();return;}
    cardMenu.style.maxHeight=`${Math.max(80,height-pad*2)}px`;
    const m=cardMenu.getBoundingClientRect();
    cardMenu.style.left=`${Math.max(left+pad,Math.min(r.right-m.width,left+width-m.width-pad))}px`;
    const below=r.bottom+8,above=r.top-m.height-8;
    cardMenu.style.top=`${Math.max(top+pad,Math.min(below+m.height<=top+height-pad?below:above,top+height-m.height-pad))}px`;
  }
  function showMenu(key,button) {
    const wasOpen=menuAnchor===button;closeCardMenu();if(wasOpen)return;
    const menu=document.createElement('div');cardMenu=menu;menuAnchor=button;menu.className='card-menu';menu.setAttribute('role','menu');menu.setAttribute('aria-label','Title options');button.setAttribute('aria-expanded','true');
    menu.innerHTML='<button role="menuitem" data-action="details">View details</button><button role="menuitem" data-action="match">Edit movie information…</button><button role="menuitem" data-action="choose">Choose poster image…</button><button role="menuitem" data-action="reset">Reset to detected artwork</button>';document.body.append(menu);positionCardMenu();menu.querySelector('button').focus();
    menu.addEventListener('keydown',event=>{const buttons=[...menu.querySelectorAll('button')],index=buttons.indexOf(document.activeElement);if(event.key==='Escape'){event.preventDefault();closeCardMenu(true);}else if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();buttons[(index+(event.key==='ArrowDown'?1:buttons.length-1))%buttons.length].focus();}else if(event.key==='Tab')closeCardMenu();});
    menu.addEventListener('click',async event=>{
      const action=event.target.dataset.action;if(!action)return;closeCardMenu(true);
      if(action==='details')openDetails(key);
      else if(action==='match')showArtworkDialog(key);
      else if(action==='choose'){showArtworkDialog(key);$('#poster-upload').click();}
      else try{const response=await fetch(`/api/poster-reset/${key}`,{method:'POST'});if(!response.ok)throw new Error();await scan();notify('Poster reset to detected artwork.');}catch(_){notify('Could not reset the poster.');}
    });
  }
  document.addEventListener('click',event=>{if(cardMenu&&!cardMenu.contains(event.target)&&!menuAnchor?.contains(event.target))closeCardMenu();});
  window.addEventListener('resize',positionCardMenu);window.addEventListener('scroll',positionCardMenu,{passive:true});
  window.visualViewport?.addEventListener('resize',positionCardMenu);

  function openDetails(key) {
    const item=videos.find(v=>v.id===key); if(!item)return;
    const movie=item.movie;
    const hasBackdrop=Boolean(movie?.backdrop&&item.hasBackdrop), hasDetailsArt=hasBackdrop||item.hasArtwork;
    const detailsArt=hasBackdrop?`/api/backdrop/${item.id}?v=${item.backdropVersion||0}`:thumbUrl(item);
    const credits=(movie?.cast||[]).map(person=>typeof person==='string'?esc(person):`${esc(person.name||'')}${person.character?` <span class="cast-character">as ${esc(person.character)}</span>`:''}`).filter(Boolean).join(' · ');
    const ageRating=movie?.certification?`${movie.certificationRegion?movie.certificationRegion+' ':''}${movie.certification}`:'';
    const meta=[movie?.year,ageRating,movie?.runtime?`${movie.runtime} min`:movie?.seasons?`${movie.seasons} seasons`:null,Number.isFinite(movie?.rating)?`TMDB ★ ${Number(movie.rating).toFixed(1)}${movie.voteCount?` (${Number(movie.voteCount).toLocaleString()} ratings)`:''}`:null].filter(Boolean).map(esc).join(' · ');
    const trailer=movie?.trailer?.key?`<a class="details-link" href="https://www.youtube.com/watch?v=${encodeURIComponent(movie.trailer.key)}" target="_blank" rel="noopener noreferrer">▶ Watch trailer ↗</a>`:'';
    $('#details-content').innerHTML=`<div class="details-art">${hasDetailsArt?`<img class="${hasBackdrop?'':'details-poster'}" src="${detailsArt}" alt="" onerror="this.style.display='none'">`:''}<div class="details-title"><span class="eyebrow">${movie?(movie.type==='tv'?'SERIES DETAILS':'MOVIE DETAILS'):'LOCAL VIDEO'}</span><h2 id="details-title">${esc(displayTitle(item))}</h2><p>${meta||esc(fmtSize(item.size))}</p></div></div><div class="details-body">${movie?.tagline?`<p class="details-tagline">${esc(movie.tagline)}</p>`:''}<p class="dialog-copy">${esc(movie?.overview||'No movie details are linked to this file yet.')}</p>${movie?.genres?.length?`<p class="details-path"><b>Genres</b> · ${movie.genres.map(esc).join(' · ')}</p>`:''}${movie?.director?`<p class="details-path"><b>Director</b> · ${esc(movie.director)}</p>`:''}${credits?`<p class="details-path"><b>Cast</b> · ${credits}</p>`:''}<div class="details-extras">${trailer}${movie?.imdbId?`<a class="details-link" href="https://www.imdb.com/title/${encodeURIComponent(movie.imdbId)}/" target="_blank" rel="noopener noreferrer">View on IMDb ↗</a>`:''}</div><p id="tmdb-enrich-status" class="details-path">${movie&&movie.metadataVersion!==2?'Updating saved TMDB details…':''}</p><p class="details-path">${esc(item.path)}</p><div class="details-actions"><button class="primary-button" data-detail-action="play">▶&nbsp; ${progress[item.id]?'Resume':'Play'}</button><button class="secondary-button" data-detail-action="match">${movie?'Change movie match':'Find movie or series info'}</button><button class="secondary-button" data-detail-action="poster">Change poster</button></div></div>`;
    $('#details-dialog').dataset.video=key;
    $('#details-dialog').showModal();
    if(movie&&movie.metadataVersion!==2&&!metadataEnriching.has(item.id))refreshCachedTmdbDetails(item);
    $('#details-content').onclick=event=>{const action=event.target.closest('[data-detail-action]')?.dataset.detailAction;if(!action)return;$('#details-dialog').close();if(action==='play')openVideo(key);else showArtworkDialog(key);};
  }

  async function refreshCachedTmdbDetails(item) {
    const key=item.id, movieId=item.movie.id, type=item.movie.type;
    metadataEnriching.add(key);
    try {
      const response=await fetch('/api/tmdb/select',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:key,movieId,type}),cache:'no-store'});
      const data=await response.json();
      if(!response.ok||data.movie?.metadataVersion!==2)throw new Error(data.error||'Restart LocalCinema to load expanded TMDB details.');
      if(item.movie?.id!==movieId||item.movie?.type!==type)return;
      item.movie=data.movie; item.hasArtwork=Boolean(data.hasPoster||item.hasArtwork); item.hasBackdrop=Boolean(data.hasBackdrop||item.hasBackdrop);
      if($('#details-dialog').open&&$('#details-dialog').dataset.video===key)openDetails(key);
    } catch(error) {
      const message=$('#tmdb-enrich-status'); if($('#details-dialog').open&&$('#details-dialog').dataset.video===key&&message)message.textContent=`Saved details shown · ${error.message}`;
    } finally { metadataEnriching.delete(key); }
  }

  function showArtworkDialog(key) {
    const item=videos.find(v=>v.id===key); if(!item)return;
    selectedArtworkItem=item; $('#art-title').textContent=item.movie?'Update artwork and movie details':'Update artwork';
    $('#art-description').textContent=item.movie?`Matched to ${item.movie.title}${item.movie.year?' ('+item.movie.year+')':''}. Search if this match is wrong, or add your own poster.`:'Search TMDB and choose the correct match, or add your own poster. TMDB lookup is optional.';
    const {query:suggested,year}=suggestMetadata(item.filename);
    $('#tmdb-query').value=suggested; $('#tmdb-results').replaceChildren(); $('#poster-preview').classList.add('hidden');
    $('#tmdb-status').textContent=likelyNonMovie(item.filename)?'This filename looks like a personal video or screen recording. Confirm any movie result before applying it.':'Searches run only when you press Search.';
    $('#art-dialog').showModal();
  }

  function suggestMetadata(filename) {
    const stem=filename.replace(/\.[^.]+$/,''); const year=stem.match(/(?:^|[\s._(\[])((?:19|20)\d{2})(?=$|[\s._)\]])/)?.[1]||'';
    let query=year?stem.slice(0,stem.search(/(?:^|[\s._(\[])(?:19|20)\d{2}(?=$|[\s._)\]])/)):stem;
    query=query.replace(/[._]+/g,' ').replace(/\[[^\]]*\]|\([^)]*\)/g,' ').replace(/\s+/g,' ').trim().replace(/\s+(2160p|1080p|720p|480p|4k|bluray|blu-ray|web[ ._-]?dl|webrip|hdtv|x26[45]|h26[45]|hevc|av1).*$/i,'').trim();
    return {query,year};
  }
  function likelyNonMovie(name) { return /(screen recording|screencast|desktop|gameplay|capture|tutorial|meeting|lecture|webcam|recording)/i.test(name); }

  async function searchTmdb(refresh=false) {
    if(!selectedArtworkItem)return; const query=$('#tmdb-query').value.trim();
    if(query.length<2){$('#tmdb-status').textContent='Enter at least two letters.';return;}
    $('#tmdb-search').disabled=true; $('#tmdb-status').textContent='Searching TMDB…'; $('#tmdb-results').replaceChildren();
    try {
      const response=await fetch('/api/tmdb/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:selectedArtworkItem.id,query,refresh}),cache:'no-store'});
      const data=await response.json(); if(!response.ok)throw new Error(data.error||'TMDB search failed.');
      if(!data.results?.length){$('#tmdb-status').textContent='No results. Try another title or choose a poster image.';return;}
      $('#tmdb-status').textContent=`${data.results.length} possible ${data.results.length===1?'match':'matches'} · choose the right title`;
      $('#tmdb-results').innerHTML=data.results.map(movie=>`<button class="tmdb-result" data-movieid="${Number(movie.id)}" data-mediatype="${movie.type==='tv'?'tv':'movie'}"><span class="tmdb-result-poster">${movie.poster?`<img src="https://image.tmdb.org/t/p/w185${esc(movie.poster)}" alt="" loading="lazy">`:'<span>No poster</span>'}</span><span class="tmdb-result-copy"><strong>${esc(movie.title)}</strong><small>${movie.type==='tv'?'Series':'Movie'}${movie.year?' · '+esc(movie.year):' · Release year unknown'}${Number.isFinite(movie.rating)?` · ★ ${Number(movie.rating).toFixed(1)}`:''}</small><span>${esc(movie.overview||'No overview available.')}</span></span><span class="tmdb-pick">Use match</span></button>`).join('');
    } catch(error) { $('#tmdb-status').textContent=error.message; }
    finally { $('#tmdb-search').disabled=false; }
  }

  async function selectTmdb(movieId,type) {
    if(!selectedArtworkItem)return; $('#tmdb-status').textContent='Saving movie details and artwork…'; $('#tmdb-search').disabled=true;
    try {
      const response=await fetch('/api/tmdb/select',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:selectedArtworkItem.id,movieId,type}),cache:'no-store'});
      const data=await response.json();if(!response.ok)throw new Error(data.error||'Could not save this match.');
      $('#art-dialog').close();await scan();notify('Movie details updated.');
    } catch(error) { $('#tmdb-status').textContent=error.message; }
    finally { $('#tmdb-search').disabled=false; }
  }

  async function saveCustomPoster() {
    const file=$('#poster-upload').files[0]; if(!file||!selectedArtworkItem)return;
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8*1024*1024){$('#tmdb-status').textContent='Choose a JPG, PNG, or WebP image under 8 MB.';return;}
    $('#poster-save').disabled=true;
    try {const response=await fetch(`/api/thumbnail/${selectedArtworkItem.id}`,{method:'POST',headers:{'Content-Type':file.type},body:file});const data=await response.json();if(!response.ok)throw new Error(data.error||'Could not save poster.');$('#art-dialog').close();$('#poster-upload').value='';await scan();notify('Custom poster saved.');}
    catch(error){$('#tmdb-status').textContent=error.message;}
    finally{$('#poster-save').disabled=false;}
  }

  function chooseFeatured() {
    const backdrops=videos.filter(v=>v.hasBackdrop);
    const pool=backdrops.length?backdrops:videos.filter(v=>v.hasPreview);
    if (pool.some(v=>v.id===featuredId)) return;
    const selected=pool.length?pool[Math.floor(Math.random()*pool.length)]:null;
    featuredId=selected?.id||null;
  }
  function renderFeatured() {
    const featured=$('#featured'); const item=!query.trim()&&videos.find(v=>v.id===featuredId);
    if(!item){featured.classList.add('hidden');return;}
    const image=$('#featured-art'), source=item.hasBackdrop?`/api/backdrop/${item.id}?v=${item.backdropVersion||0}`:`/api/preview/${item.id}?v=${item.thumbnailVersion||0}`;
    if (image.getAttribute('src')!==source) image.src=source;
    $('#featured-title').textContent=displayTitle(item);
    const meta=cardMetadata(item);
    if(Number.isFinite(item.movie?.rating))meta.push(`TMDB ★ ${item.movie.rating.toFixed(1)}`);
    $('#featured-meta').textContent=meta.join('  ·  ');
    $('#featured-overview').textContent=item.movie?.overview||''; $('#featured-play').textContent=progress[item.id]?'▶  Resume':'▶  Play';
    $('#featured-play').onclick=()=>openVideo(item.id); $('#featured-details').onclick=()=>openDetails(item.id); featured.classList.remove('hidden');
  }

  function updateView() {
    $('#library-view').hidden = personalView;
    $('#personal-library').hidden = !personalView || Boolean(active);
    const link = $('.personal-nav');
    if (personalView) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
    topbar.classList.toggle('personal-active', personalView);
  }

  async function loadActiveLibrary() {
    if (!currentProfile) return;
    if (personalView) return personal.enter();
    if (!libraryLoaded) return scan();
  }

  function routeLibrary(focus = false) {
    const next = location.hash === '#personal' || location.hash === '#personal-watch';
    if (next === personalView) return;
    if (personalView) {
      personalScroll = window.scrollY;
      personal.leave();
    } else mainScroll = window.scrollY;
    personalView = next;
    updateView();
    const target = next ? $('#personal-library') : $('#library-view');
    if(effectsEnabled() && typeof target.animate==='function')target.animate(
      [{opacity:.58,transform:'translateY(3px)'},{opacity:1,transform:'translateY(0)'}],{duration:205,easing:'ease-out'});
    loadActiveLibrary();
    if (focus) {
      (next ? $('#personal-title') : library).focus({preventScroll: true});
      requestAnimationFrame(() => window.scrollTo(0, next ? personalScroll : mainScroll));
    }
  }

  function openVideo(key,restoreHistory=false,personalItem=null,queue=null,replaceHistory=false) {
    closeCardMenu();
    const item=personalItem ? {...personalItem, personal:true, path:personalItem.name, name:personalItem.title||personalItem.name} : videos.find(v=>v.id===key);
    if(!item)return;
    personal.cancelNext();
    personalQueue = queue || [];
    const position = Number(item.personal ? item.position : progress[key]) || 0;
    if(!active){
      browseReturnScroll=window.scrollY;
      personalReturnFocus=item.personal ? document.activeElement : null;
      browseReturnFocus=item.personal ? null : libraryFocus(document.activeElement);
    }
    if(restoreHistory) playerHistory=true;
    else {
      const change = replaceHistory ? 'replaceState' : 'pushState';
      history[change]({localCinemaPlayer:key,personal:Boolean(item.personal)},'',item.personal?'#personal-watch':'#watch');
      playerHistory=true;
    }
    if(active && !playbackEnded)saveProgress(true);
    clearTimeout(portraitTimer); portraitShown=false; $('#portrait-hint').classList.add('hidden');
    $('#portrait-hint').textContent='Turn your device sideways for a wider picture';
    clearTimeout(downloadTimer);downloadWaiting=false;downloadEdge=-1;downloadPosition=position;downloadWantsPlay=true;
    $('#download-status').textContent='';$('#player-loading span:last-child').textContent='Loading video…';
    usingCompatible=false;active=item;const skinTitle=videoPlayerElement?.querySelector('video-skin')?.shadowRoot?.querySelector('.local-player-nav span');if(skinTitle)skinTitle.textContent=displayTitle(item); $('#playing-title').textContent=displayTitle(item); $('#playing-file').textContent=item.path; $('#video-error').classList.add('hidden');
    $('#library-view').classList.add('hidden'); updateView(); player.classList.remove('hidden'); document.body.classList.add('watching'); video.dataset.lastSave='0'; lastProgressSave=0; playbackEnded=false;
    topbar.setAttribute('inert','');
    player.focus({preventScroll:true});
    $('#player-loading').classList.remove('hidden');
    resumeRestore={id:key,time:position};
    suppressVolumeSave=true;video.muted=false;video.playbackRate=1;video.volume=profileSettings.volume;setTimeout(()=>{suppressVolumeSave=false;},0);
    video.controls=!videojsPlayer;
    const start=()=>{
      if(active!==item)return;
      if(partialVideo()&&!item.download.ready){downloadWaiting=true;video.removeAttribute('src');video.load();$('#player-loading span:last-child').textContent=item.download.message||'Video not ready for playback yet';}
      else {video.src=item.personal ? personal.original(item) : `/media/${encodeURIComponent(key)}`; video.load();}
      startDownloadPolling();
      video.play().catch(()=>{});
    };
    syncViewport();updatePortraitHint();tryLockLandscape();
    if(playerMode==='videojs10')start();
    else loadVideoJs().then(start);
    revealPlayerNavigation();
  }
  let downloadTimer,downloadWaiting=false,downloadEdge=-1,downloadPosition=0,downloadWantsPlay=true;
  function partialVideo(){return active?.download && !active.download.complete;}
  function waitForDownload(){
    if(!partialVideo())return false;
    downloadPosition=Number.isFinite(video.currentTime)&&video.currentTime>0?video.currentTime:(resumeRestore?.time||downloadPosition);
    downloadEdge=Number(active.download.playableSeconds)||0;downloadWaiting=true;
    $('#player-loading').classList.remove('hidden');$('#player-loading span:last-child').textContent='Waiting for more video data…';
    $('#video-error').classList.add('hidden');return true;
  }
  function startDownloadPolling(){
    clearTimeout(downloadTimer);if(!active?.download||active.download.complete)return;
    const key=active.id,epoch=profileEpoch,profile=currentProfile?.id;
    downloadTimer=setTimeout(async()=>{
      try{
        const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),8000);let response;try{response=await fetch(`/api/download/${key}`,{cache:'no-store',signal:controller.signal});}finally{clearTimeout(timeout);}
        if(!response.ok)throw new Error();const state=await response.json();
        if(active?.id!==key||epoch!==profileEpoch||profile!==currentProfile?.id)return;
        active.download=state;let label=Number.isFinite(state.progress)?`Downloading — ${state.progress}%`:(state.message||'Waiting for more video data…');
        if(Number.isFinite(state.playableSeconds))label+=` · Playable up to ${clockTime(state.playableSeconds)}`;
        $('#download-status').textContent=state.complete?'':label;
        if(downloadWaiting&&downloadWantsPlay&&(state.complete||(state.ready&&state.playableSeconds>downloadPosition+2&&state.playableSeconds>downloadEdge))){
          if(state.complete&&Number.isFinite(video.duration)&&downloadPosition>=video.duration-.5){downloadWaiting=false;playbackEnded=true;await saveProgress(true,true);$('#player-loading').classList.add('hidden');return;}
          downloadWaiting=false;resumeRestore={id:key,time:downloadPosition};video.src=`/media/${key}`;video.load();video.play().catch(()=>{});
        }
      }catch(_){if(active?.id===key)$('#download-status').textContent='Waiting for the server or download…';}
      if(active?.id===key&&epoch===profileEpoch)startDownloadPolling();
    },3000);
  }
  video.addEventListener('seeking',()=>{if(partialVideo()&&Number.isFinite(active.download.playableSeconds)&&video.currentTime>active.download.playableSeconds)video.currentTime=Math.max(0,active.download.playableSeconds-.25);});
  video.addEventListener('play',()=>{downloadWantsPlay=true;if(downloadWaiting&&!partialVideo()){downloadWaiting=false;resumeRestore={id:active.id,time:downloadPosition};video.src=`/media/${active.id}`;video.load();}});
  video.addEventListener('pause',()=>{if(!downloadWaiting&&!video.error)downloadWantsPlay=false;});
  function retryPlayback(){
    if(!active)return;
    const source=video.getAttribute('src');
    if(!source)return;
    resumeRestore={id:active.id,time:video.currentTime||Number(active.position)||Number(progress[active.id])||0};
    $('#video-error').classList.add('hidden');
    $('#player-loading').classList.remove('hidden');
    video.src=source;
    video.load();
    video.play().catch(()=>{});
  }
  function showPlaybackError() {
    if(!active)return;
    if(waitForDownload())return;
    $('#player-loading').classList.add('hidden');
    const code=video.error?.code;
    const diagnostic=video.error?.message;
    playerDiagnostic('media playback', String(diagnostic || 'Media error '+code).replace(/https?:\/\/[^\s]+/g,'[server]'));
    if(playerMode==='videojs10')return;
    const message=code===2?'The connection to this media file was interrupted. Check the server and local network, then try again.':
      code===3||code===4?'This device cannot decode this file’s video or audio codec. LocalCinema keeps the original file unchanged; try an MP4 encoded with H.264 video and AAC audio, or play it on another device.':
      'Playback could not start. Check that the media file is available and try again.';
    const box=$('#video-error');
    if(!box.classList.contains('hidden'))return;
    if(document.fullscreenElement && document.fullscreenElement!==player)document.exitFullscreen().catch(()=>{});
    const heading=document.createElement('strong');heading.textContent='Something went wrong';
    const help=document.createElement('p');help.textContent=message;
    const retry=document.createElement('button');retry.className='primary-button';retry.textContent='Retry';
    retry.onclick=retryPlayback;
    box.replaceChildren(heading,help,retry);box.classList.remove('hidden');
    if(!active.personal && (code===3||code===4)&&!usingCompatible){const key=active.id,epoch=profileEpoch;fetch('/api/compatibility/'+key,{cache:'no-store'}).then(r=>r.ok?r.json():null).then(state=>{
      if(!state?.ready||active?.id!==key||epoch!==profileEpoch||usingCompatible)return;
      const button=document.createElement('button');button.className='secondary-button';button.textContent='Use compatible copy';button.onclick=()=>{if(active?.id!==key)return;usingCompatible=true;resumeRestore={id:key,time:video.currentTime||Number(progress[key])||0};box.classList.add('hidden');video.src='/media/'+key+'?compatible=1';video.load();video.play().catch(()=>{});};box.append(document.createElement('br'),button);
    }).catch(()=>{});}

  }
  function restoreResumePosition() {
    if(!active||!resumeRestore||resumeRestore.id!==active.id||!Number.isFinite(video.duration))return;
    const saved=resumeRestore.time;
    if(saved>0&&saved<video.duration){if(Math.abs(video.currentTime-saved)>2)try{video.currentTime=saved;}catch(_){} if(Math.abs(video.currentTime-saved)<=2)resumeRestore=null;}
    else resumeRestore=null;
  }
  video.addEventListener('loadedmetadata',()=>{
    if(!active)return;
    if(active.personal && Number.isFinite(video.duration) && video.duration>0 && video.duration<1){
      $('#playing-file').textContent=active.path+' · '+video.duration.toFixed(2)+' seconds';
    }
    restoreResumePosition();video.play().catch(()=>{});
  });
  video.addEventListener('waiting',()=>{if(active)$('#player-loading').classList.remove('hidden');});
  video.addEventListener('playing',()=>$('#player-loading').classList.add('hidden'));
  video.addEventListener('canplay',()=>{$('#player-loading').classList.add('hidden');restoreResumePosition();});
  video.addEventListener('playing',restoreResumePosition);
  video.addEventListener('error',showPlaybackError);
  async function closePlayer(fromHistory=false) {
    clearTimeout(downloadTimer);
    clearTimeout(portraitTimer);$('#portrait-hint').classList.add('hidden');
    if(!active)return;
    personal.cancelNext();
    clearTimeout(volumeSaveTimer);clearTimeout(controlsTimer);
    const saved=saveProgress(true);saveProfileSettings({volume:video.volume});
    active=null;downloadWaiting=false;video.pause();resumeRestore=null;
    if(document.fullscreenElement)try{document.exitFullscreen().catch(()=>{});}catch(_){}
    if(video.webkitDisplayingFullscreen&&video.webkitExitFullscreen)try{video.webkitExitFullscreen();}catch(_){}
    try{screen.orientation?.unlock?.();}catch(_){}
    video.removeAttribute('src');video.load();$('#player-loading').classList.add('hidden');$('#video-error').classList.add('hidden');
    player.classList.add('hidden');document.body.classList.remove('watching');$('#library-view').classList.remove('hidden');updateView();
    topbar.removeAttribute('inert');
    setFallbackSettings(false);
    if(playerHistory&&!fromHistory){playerHistory=false;history.back();}else if(fromHistory)playerHistory=false;
    render();
    const control=browseReturnFocus && $(browseReturnFocus);
    const target=personalView ? personalReturnFocus : control;
    (target?.getClientRects().length ? target : personalView ? $('#personal-title') : library).focus({preventScroll:true});
    requestAnimationFrame(()=>window.scrollTo({top:browseReturnScroll,behavior:'auto'}));
    await saved;
  }
  window.addEventListener('popstate',async event=>{
    if(active&&!event.state?.localCinemaPlayer)await closePlayer(true);
    routeLibrary(true);
    if(!active&&event.state?.localCinemaPlayer){
      const id = event.state.localCinemaPlayer;
      const item = event.state.personal ? personal.find(id) : null;
      if(!event.state.personal || item)openVideo(id,true,item,item ? personal.queue() : null);
    }
  });
  window.addEventListener('hashchange',()=>{ if(!active)routeLibrary(true); });
  $('.personal-nav').setAttribute('href','#personal');
  $('.nav-current').addEventListener('click',event=>{
    if(!personalView||active||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    event.preventDefault();history.pushState(null,'',location.pathname+location.search);routeLibrary(true);
  });
  $('.brand').addEventListener('click',event=>{
    if(active||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    event.preventDefault();
    if(personalView){history.pushState(null,'',location.pathname+location.search);routeLibrary(true);}
    else window.scrollTo(0,0);
  });
  $('.nav a[href="#library"]').addEventListener('click',event=>{
    if(!personalView||active)return;
    event.preventDefault();history.pushState(null,'','#library');routeLibrary(true);
  });
  async function toggleFullscreen() {
    const target=player;
    try {
      if(document.fullscreenElement){await document.exitFullscreen();return;}
      if(video.webkitDisplayingFullscreen&&video.webkitExitFullscreen){video.webkitExitFullscreen();return;}
      if(target.requestFullscreen){await target.requestFullscreen();return;}
      if(videojsPlayer&&videojsPlayer.requestFullscreen){await videojsPlayer.requestFullscreen();return;}
      if(video.webkitEnterFullscreen){video.webkitEnterFullscreen();return;}
      notify('Fullscreen is not available in this browser.');
    } catch(_) {
      if(video.webkitEnterFullscreen)try{video.webkitEnterFullscreen();return;}catch(__){}
      notify('Fullscreen could not be opened in this browser.');
    }
  }
  function applyVideoFitMode() {
    const box=videoPlayerElement?.querySelector('video-skin')?.shadowRoot?.querySelector('media-container')||$('#video-wrap'), rect=box.getBoundingClientRect(), sourceRatio=video.videoWidth&&video.videoHeight?video.videoWidth/video.videoHeight:0, viewportRatio=rect.width&&rect.height?rect.width/rect.height:0;
    const autoCanFill=sourceRatio&&viewportRatio&&Math.min(sourceRatio/viewportRatio,viewportRatio/sourceRatio)>=0.94;
    const fit=videoFitMode==='crop'?'cover':videoFitMode==='stretch'?'fill':videoFitMode==='auto'&&autoCanFill?'cover':'contain';
    video.style.objectFit=fit;box.style.setProperty('--media-object-fit',fit);
    videoPlayerElement?.style.setProperty('--media-object-fit',fit);
    videoPlayerElement?.querySelector('video-skin')?.style.setProperty('--media-object-fit',fit);
    syncVideoFitControls();
  }

  function effectsEnabled(){
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)return false;
    try { return localStorage.getItem('lc-advanced-effects')!=='off'; } catch (_) { return true; }
  }
  const effectsToggle=$('#advanced-effects');
  const motionPreference=matchMedia('(prefers-reduced-motion: reduce)');
  function syncEffects(){
    effectsToggle.checked=effectsEnabled();
    effectsToggle.disabled=motionPreference.matches;
    $('#viewer-motion-note').textContent=motionPreference.matches?
      'Reduced motion is enabled on this device.':'This preference applies on this device.';
    document.body.classList.toggle('effects-off',!effectsToggle.checked);
  }
  syncEffects();
  motionPreference.addEventListener?.('change',syncEffects);
  effectsToggle.addEventListener('change',()=>{
    try { localStorage.setItem('lc-advanced-effects',effectsToggle.checked?'on':'off'); } catch (_) {}
    document.body.classList.toggle('effects-off',!effectsToggle.checked);
  });
  const viewerSettings=$('#viewer-settings');
  const settingsButton=document.createElement('button');
  settingsButton.type='button';
  settingsButton.className='icon-button';
  settingsButton.textContent='Settings';
  settingsButton.setAttribute('aria-haspopup','dialog');
  settingsButton.setAttribute('aria-controls','viewer-settings');
  $('.top-actions').insertBefore(settingsButton,$('#profile-button'));
  const viewerVolume=$('#viewer-volume');
  const syncVolumeLabel=()=>{$('#viewer-volume-value').value=Math.round(Number(viewerVolume.value)*100)+'%';};
  settingsButton.onclick=()=>{
    viewerVolume.value=profileSettings.volume;
    syncVolumeLabel();
    $('#viewer-fit').value=profileSettings.fitMode;
    viewerVolume.disabled=$('#viewer-fit').disabled=!currentProfile;
    viewerSettings.showModal();
  };
  $('#viewer-settings-close').onclick=()=>viewerSettings.close();
  viewerVolume.addEventListener('input',syncVolumeLabel);
  viewerVolume.addEventListener('change',event=>saveProfileSettings({volume:Number(event.target.value)}));
  $('#viewer-fit').addEventListener('change',event=>selectVideoFitMode(event.target.value));
  function updatePortraitHint(){
    const hint=$('#portrait-hint');
    if(!active||!matchMedia('(max-width: 700px) and (orientation: portrait)').matches){
      clearTimeout(portraitTimer);hint.classList.add('hidden');return;
    }
    if(portraitShown)return;
    portraitShown=true;hint.classList.remove('hidden');
    portraitTimer=setTimeout(()=>{
      if(effectsEnabled() && hint.animate)hint.animate([{opacity:1},{opacity:0}],{duration:180}).finished.then(()=>hint.classList.add('hidden')).catch(()=>{});
      else hint.classList.add('hidden');
    },5000);
  }
  async function changeOrientation(){
    const selected=matchMedia('(orientation: portrait)').matches?'landscape':'portrait';
    try {
      if(!document.fullscreenElement && player.requestFullscreen)await player.requestFullscreen();
      if(!screen.orientation?.lock)throw new Error();
      await screen.orientation.lock(selected);
      syncViewport();
    } catch (_) {
      const hint=$('#portrait-hint');
      hint.textContent='Rotate your device to change the view.';
      hint.classList.remove('hidden');
      clearTimeout(portraitTimer);portraitTimer=setTimeout(()=>hint.classList.add('hidden'),3500);
    }
  }
  function tryLockLandscape(){updatePortraitHint();}
  function syncViewport(){if(!active)return;const height=document.fullscreenElement?window.innerHeight:(window.visualViewport?.height||window.innerHeight);player.style.setProperty('--player-viewport-height',`${height}px`);applyVideoFitMode();updatePortraitHint();}

  $('#profile-button').addEventListener('click',async()=>{if(active)await closePlayer();showGate('select');});
  function setFallbackSettings(open, returnFocus=false) {
    const menu=$('#fallback-settings-menu'), button=$('#fallback-settings');
    menu.classList.toggle('hidden',!open);
    button.setAttribute('aria-expanded',String(open));
    if (open) (menu.querySelector('[aria-pressed="true"]')||menu.querySelector('button')).focus();
    else if (returnFocus) button.focus();
  }
  $('#fallback-settings').addEventListener('click',()=>setFallbackSettings($('#fallback-settings-menu').classList.contains('hidden')));
  $('#fallback-settings-menu').addEventListener('click',event=>{const mode=event.target.closest('[data-fit-mode]')?.dataset.fitMode;if(mode){selectVideoFitMode(mode);setFallbackSettings(false,true);}});
  window.addEventListener('resize',()=>{cancelAnimationFrame(resizeTimer);resizeTimer=requestAnimationFrame(syncViewport);});
  window.visualViewport?.addEventListener('resize',syncViewport);window.visualViewport?.addEventListener('scroll',syncViewport);
  screen.orientation?.addEventListener?.('change',syncViewport);
  document.addEventListener('fullscreenchange',()=>{const full=!!document.fullscreenElement;player.classList.toggle('is-browser-fullscreen',full);$('#fullscreen').setAttribute('aria-label',full?'Exit fullscreen':'Enter fullscreen');$('#fullscreen').title=full?'Exit fullscreen':'Enter fullscreen';if(playerMode==='videojs8'&&videojsPlayer?.isFullscreen&&videojsPlayer.isFullscreen()!==full)videojsPlayer.isFullscreen(full);syncViewport();if(full)tryLockLandscape();});
  document.addEventListener('fullscreenerror',()=>notify('Fullscreen is not available in this browser.'));
  video.addEventListener('volumechange',()=>{if(!active||suppressVolumeSave)return;const volume=Math.max(0,Math.min(1,video.volume));if(Math.abs(volume-(profileSettings.volume??1))<.005)return;profileSettings.volume=volume;const owner=currentProfile?.id,epoch=profileEpoch;clearTimeout(volumeSaveTimer);volumeSaveTimer=setTimeout(()=>saveProfileSettings({volume},owner,epoch),300);});
  video.addEventListener('loadedmetadata',applyVideoFitMode);
  video.addEventListener('loadeddata',applyVideoFitMode);
  $('#profile-close').addEventListener('click',()=>{if(!$('#profile-submit').disabled)gate.close();});
  gate.addEventListener('cancel',event=>{if(!currentProfile||$('#profile-submit').disabled)event.preventDefault();});
  $('#profile-add').addEventListener('click',()=>showProfileForm('create'));
  $('#profile-back').addEventListener('click',()=>showGate('select'));
  $('#profile-list').addEventListener('click',event=>{const edit=event.target.closest('[data-edit-avatar]'),button=event.target.closest('[data-profile]');if(edit){const profile=profiles.find(p=>p.id===edit.dataset.editAvatar);if(profile)showProfileForm('avatar',profile);return;}if(button){const profile=profiles.find(p=>p.id===button.dataset.profile);if(profile)showProfileForm('login',profile);}});
  $('#avatar-picker').addEventListener('click',event=>{const button=event.target.closest('[data-avatar]');if(!button)return;selectedAvatar=button.dataset.avatar;$('#profile-avatar-input').value=selectedAvatar;$('#avatar-picker').querySelectorAll('[data-avatar]').forEach(x=>{const selected=x===button;x.classList.toggle('selected',selected);x.setAttribute('aria-pressed',String(selected));});});
  profileForm.addEventListener('submit',submitProfile);
  search.addEventListener('input',()=>{
    clearTimeout(searchTimer);
    searchTimer=setTimeout(()=>{query=search.value;visibleLimit=pageSize;render();},100);
  });
  sort.addEventListener('change',()=>{visibleLimit=pageSize;render();});
  filters.addEventListener('click',event=>{
    const button=event.target.closest('[data-library-filter]');
    if(!button||libraryFilter===button.dataset.libraryFilter)return;
    libraryFilter=button.dataset.libraryFilter;
    visibleLimit=pageSize;
    filters.querySelectorAll('button').forEach(option=>option.setAttribute('aria-pressed',String(option===button)));
    render();
  });
  $('#show-more').addEventListener('click',()=>{
    const list=filteredVideos();
    const next=appendCards(list.slice(visibleLimit,visibleLimit+pageSize));
    visibleLimit+=pageSize;
    $('#library-more').classList.toggle('hidden',list.length<=visibleLimit);
    next?.focus();
  });
  $('#refresh').addEventListener('click',async()=>{await loadPreferences();await scan();});
  grid.addEventListener('click',event=>{const play=event.target.closest('[data-play]'),menu=event.target.closest('[data-menu]'),details=event.target.closest('[data-details]');if(play)openVideo(play.dataset.play);else if(menu)showMenu(menu.dataset.menu,menu);else if(details)openDetails(details.dataset.details);else if(!event.target.closest('.card-menu'))closeCardMenu();});
  video.addEventListener('timeupdate',()=>{if(video.currentTime-Number(video.dataset.lastSave||0)>30){video.dataset.lastSave=video.currentTime;saveProgress();}});
  video.addEventListener('pause',()=>{if(!playbackEnded)saveProgress(true);});
  video.addEventListener('ended',async()=>{
    if(waitForDownload())return;
    playbackEnded=true;
    const completed=active;
    if(completed?.personal)personal.nextVideo(completed,personalQueue,(item,queue)=>openVideo(item.id,false,item,queue,true));
    await saveProgress(true,true);
    if(!completed?.personal)render();
  });
  video.addEventListener('play',()=>personal.cancelNext());
  player.addEventListener('dblclick',event=>{
    if(playerMode==='videojs10'||event.button!==0)return;
    if(event.composedPath().some(node=>node?.matches?.('button,input,select,textarea,a,[role="button"],[role="slider"],.vjs-control-bar,.media-menu-popup')))return;
    event.preventDefault();event.stopImmediatePropagation();toggleFullscreen();
  },true);
  $('#back').addEventListener('click',()=>closePlayer()); $('#fullscreen').addEventListener('click',toggleFullscreen);
  $('#details-close').addEventListener('click',()=>$('#details-dialog').close());
  $('#credits-open').addEventListener('click',()=>$('#credits-dialog').showModal());
  $('#credits-close').addEventListener('click',()=>$('#credits-dialog').close());
  $('#art-close').addEventListener('click',()=>$('#art-dialog').close());
  $('#tmdb-search').addEventListener('click',searchTmdb);
  $('#tmdb-query').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();searchTmdb();}});
  $('#tmdb-results').addEventListener('click',event=>{const result=event.target.closest('[data-movieid]');if(result)selectTmdb(Number(result.dataset.movieid),result.dataset.mediatype);});
  $('#tmdb-refresh').addEventListener('click',()=>searchTmdb(true));
  $('#poster-choose').addEventListener('click',()=>$('#poster-upload').click());
  $('#poster-upload').addEventListener('change',event=>{const file=event.target.files[0];if(posterPreviewUrl)URL.revokeObjectURL(posterPreviewUrl);if(file){posterPreviewUrl=URL.createObjectURL(file);$('#poster-preview-image').src=posterPreviewUrl;$('#poster-preview').classList.remove('hidden');$('#tmdb-status').textContent='Review the image preview, then save it.';}});
  $('#poster-save').addEventListener('click',saveCustomPoster);
  $('#poster-reset').addEventListener('click',async()=>{if(!selectedArtworkItem)return;try{const r=await fetch(`/api/poster-reset/${selectedArtworkItem.id}`,{method:'POST'});if(!r.ok)throw new Error();$('#art-dialog').close();await scan();notify('Poster reset to detected artwork.');}catch(_){$('#tmdb-status').textContent='Could not reset the poster.';}});
  $('#featured-art').addEventListener('error',()=>$('#featured').classList.add('art-unavailable'));
  $('#featured-art').addEventListener('load',()=>$('#featured').classList.remove('art-unavailable'));
  let seekHold={key:'',start:0,last:0};
  function keyboardSeek(event,direction){const now=performance.now();if(!event.repeat||seekHold.key!==event.key)seekHold={key:event.key,start:now,last:now-250};if(now-seekHold.last<250)return;seekHold.last=now;const held=now-seekHold.start,step=held<1000?1:held<2000?2:held<3500?5:held<5000?10:held<7000?20:30;const limit=partialVideo()?Math.min(video.duration,Number(active.download.playableSeconds)||0):video.duration;video.currentTime=Math.max(0,Math.min(limit,video.currentTime+direction*step));}
  document.addEventListener('keyup',event=>{if(event.key===seekHold.key)seekHold={key:'',start:0,last:0};});
  window.addEventListener('blur',()=>{seekHold={key:'',start:0,last:0};});
  window.addEventListener('keydown',event=>{
    if(!active || !['Escape','BrowserBack','GoBack','Backspace'].includes(event.key))return;
    if(event.key==='Escape' && !video.error && (!$('#fallback-settings-menu').classList.contains('hidden') || document.fullscreenElement))return;
    event.preventDefault();event.stopImmediatePropagation();closePlayer();
  },true);
  document.addEventListener('keydown',event=>{
    if(event.defaultPrevented)return;
    if(event.key==='/'&&!active&&!document.querySelector('dialog[open]')
      &&!event.target.closest('input,textarea,select,[contenteditable]')&&!event.ctrlKey&&!event.metaKey&&!event.altKey){event.preventDefault();(personalView ? $('#personal-search') : search).focus();}
    if(!active)return;
    if(event.key==='Escape'&&!document.fullscreenElement&&!video.webkitDisplayingFullscreen){
      event.preventDefault();
      if(!$('#fallback-settings-menu').classList.contains('hidden'))setFallbackSettings(false,true);
      else closePlayer();
    }
    if(!event.defaultPrevented&&(event.target===player||(playerMode==='native'&&event.target===document.body))){
      if(event.key===' '){event.preventDefault();if(!event.repeat)video.paused?video.play().catch(()=>{}):video.pause();}
      if(event.key==='ArrowLeft'&&Number.isFinite(video.duration)){event.preventDefault();keyboardSeek(event,-1);}
      if(event.key==='ArrowRight'&&Number.isFinite(video.duration)){event.preventDefault();keyboardSeek(event,1);}
    }
  });

  function revealPlayerNavigation(){if(!active)return;player.classList.remove('controls-idle');clearTimeout(controlsTimer);controlsTimer=setTimeout(()=>{if(active&&!video.paused)player.classList.add('controls-idle');},3000);}
  player.addEventListener('pointermove',revealPlayerNavigation);player.addEventListener('pointerdown',revealPlayerNavigation);player.addEventListener('keydown',revealPlayerNavigation);video.addEventListener('pause',revealPlayerNavigation);
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&active){saveProgress(true);saveProfileSettings({volume:video.volume});}});
  window.addEventListener('pagehide',()=>{if(active){saveProgress(true);saveProfileSettings({volume:video.volume});}});
  personal.setOwner(null);
  routeLibrary();
  initializeProfiles();
  setTimeout(liveRefresh,25000);
  function clockTime(seconds) { const n=Math.max(0,Math.floor(Number(seconds)||0)); return `${Math.floor(n/60)}:${String(n%60).padStart(2,'0')}`; }
})();
