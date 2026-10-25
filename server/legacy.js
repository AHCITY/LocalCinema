/* Intentionally ES5 + XMLHttpRequest for browsers unable to parse app.js. */
(function () {
  function el(id) { return document.getElementById(id); }
  var profile=null, profiles=[], progress={}, settings={volume:1,fitMode:'auto'}, active=null, selected=null, epoch=0, lastSave=0, restoring=false, writes=[], writing=false;
  var video=el('media'), items=[], page=0, pageSize=24, returnFocus=null, fullTimer=null, volumeTimer=null;
  function playbackNote(text){el('error').textContent=text;el('error').style.display='block';}
  function options(show){el('options-panel').style.display=show?'block':'none';el('playback-options').setAttribute('aria-expanded',show?'true':'false');}
  if(!('objectFit' in video.style)){el('mode').disabled=true;el('screen-note').textContent='This browser controls video fitting. Use theater view if browser fullscreen interrupts playback.';}
  function api(path,data,owner,done) {
    var xhr=new XMLHttpRequest();xhr.open(data===null?'GET':'POST',path,true);
    xhr.setRequestHeader('Content-Type','application/json');if(owner)xhr.setRequestHeader('X-Profile-ID',owner);
    xhr.timeout=10000;
    xhr.onload=function(){var value={};try{value=JSON.parse(xhr.responseText);}catch(ignore){}done(xhr.status,value);};
    xhr.onerror=xhr.ontimeout=function(){done(0,{error:'Server unavailable. Check your network.'});};
    xhr.send(data===null?null:JSON.stringify(data));
  }
  function status(message){el('message').textContent=message||'';}
  function drain(){if(writing||!writes.length)return;var job=writes.shift();if(!profile||job.owner!==profile.id||job.epoch!==epoch){drain();return;}writing=true;api('/api/preferences',job.data,job.owner,function(code){writing=false;if(code===401||code===409){epoch++;clearTimeout(volumeTimer);profile=null;active=null;video.pause();video.removeAttribute('src');video.load();el('watch').style.display='none';document.body.style.overflow='';progress={};el('library').textContent='';choose();status('Choose your profile again.');}else if(code!==200)status('Playback progress could not be saved.');drain();});}
  function save(data){if(!profile)return;writes.push({owner:profile.id,epoch:epoch,data:data});drain();}
  function choose(){el('browse-heading').textContent="Who's watching?";el('legacy-note').textContent='Choose a profile to open your library.';el('pages').style.display='none';el('profiles').textContent='';el('library').textContent='';el('pin-form').style.display='none';profiles.forEach(function(p){var button=document.createElement('button'),img=document.createElement('img');img.src='/avatars/'+(p.avatar||'fox')+'.svg?v=17.0.3';img.alt='';button.appendChild(img);button.appendChild(document.createTextNode(p.name));button.onclick=function(){selected=p;el('pin-name').textContent=p.name;el('pin-form').style.display='block';el('pin').value='';el('pin').focus();};el('profiles').appendChild(button);});if(!profiles.length)status('Create a PIN profile from a phone or desktop first.');}
  function library(){var owner=profile.id,version=epoch;api('/api/preferences',null,owner,function(code,data){if(version!==epoch)return;if(code!==200){choose();return;}progress=data.progress||{};var saved=data.settings||{};settings={volume:typeof saved.volume==='number'&&saved.volume>=0&&saved.volume<=1?saved.volume:1,fitMode:/^(auto|fit|crop|stretch)$/.test(saved.fitMode)?saved.fitMode:'auto'};api('/api/library',null,owner,function(code,data){if(version!==epoch)return;if(code!==200){status(data.error);return;}el('profiles').textContent='';el('pin-form').style.display='none';el('profile-label').textContent=profile.name;el('library').textContent='';items=data.videos||[];page=0;renderLibrary();status('');});});}
  function renderLibrary(){
    el('browse-heading').textContent='Your library';el('legacy-note').textContent=items.length?'Select a title to play.':'Your library is empty.';
    el('library').textContent='';
    items.slice(page*pageSize,(page+1)*pageSize).forEach(function(item){
      var card=document.createElement('article'),button=document.createElement('button'),art=document.createElement('span'),inner=document.createElement('span'),title=document.createElement('span'),meta=document.createElement('span');
      card.className='card';art.className='card-art';inner.className='card-art-inner';title.className='card-title';meta.className='card-meta';
      if(item.hasPreview||item.hasArtwork){var img=document.createElement('img');img.src=(item.hasPreview?'/api/preview/':'/api/artwork/')+item.id+'?v='+(item.hasPreview?(item.backdropVersion||item.thumbnailVersion):item.thumbnailVersion);img.alt='';img.onerror=function(){this.style.display='none';};inner.appendChild(img);}
      else{inner.className+=' card-placeholder';inner.textContent='▶';}
      title.textContent=item.movie&&item.movie.title||item.name;meta.textContent=progress[item.id]?'Resume at '+Math.floor(progress[item.id]/60)+':'+('0'+Math.floor(progress[item.id]%60)).slice(-2):(item.movie&&item.movie.year||'Play');
      art.appendChild(inner);button.appendChild(art);button.appendChild(title);button.appendChild(meta);button.onclick=function(){returnFocus=button;open(item);};card.appendChild(button);el('library').appendChild(card);
    });
    el('pages').style.display=items.length>pageSize?'block':'none';el('previous').disabled=page===0;el('next').disabled=(page+1)*pageSize>=items.length;el('page-label').textContent=(page+1)+' / '+Math.max(1,Math.ceil(items.length/pageSize));
  }
  function turnPage(delta){page+=delta;renderLibrary();var first=el('library').querySelector('button');if(first)first.focus();}
  el('previous').onclick=function(){turnPage(-1);};el('next').onclick=function(){turnPage(1);};
  function open(item){active=item;lastSave=0;el('watch').style.display='block';document.body.style.overflow='hidden';el('error').style.display='none';el('mode').value=settings.fitMode;options(false);el('watch-title').textContent=item.movie&&item.movie.title||item.name;restoring=true;video.volume=settings.volume;video.src='/media/'+item.id;video.load();fit();video.focus();var play=video.play();if(play&&play.catch)play.catch(function(){});}
  function fit(){if(!active)return;video.style.width='100%';video.style.height='100%';video.style.left='0';video.style.top='0';video.style.objectPosition='center';var ratio=video.videoWidth&&video.videoHeight&&video.clientWidth&&video.clientHeight?(video.videoWidth/video.videoHeight)/(video.clientWidth/video.clientHeight):0;var fill=settings.fitMode==='crop'||(settings.fitMode==='auto'&&ratio&&Math.min(ratio,1/ratio)>=.94);video.style.objectFit=fill?'cover':settings.fitMode==='stretch'?'fill':'contain';}
  function saveProgress(ended){if(!active||restoring)return;var seconds=ended||video.ended?0:video.currentTime||0;progress[active.id]=seconds;save({progressItem:{id:active.id,seconds:seconds,duration:isFinite(video.duration)?video.duration:undefined},currentId:active.id});}
  function close(){clearTimeout(fullTimer);clearTimeout(volumeTimer);exitFull();saveProgress(false);if(active)save({settings:{volume:video.volume}});active=null;video.pause();video.removeAttribute('src');video.load();el('watch').style.display='none';document.body.style.overflow='';options(false);if(returnFocus)returnFocus.focus();}
  el('switch-profile').onclick=function(){if(active)close();choose();};
  el('pin-form').onsubmit=function(event){event.preventDefault();if(writing||writes.length){status('Saving playback. Please try again in a moment.');return;}epoch++;api('/api/profile/login',{id:selected.id,pin:el('pin').value},null,function(code,data){if(code!==200){status(data.error);return;}profile=data;progress={};settings={volume:1,fitMode:'auto'};library();});};
  el('close-basic').onclick=close;el('mode').onchange=function(){settings.fitMode=this.value;fit();save({settings:{fitMode:settings.fitMode}});};
  video.onvolumechange=function(){if(!active||restoring)return;settings.volume=video.volume;clearTimeout(volumeTimer);volumeTimer=setTimeout(function(){if(active)save({settings:{volume:settings.volume}});},300);};
  video.onloadedmetadata=function(){if(!active)return;var t=Number(progress[active.id])||0;if(t>0&&t<video.duration)try{video.currentTime=t;}catch(ignore){}video.volume=settings.volume;setTimeout(function(){restoring=false;},0);fit();};
  video.ontimeupdate=function(){if(Date.now()-lastSave>15000){lastSave=Date.now();saveProgress(false);}};video.onpause=function(){saveProgress(false);};video.onended=function(){saveProgress(true);};
  video.onerror=function(){if(active){el('error').textContent=video.error&&video.error.code===2?'The network connection was interrupted. Check the server and Wi-Fi, then return to the library and resume.':'This browser cannot play this file. Try MP4 with H.264 video and AAC audio, or another device. The original quality has not been changed.';el('error').style.display='block';}};
  function isFull(){return document.fullscreenElement||document.webkitFullscreenElement||document.webkitCurrentFullScreenElement||video.webkitDisplayingFullscreen;}
  function exitFull(){try{var fn=document.exitFullscreen||document.webkitExitFullscreen||document.webkitCancelFullScreen;var result;if(isFull()&&fn)result=fn.call(document);else if(video.webkitDisplayingFullscreen&&video.webkitExitFullscreen)video.webkitExitFullscreen();if(result&&result.catch)result.catch(function(){});}catch(ignore){}}
  function fullChanged(){clearTimeout(fullTimer);fit();el('full').textContent=isFull()?'Return to theater view':'Try browser fullscreen';options(false);}
  function fullFailed(){clearTimeout(fullTimer);exitFull();fit();playbackNote('Browser fullscreen is unavailable. Theater view is still active; use the video controls to continue.');}
  el('playback-options').onclick=function(){options(el('options-panel').style.display!=='block');};
  el('full').onclick=function(){
    if(isFull()){exitFull();return;}options(false);
    try{var target=el('watch'),fn=target.requestFullscreen||target.webkitRequestFullscreen||target.webkitRequestFullScreen,p;
      if(fn)p=fn.call(target);else if(video.webkitEnterFullscreen)video.webkitEnterFullscreen();else{fullFailed();return;}
      if(p&&p.catch)p.catch(fullFailed);
      fullTimer=setTimeout(function(){if(!isFull())fullFailed();},1800);
    }catch(ignore){fullFailed();}
  };
  // Fullscreen never replaces the video, reloads its source, or changes its position.
  window.addEventListener('resize',fit);window.addEventListener('orientationchange',fit);
  document.addEventListener('fullscreenchange',fullChanged);document.addEventListener('webkitfullscreenchange',fullChanged);
  document.addEventListener('fullscreenerror',fullFailed);document.addEventListener('webkitfullscreenerror',fullFailed);
  video.addEventListener('webkitbeginfullscreen',fullChanged);video.addEventListener('webkitendfullscreen',fullChanged);
  document.addEventListener('keydown',function(event){
    var key=event.keyCode,target=document.activeElement;
    if(active){if(key===27||key===10009||key===461){event.preventDefault();if(isFull())exitFull();else if(el('options-panel').style.display==='block')options(false);else close();}return;}
    if(key<37||key>40||target&&/^(INPUT|SELECT)$/.test(target.tagName))return;
    var buttons=document.querySelectorAll('button'),origin=target&&target.getBoundingClientRect(),best=null,score=Infinity;
    for(var i=0;i<buttons.length;i++){var candidate=buttons[i],r=candidate.getBoundingClientRect();if(candidate===target||candidate.disabled||!r.width||!r.height)continue;
      if(!origin||!origin.width){best=candidate;break;}
      var dx=r.left+r.width/2-origin.left-origin.width/2,dy=r.top+r.height/2-origin.top-origin.height/2;
      var forward=key===37?-dx:key===39?dx:key===38?-dy:dy,cross=key===37||key===39?Math.abs(dy):Math.abs(dx);
      if(forward>2){var value=forward+cross*3;if(value<score){score=value;best=candidate;}}
    }
    if(best){event.preventDefault();best.focus();}
  });
  api('/api/profiles',null,null,function(code,data){if(code!==200){status('Cannot reach profile service.');return;}profiles=data.profiles||[];profiles.forEach(function(p){if(p.id===data.currentId)profile=p;});if(profile)library();else choose();});
}());
