/* Personal Media uses the main library's profile gate and video player. */
window.LocalCinemaPersonal = function ({view, player, playVideo, onProfileLost}) {
  const $ = selector => document.querySelector(selector);
  const shelf = $('#personal-library');
  const cards = $('#personal-cards');
  const renderedCards = new Map();
  const photo = $('#personal-photo-dialog'), details = $('#personal-item-dialog');
  const nextPanel = $('#personal-next-video');
  const removeDialog = $('#personal-remove-dialog');
  const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
  const pageSize = () => matchMedia('(min-width: 1000px)').matches ? 144 : 48;
  const lockPhotoScroll = lock => document.documentElement.classList.toggle('lc-photo-open', lock);
  let owner, catalog = null, folder = '', visible = [], limit = pageSize(), transfer, loading, artTimer, transferNoticeTimer;
  let photoIndex = 0, photos = [], selected, pendingNext, countdown, failedArt = new Set();
  let gallery, galleryLoading;
  let requestGeneration = 0;
  let browseMode = 'browse', mediaType = 'all', contextMenu, contextAnchor;
  let lastRefresh = 0;
  let searchTimer;

  function visibleArtwork() {
    const ids = [];
    for (const [id, card] of renderedCards) {
      const image = card.querySelector('img');
      if (image.hasAttribute('src')) continue;
      const rect = card.getBoundingClientRect();
      if (rect.bottom > 0 && rect.top < innerHeight + 180) ids.push(id);
      if (ids.length === 32) break;
    }
    return ids;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function action(label, handler, className = 'secondary-button') {
    const button = element('button', className, label);
    button.type = 'button';
    button.onclick = handler;
    return button;
  }

  const title = item => item.title || item.name;
  const original = item => '/personal-file/' + encodeURIComponent(item.id);
  const viewerPhoto = item => original(item) + '?view=1';
  const inFolder = item => (item.folder || '') === folder;
  const notice = message => { $('#personal-notice').textContent = message; };

  async function send(path, data) {
    const expected = owner;
    const headers = {'X-Profile-ID': expected || ''};
    const options = {headers, cache: 'no-store'};
    if (data) {
      headers['Content-Type'] = 'application/json';
      Object.assign(options, {method: 'POST', body: JSON.stringify(data)});
    }
    const response = await fetch(path, options);
    if (owner !== expected) throw new Error('The active profile changed.');
    if (response.status === 401) {
      onProfileLost();
      throw new Error('Choose your profile again to continue.');
    }
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || 'The server could not complete this request.');
    return value;
  }

  function setOwner(id) {
    if (owner === id) return;
    owner = id;
    requestGeneration++;
    loading = null;
    if (transfer) stopTransfer();
    clearTimeout(artTimer);
    clearTimeout(searchTimer);
    clearTimeout(transferNoticeTimer);
    $('#personal-transfer').hidden = true;
    cancelNext();
    closeContext();
    for (const dialog of [photo, details, removeDialog, $('#personal-folder-dialog')]) if (dialog.open) dialog.close();
    gallery?.close();
    catalog = null;
    if(id){try{
      const pref=JSON.parse(localStorage.getItem('lc-personal-view-'+id)||'{}');
      browseMode=pref.mode==='all'?'all':'browse';
      mediaType=['photo','video'].includes(pref.type)?pref.type:'all';
    }catch(_){browseMode='browse';mediaType='all';}}
    folder = '';
    limit = pageSize();
    failedArt.clear();
    $('#personal-search').value = '';
    cards.replaceChildren();
    renderedCards.clear();
    $('#personal-folders').replaceChildren();
    $('#personal-crumbs').replaceChildren();
    for (const id of ['#personal-tools', '#personal-filters', '#personal-options']) $(id).hidden = !owner;
    $('#personal-next-page').hidden = true;
    $('#personal-shown-count').hidden = true;
    if (!owner) notice('Choose a profile to open Personal Media.');
  }

  function load(quiet = false) {
    if (!owner || loading) return loading;
    const generation = requestGeneration;
    if (!quiet) {
      $('#personal-refresh').disabled = true;
      notice('Loading your media…');
      failedArt.clear();
    }
    const priority = quiet && view() && !gallery ? visibleArtwork() : [];
    loading = send('/api/personal' + (priority.length ? '?art=' + priority.join(',') : '')).then(value => {
      if (generation !== requestGeneration) return;
      if (value.profileId !== owner) {
        onProfileLost();
        return;
      }
      const oldCards = catalog?.items;
      const oldFolders = catalog?.folders || [];
      catalog = value;
      lastRefresh = Date.now();
      $('#personal-autoplay').checked = value.autoplay === true;
      if (!quiet || !oldCards) render();
      else {
        const old = new Map(oldCards.map(item => [item.id, item]));
        const changed = (value.folders || []).join('|') !== oldFolders.join('|') ||
          value.items.length !== old.size || value.items.some((item,index) => {
          const previous = old.get(item.id);
          return !previous || oldCards[index]?.id!==item.id || item.title !== previous.title || item.folder !== previous.folder;
        });
        if (changed) render();
        else if (!shelf.hidden) {
          const updated = new Map(value.items.map(item => [item.id, item]));
          for (const [id, card] of renderedCards) updateCard(updated.get(id), card);
        }
      }
      clearTimeout(artTimer);
      if (view() && !quiet && (value.processing || value.indexing)) refreshArt(0);
    }).catch(error => {
      if (!quiet && generation === requestGeneration && owner) notice(error.message || 'Personal Media is unavailable. Try refreshing.');
    }).finally(() => {
      if (generation === requestGeneration) {
        loading = null;
        $('#personal-refresh').disabled = false;
      }
    });
    return loading;
  }

  function refreshArt(attempt) {
    const delays = [180, 750, 1000, 1500, 2200, 3500, 5000, 8000];
    if (attempt >= delays.length) return;
    artTimer = setTimeout(async () => {
      if (!view() || document.hidden || !owner || gallery || !(catalog?.processing || catalog?.indexing)) return;
      await load(true);
      refreshArt(attempt + 1);
    }, delays[attempt]);
  }

  function switchFolder(path) {
    folder = path;
    limit = pageSize();
    $('#personal-search').value = '';
    cancelNext();
    render();
    $('#personal-crumbs').querySelector('[aria-current]')?.focus();
  }

  function render() {
    if (!catalog) return;
    closeContext();
    const folders = new Set(catalog.folders || []);
    for (const item of catalog.items) if (item.folder) folders.add(item.folder);
    if (folder && !folders.has(folder) && ![...folders].some(path => path.startsWith(folder + '/'))) folder = '';
    const prefix = folder ? folder + '/' : '';
    const children = new Set();
    const relevant = mediaType === 'all' ? null : new Set();
    if(relevant)for(const item of catalog.items){
      if(item.kind!==mediaType || !item.folder)continue;
      let path='';
      for(const part of item.folder.split('/')){path=path?path+'/'+part:part;relevant.add(path);}
    }
    for (const path of folders) {
      if (path.startsWith(prefix) && path !== folder && (!relevant || relevant.has(path))) children.add(path.slice(prefix.length).split('/')[0]);
    }
    const search = $('#personal-search').value.trim().toLocaleLowerCase();
    const sort = $('#personal-order').value;
    visible = catalog.items.filter(item => (browseMode==='all'||inFolder(item)) && (mediaType==='all'||item.kind===mediaType) &&
      (!search || title(item).toLocaleLowerCase().includes(search) || item.name.toLocaleLowerCase().includes(search)));
    if (sort === 'name') visible.sort((a, b) => collator.compare(title(a), title(b)) || a.id.localeCompare(b.id));
    if (sort === 'latest') visible.sort((a, b) => b.added - a.added || a.id.localeCompare(b.id));
    const crumbs = $('#personal-crumbs');
    crumbs.replaceChildren();
    crumbs.hidden=browseMode==='all';
    $('#personal-type').value=mediaType;
    $('#personal-mode-browse').setAttribute('aria-pressed',String(browseMode==='browse'));
    $('#personal-mode-all').setAttribute('aria-pressed',String(browseMode==='all'));
    $('#personal-search').placeholder=browseMode==='all'?'Search all media':'Search this folder';
    const names = folder ? folder.split('/') : [];
    ['All media', ...names].forEach((label, i) => {
      if (i) crumbs.append(element('span', '', ' / '));
      const node = action(label, () => switchFolder(names.slice(0, i).join('/')), 'text-button');
      if (i === names.length) node.setAttribute('aria-current', 'location');
      crumbs.append(node);
    });
    const folderList = $('#personal-folders');
    folderList.replaceChildren();
    if (!search && browseMode==='browse') for (const child of [...children].sort(collator.compare)) {
      const button = action(child, () => switchFolder(prefix + child), 'personal-folder');
      button.insertAdjacentHTML('afterbegin', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7h7l2 2h9v10H3z"/></svg>');
      folderList.append(button);
    }
    cards.replaceChildren();
    renderedCards.clear();
    appendCards(0);
    const master = catalog.master;
    notice(master?.state === 'offline' ? 'The linked server folder is unavailable. Reconnect its drive or choose another folder in LocalCinema Server.' :
      master?.state === 'partial' ? 'Some locations in the linked folder could not be read.' :
      catalog.indexing && !visible.length ? 'Indexing the linked server folder…' :
      visible.length || (!search && browseMode==='browse' && children.size) ? '' :
        search ? 'No media matches your search.' : folder ? 'This folder has no media.' : 'Your library is empty. Import photos or videos to get started.');
  }

  function appendCards(start) {
    const fragment = document.createDocumentFragment();
    for (const item of visible.slice(start, limit)) {
      const card = element('article', 'personal-card');
      card.dataset.item = item.id;
      const open = action('', () => openItem(item), 'personal-card-open');
      open.setAttribute('aria-label', (item.preview ? 'Open ' : 'Download ') + title(item));
      const thumbnail = element('span', 'personal-card-art');
      thumbnail.append(element('span', 'personal-art-fallback', item.kind === 'video' ? '▶' : item.kind === 'photo' ? 'Photo' : 'File'));
      const image = element('img', 'personal-thumbnail');
      image.alt = '';
      image.loading = renderedCards.size < 8 ? 'eager' : 'lazy';
      image.decoding = 'async';
      image.hidden = true;
      image.onerror = () => { failedArt.add(image.getAttribute('src')); image.classList.remove('ready'); };
      image.onload = () => {
        image.classList.add('ready');
        if(image.naturalHeight && image.naturalWidth)
          image.style.setProperty('--media-ratio',image.naturalWidth/image.naturalHeight);
      };
      thumbnail.append(image, element('span', 'personal-duration'));
      open.append(thumbnail, element('strong', 'personal-card-title', title(item)));
      const menu = action('⋯', event => openContext(item,event.currentTarget), 'personal-card-actions');
      menu.setAttribute('aria-label', 'Options for ' + title(item));
      menu.setAttribute('aria-haspopup','menu');
      card.append(open, menu);
      fragment.append(card);
      renderedCards.set(item.id, card);
      updateCard(item, card);
    }
    cards.append(fragment);
    const count = $('#personal-shown-count');
    count.hidden = limit >= visible.length;
    count.textContent = Math.min(limit, visible.length) + ' of ' + visible.length + ' items';
    $('#personal-next-page').hidden = limit >= visible.length;
  }

  function updateCard(item, card) {
    const image = card.querySelector('img');
    const source=item.thumbnail;
    if (image.getAttribute('src') !== source) {
      image.classList.remove('ready');
      if(source && !failedArt.has(source)){
        image.hidden = false;
        image.src = source;
      } else {
        image.removeAttribute('src');
        image.hidden=true;
      }
    }
    const time = card.querySelector('.personal-duration');
    const seconds = Math.floor(item.duration);
    const label=item.duration>0 ? (seconds ? Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') : item.duration.toFixed(2) + 's') : '';
    if(time.textContent!==label)time.textContent=label;
    if(time.hidden!==!label)time.hidden=!label;
  }

  function openItem(item) {
    cancelNext();
    if (!item.preview) {
      location.assign(original(item) + '?download=1');
    } else if (item.kind === 'video') {
      playVideo(item, visible.filter(entry => entry.kind === 'video' && entry.preview && entry.folder===item.folder));
    } else {
      const latest = new Map(catalog.items.map(entry => [entry.id, entry]));
      photos = visible.filter(entry => entry.kind === 'photo' && entry.preview).map(entry => latest.get(entry.id));
      photoIndex = photos.findIndex(entry => entry.id === item.id);
      openPhotoGallery();
    }
  }

  async function openPhotoGallery() {
    if(gallery || galleryLoading)return;
    const generation=requestGeneration, focus=document.activeElement;
    const loadStyle=()=>{
      if(document.getElementById('photoswipe-style'))return Promise.resolve();
      const style=element('link');style.id='photoswipe-style';style.rel='stylesheet';
      style.href='/vendor/photoswipe/photoswipe.css';
      return new Promise((resolve,reject)=>{
        style.onload=resolve;
        style.onerror=()=>{style.remove();reject(Error('Photo viewer styles unavailable'));};
        document.head.append(style);
      });
    };
    galleryLoading=true;
    try{
      const [{default: PhotoSwipe}]=await Promise.all([import('/vendor/photoswipe/photoswipe.esm.min.js'),loadStyle()]);
      if(generation!==requestGeneration||!view())return;
      const effects=!document.body.classList.contains('effects-off')&&!matchMedia('(prefers-reduced-motion: reduce)').matches;
      const current=gallery=new PhotoSwipe({
        dataSource:photos.map(item=>({type:'html',item})), index:photoIndex, loop:false, arrowKeys:false,
        mainClass:'lc-photo-gallery', preload:[1,1], showHideAnimationType:effects?'fade':'none',
        showAnimationDuration:150, hideAnimationDuration:120, zoom:false, imageClickAction:false,
        bgClickAction:false, tapAction:false, returnFocus:false, bgOpacity:1
      });
      let zoom=1, panX=0, panY=0, zoomOut, zoomIn, resetZoomButton, fullButton, drag, closeQueued=false;
      const fullscreen=()=>document.fullscreenElement===current.element;
      function toggleFullscreen(){
        const operation=fullscreen()?document.exitFullscreen():current.element?.requestFullscreen?.();
        operation?.catch(()=>{});
      }
      function revealToolbar(event){
        if(fullscreen())current.element.classList.toggle('lc-toolbar-visible',event.clientY<=64);
      }
      function syncFullscreen(){
        current.element?.classList.toggle('lc-fullscreen',fullscreen());
        current.element?.classList.remove('lc-toolbar-visible');
        if(fullscreen())document.activeElement?.blur();
        if(fullButton){
          const label=fullscreen()?'Exit fullscreen':'Fullscreen';
          fullButton.title=label;
          fullButton.setAttribute('aria-label',label);
          fullButton.setAttribute('aria-pressed',String(fullscreen()));
        }
        applyZoom();
      }
      function applyZoom(){
        const frame=current.currSlide?.content.element?.querySelector('.lc-photo-frame');
        if(!frame)return;
        const image=frame.querySelector('img:last-of-type');
        const displayed=image.naturalWidth?image:frame.querySelector('img[alt=""]');
        const width=frame.clientWidth,height=frame.clientHeight;
        const fit=displayed?.naturalWidth ? Math.min(width/displayed.naturalWidth,height/displayed.naturalHeight) : 1;
        const capX=displayed?.naturalWidth ? Math.max(0,(displayed.naturalWidth*fit*zoom-width)/2) : 0;
        const capY=displayed?.naturalHeight ? Math.max(0,(displayed.naturalHeight*fit*zoom-height)/2) : 0;
        panX=Math.max(-capX,Math.min(capX,panX));panY=Math.max(-capY,Math.min(capY,panY));
        frame.style.setProperty('--photo-zoom',zoom);
        frame.style.setProperty('--photo-x',panX+'px');
        frame.style.setProperty('--photo-y',panY+'px');
        frame.classList.toggle('zoomed',zoom>1);
        if(zoom>=2 && image.naturalWidth && !frame.dataset.originalRequested){
          frame.dataset.originalRequested='1';
          const originalImage=new Image();
          originalImage.alt=image.alt;
          originalImage.decoding='async';
          originalImage.onload=()=>{
            if(image.parentNode===frame){image.replaceWith(originalImage);applyZoom();}
          };
          originalImage.src=original(current.currSlide.data.item);
        }
        if(zoomOut)zoomOut.disabled=zoom<=1;
        if(zoomIn)zoomIn.disabled=zoom>=8;
        if(resetZoomButton)resetZoomButton.textContent=Math.round(zoom*100)+'%';
      }
      function changeZoom(factor, event){
        const next=Math.max(1,Math.min(8,zoom*factor));
        const frame=current.currSlide?.content.element?.querySelector('.lc-photo-frame');
        if(event && frame){
          const rect=frame.getBoundingClientRect(), ratio=next/zoom;
          panX=panX*ratio+(event.clientX-rect.left-rect.width/2)*(1-ratio);
          panY=panY*ratio+(event.clientY-rect.top-rect.height/2)*(1-ratio);
        }
        zoom=next<1.01?1:next;applyZoom();
      }
      function resetZoom(){zoom=1;panX=0;panY=0;applyZoom();}
      function wheel(event){
        if(!event.target.closest('.lc-photo-frame'))return;
        event.preventDefault();event.stopImmediatePropagation();
        const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?100:1);
        changeZoom(Math.exp(Math.max(-100,Math.min(100,-delta))*.0024),event);
      }
      function dragPhoto(event){
        if(event.type==='pointerdown' && zoom>1 && event.button===0 && event.target.closest('.lc-photo-frame')){
          drag={id:event.pointerId,x:event.clientX,y:event.clientY};
          current.element.setPointerCapture(event.pointerId);
          current.element.classList.add('lc-panning');
        }
        if(!drag||event.pointerId!==drag.id)return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if(event.type==='pointermove'){
          panX+=event.clientX-drag.x;panY+=event.clientY-drag.y;
          drag.x=event.clientX;drag.y=event.clientY;applyZoom();
        }else if(event.type!=='pointerdown'){
          drag=null;
          current.element.classList.remove('lc-panning');
        }
      }
      current.on('contentInit',event=>{
        const frame=element('div','lc-photo-frame');
        const item=event.content.data.item;
        const image=element('img');image.alt=title(item);image.decoding='async';image.hidden=true;
        const error=element('p','','This photo could not be displayed.');error.hidden=true;
        if(item.thumbnail){
          const preview=element('img');preview.alt='';preview.decoding='async';
          preview.setAttribute('src',item.thumbnail);
          frame.append(preview);
        }
        frame.append(image,error);
        event.content.data.html=frame.outerHTML;
      });
      current.on('contentAppend',event=>{
        const frame=event.content.element?.querySelector('.lc-photo-frame');
        if(!frame)return;
        const image=frame.querySelector('img:last-of-type');
        const preview=frame.querySelector('img[alt=""]');
        const error=frame.querySelector('p');
        const item=event.content.data.item;
        const showLoadError=()=>{
          error.hidden=!(image.dataset.failed && (!preview || preview.hidden));
        };
        if(preview){
          preview.onerror=()=>{preview.hidden=true;showLoadError();};
          if(preview.complete&&!preview.naturalWidth)preview.onerror();
        }
        image.onload=()=>{image.hidden=false;error.hidden=true;if(effects)image.classList.add('loaded');applyZoom();};
        image.onerror=()=>{
          if(image.getAttribute('src')===viewerPhoto(item)){
            frame.dataset.originalRequested='1';
            image.src=original(item);
            return;
          }
          image.dataset.failed='1';showLoadError();
        };
        if(image.hasAttribute('src') && image.complete){
          if(image.naturalWidth)image.onload();else image.onerror();
        }
        if(event.content.index===current.currIndex && !repeats)loadOriginal(0);
      });
      current.on('uiRegister',()=>{
        current.ui.registerElement({name:'lc-title',order:2,appendTo:'bar',
          onInit(node,pswp){const sync=()=>{node.textContent=title(pswp.getItemData(pswp.currIndex).item);};pswp.on('change',sync);}});
        for(const [name,label,caption,run,bind] of [
          ['zoom-out','Zoom out','−',()=>changeZoom(1/1.25),node=>{zoomOut=node;}],
          ['zoom-reset','Fit photo','100%',resetZoom,node=>{resetZoomButton=node;}],
          ['zoom-in','Zoom in','+',()=>changeZoom(1.25),node=>{zoomIn=node;}]
        ]){
          current.ui.registerElement({name:'lc-'+name,order:7,isButton:true,title:label,html:caption,
            onInit:bind,onClick:run});
        }
        if(!document.fullscreenEnabled)return;
        current.ui.registerElement({name:'lc-fullscreen',order:8,isButton:true,title:'Fullscreen',
          html:'<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/></svg>',
          onInit(node){fullButton=node;},onClick:toggleFullscreen});
      });
      let qualityTimer, heldKey='', repeats=0, lastMove=0;
      function loadOriginal(delay=0){
        clearTimeout(qualityTimer);
        const upgrade=()=>{
          const slide=current.currSlide;
          const image=slide?.content.element?.querySelector('.lc-photo-frame img:last-of-type');
          if(image&&!image.hasAttribute('src')){
            image.fetchPriority='high';
            image.src=viewerPhoto(slide.data.item);
          }
        };
        if(delay)qualityTimer=setTimeout(upgrade,delay);
        else upgrade();
      }
      function navigate(event){
        if(event.altKey||event.ctrlKey||event.metaKey)return;
        if(event.key.toLowerCase()==='f' || (fullscreen()&&['Escape','Exit','BrowserBack','GoBack'].includes(event.key))){
          event.preventDefault();event.stopImmediatePropagation();
          if(!event.repeat)toggleFullscreen();
          return;
        }
        if(event.key==='Escape'&&!current.opener.isOpen){
          event.preventDefault();event.stopImmediatePropagation();closeQueued=true;
          return;
        }
        if(event.key==='+' || event.key==='=' || event.key==='-' || event.key==='0'){
          event.preventDefault();
          if(event.key==='0')resetZoom();
          else changeZoom(event.key==='-'?1/1.25:1.25);
          return;
        }
        if(event.target instanceof HTMLInputElement)return;
        if(zoom>1 && ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)){
          event.preventDefault();event.stopImmediatePropagation();
          const step=event.repeat?44:28;
          if(event.key==='ArrowUp')panY+=step;
          if(event.key==='ArrowDown')panY-=step;
          if(event.key==='ArrowLeft')panX+=step;
          if(event.key==='ArrowRight')panX-=step;
          applyZoom();
          return;
        }
        if(['ArrowUp','ArrowDown'].includes(event.key)){
          event.preventDefault();
          changeZoom(event.key==='ArrowUp'?1.18:1/1.18);
          return;
        }
        if(!['ArrowLeft','ArrowRight'].includes(event.key))return;
        event.preventDefault();
        if(!event.repeat || heldKey!==event.key){heldKey=event.key;repeats=0;}
        else repeats++;
        const now=performance.now();
        if(repeats && now-lastMove<95)return;
        lastMove=now;
        const step=[1,2,4,7,10][Math.min(4,Math.floor(repeats/4))];
        current.goTo(Math.max(0,Math.min(photos.length-1,current.currIndex+(event.key==='ArrowRight'?step:-step))));
      }
      const stopRepeat=event=>{
        if(event.type==='keyup' && event.key!==heldKey)return;
        heldKey='';repeats=0;loadOriginal();
      };
      current.on('change',()=>{resetZoom();loadOriginal(repeats ? 165 : 0);});
      current.on('afterInit',()=>{
        loadOriginal();
        window.addEventListener('keydown',navigate,true);
        current.element.querySelector('.pswp__button--close')?.addEventListener('click',event=>{
          if(current.opener.isOpen)return;
          event.stopImmediatePropagation();
          closeQueued=true;
        },true);
      });
      current.on('openingAnimationEnd',()=>{if(closeQueued)queueMicrotask(()=>current.close());});
      current.on('bindEvents',()=>{
        window.addEventListener('keyup',stopRepeat);
        window.addEventListener('blur',stopRepeat);
        window.addEventListener('resize',applyZoom);
        document.addEventListener('fullscreenchange',syncFullscreen);
        current.element.addEventListener('wheel',wheel,{capture:true,passive:false});
        current.element.addEventListener('pointermove',revealToolbar);
        current.element.addEventListener('pointerleave',()=>current.element?.classList.remove('lc-toolbar-visible'));
        for(const type of ['pointerdown','pointermove','pointerup','pointercancel','lostpointercapture'])current.element.addEventListener(type,dragPhoto,true);
      });
      current.on('destroy',()=>{
        clearTimeout(qualityTimer);
        window.removeEventListener('keydown',navigate,true);
        window.removeEventListener('keyup',stopRepeat);
        window.removeEventListener('blur',stopRepeat);
        window.removeEventListener('resize',applyZoom);
        document.removeEventListener('fullscreenchange',syncFullscreen);
        if(fullscreen())document.exitFullscreen().catch(()=>{});
        gallery=null;
        lockPhotoScroll(false);
        clearTimeout(artTimer);
        if(view() && (catalog?.processing || catalog?.indexing))refreshArt(0);
        if(focus?.isConnected)focus.focus({preventScroll:true});
      });
      lockPhotoScroll(true);
      current.init();
    }catch(_){
      gallery?.destroy();
      gallery=null;
      const fallback=generation===requestGeneration&&view();
      lockPhotoScroll(fallback);
      if(fallback){showPhoto();if(!photo.open)photo.showModal();}
    }finally{galleryLoading=false;}
  }

  function showPhoto(step = 0) {
    photoIndex = Math.max(0, Math.min(photos.length - 1, photoIndex + step));
    const item = photos[photoIndex];
    if (!item) return;
    $('#personal-photo-title').textContent = title(item);
    $('#personal-photo-position').textContent = (photoIndex + 1) + ' / ' + photos.length;
    $('#personal-photo-previous').disabled = photoIndex === 0;
    $('#personal-photo-next').disabled = photoIndex === photos.length - 1;
    $('#personal-photo-error').hidden = true;
    $('#personal-photo').src = original(item);
    $('#personal-photo').alt = title(item);
  }

  function openDetails(item) {
    selected = item;
    $('#personal-item-title').textContent = title(item);
    $('#personal-item-file').textContent = item.name;
    $('#personal-item-name').value = title(item);
    $('#personal-item-error').textContent = '';
    details.showModal();
  }

  function closeContext(focus=false){
    contextMenu?.remove();contextMenu=null;
    if(contextAnchor){contextAnchor.setAttribute('aria-expanded','false');if(focus)contextAnchor.focus();}
    contextAnchor=null;
  }
  function openContext(item,anchor){
    if(contextAnchor===anchor){closeContext(true);return;}
    closeContext();
    contextAnchor=anchor;anchor.setAttribute('aria-expanded','true');
    const menu=contextMenu=element('div','personal-context');
    menu.setAttribute('role','menu');
    const row=(icon,label,callback)=>{
      const control=action('',()=>{closeContext();callback();},'personal-context-action');
      control.setAttribute('role','menuitem');
      control.append(element('span','personal-context-icon',icon),document.createTextNode(label));
      menu.append(control);
    };
    if(item.preview)row(item.kind==='video'?'▶':'↗',item.kind==='video'?'Play':'Open',()=>openItem(item));
    row('✎','Rename',()=>openDetails(item));
    row('↓','Download original',()=>location.assign(original(item)+'?download=1'));
    row('−','Remove from library',()=>{
      selected=item;
      $('#personal-remove-error').textContent='';
      $('#personal-remove-description').textContent=item.source==='master'?
        'Hide this item. The original remains in its server folder.':'Remove the imported copy from this profile.';
      removeDialog.showModal();
    });
    document.body.append(menu);
    const edge=anchor.getBoundingClientRect();
    menu.style.left=Math.max(8,Math.min(window.innerWidth-menu.offsetWidth-8,edge.right-menu.offsetWidth))+'px';
    menu.style.top=(edge.bottom+menu.offsetHeight+8<window.innerHeight ? edge.bottom+4 : Math.max(8,edge.top-menu.offsetHeight-4))+'px';
    menu.firstElementChild.focus({preventScroll:true});
  }
  document.addEventListener('pointerdown',event=>{
    if(contextMenu && !contextMenu.contains(event.target) && !contextAnchor.contains(event.target))closeContext();
  });
  document.addEventListener('keydown',event=>{
    if(!contextMenu)return;
    if(event.key==='Escape'||event.key==='Backspace'){event.preventDefault();closeContext(true);}
    if(['ArrowUp','ArrowDown'].includes(event.key)){
      const items=[...contextMenu.children], at=items.indexOf(document.activeElement);
      items[(at+(event.key==='ArrowDown'?1:items.length-1))%items.length].focus();
      event.preventDefault();
    }
    if(event.key==='Tab')closeContext();
  });
  window.addEventListener('resize',()=>closeContext());
  window.addEventListener('scroll',()=>closeContext(),{passive:true});

  function startTransfer(files, usePaths) {
    if (transfer || !owner || !files.length) return;
    const state = transfer = {owner, cancelled: false, request: null};
    const panel = $('#personal-transfer'), text = $('#personal-transfer-text');
    const progress = $('#personal-transfer-progress'), cancel = $('#personal-transfer-cancel');
    clearTimeout(transferNoticeTimer);
    panel.hidden = cancel.hidden = progress.hidden = false;
    for (const id of ['#personal-import', '#personal-select-folder']) $(id).disabled = true;
    const collection = folder;
    let index = 0, saved = 0, duplicates = 0, errors = [];
    function step() {
      if (transfer !== state) return;
      if (state.cancelled || index === files.length || owner !== state.owner) {
        transfer = null;
        cancel.hidden = progress.hidden = true;
        for (const id of ['#personal-import', '#personal-select-folder']) $(id).disabled = false;
        text.textContent = (state.cancelled ? 'Import cancelled. ' : '') + saved + ' saved' +
          (duplicates ? ' · ' + duplicates + ' already in library' : '') +
          (errors.length ? ' · ' + errors.length + ' failed: ' + errors.slice(0, 4).join(' · ') : '');
        if (owner === state.owner) load();
        if (!errors.length) transferNoticeTimer = setTimeout(() => { panel.hidden = true; }, 5500);
        return;
      }
      const file = files[index++];
      const pieces = usePaths ? (file.webkitRelativePath || file.name).split('/') : [file.name];
      pieces.pop();
      const path = [collection, ...pieces].filter(Boolean).join('/');
      const label = 'Importing ' + index + ' of ' + files.length + ' · ' + file.name;
      text.textContent = label;
      progress.value = 100 * (index - 1) / files.length;
      if (!file.size || file.size > catalog.limit) {
        errors.push(file.name + (file.size ? ' exceeds the server limit' : ' is empty'));
        setTimeout(step, 0);
        return;
      }
      const request = state.request = new XMLHttpRequest();
      request.open('POST', '/api/personal?name=' + encodeURIComponent(file.name) + '&folder=' + encodeURIComponent(path));
      request.setRequestHeader('X-Profile-ID', state.owner);
      request.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
      request.upload.onprogress = change => {
        if (change.lengthComputable) {
          progress.value = 100 * (index - 1 + change.loaded / change.total) / files.length;
          if (change.loaded === change.total) text.textContent = label + ' · Saving…';
        }
      };
      request.onloadend = () => {
        let result;
        try { result = JSON.parse(request.responseText); } catch (_) { result = {}; }
        if (request.status === 201) saved++;
        else if (request.status === 200 && result.duplicate) duplicates++;
        else if (!state.cancelled) errors.push(file.name + ' — ' + (result.error || 'connection interrupted'));
        if (request.status === 401 || request.status === 403 || request.status === 409) state.cancelled = true;
        setTimeout(step, 0);
      };
      request.send(file);
    }
    step();
  }

  function stopTransfer() {
    if (!transfer) return;
    transfer.cancelled = true;
    transfer.request?.abort();
  }

  function cancelNext() {
    clearInterval(countdown);
    pendingNext = null;
    if (nextPanel.hasAttribute('popover')) {
      nextPanel.hidePopover();
      nextPanel.removeAttribute('popover');
    }
    nextPanel.hidden = true;
  }

  function nextVideo(item, queue, callback) {
    cancelNext();
    if (!catalog?.autoplay) return;
    const index = queue.findIndex(entry => entry.id === item.id);
    const next = index >= 0 ? queue[index + 1] : null;
    if (!next || next.folder !== item.folder) return;
    const expected = owner;
    pendingNext = () => {
      const current = catalog?.items.find(entry => entry.id === next.id && entry.folder === item.folder);
      cancelNext();
      if (owner === expected && current) callback(current, queue);
    };
    $('#personal-next-title').textContent = title(next);
    const art = $('#personal-next-art');
    art.hidden = !next.thumbnail;
    if (next.thumbnail) art.src = next.thumbnail;
    const end = Date.now() + 5000;
    const tick = () => {
      const left = Math.ceil((end - Date.now()) / 1000);
      if (left <= 0) pendingNext?.();
      else $('#personal-next-heading').textContent = 'Up next in ' + left + 's';
    };
    tick();
    nextPanel.hidden = false;
    if (typeof nextPanel.showPopover === 'function') {
      nextPanel.setAttribute('popover', 'manual');
      nextPanel.showPopover();
    }
    countdown = setInterval(tick, 200);
  }

  $('#personal-import').onclick = () => $('#personal-files').click();
  $('#personal-select-folder').onclick = () => $('#personal-folder-dialog').showModal();
  $('#personal-folder-cancel').onclick = () => $('#personal-folder-dialog').close();
  const folderPicker = $('#personal-folder-picker');
  const folderChoose = $('#personal-folder-choose');
  if (!('webkitdirectory' in folderPicker)) folderChoose.textContent = 'Choose multiple files instead';
  folderChoose.onclick = () => {
    $('#personal-folder-dialog').close();
    ('webkitdirectory' in folderPicker ? folderPicker : $('#personal-files')).click();
  };
  for (const picker of [folderPicker, $('#personal-files')]) picker.onchange = () => {
    startTransfer([...picker.files], picker === folderPicker);
    picker.value = '';
  };
  $('#personal-transfer-cancel').onclick = stopTransfer;
  $('#personal-refresh').onclick = () => load();
  $('#personal-search').oninput = () => {
    clearTimeout(searchTimer);
    searchTimer=setTimeout(()=>{limit=pageSize();render();},100);
  };
  $('#personal-order').onchange = () => { limit = pageSize(); render(); };
  function saveBrowse(){
    try{localStorage.setItem('lc-personal-view-'+owner,JSON.stringify({mode:browseMode,type:mediaType}));}catch(_){}
    limit=pageSize();closeContext();render();
  }
  $('#personal-mode-browse').onclick=()=>{browseMode='browse';saveBrowse();};
  $('#personal-mode-all').onclick=()=>{browseMode='all';saveBrowse();};
  $('#personal-type').onchange=event=>{mediaType=event.target.value;saveBrowse();};
  $('#personal-next-page').onclick = () => {
    const start = limit;
    limit += pageSize();
    appendCards(start);
    $('#personal-cards').children[start]?.firstElementChild.focus();
  };
  $('#personal-autoplay').onchange = async event => {
    const checkbox = event.target;
    checkbox.disabled = true;
    try {
      await send('/api/personal/manage', {action: 'autoplay', enabled: checkbox.checked});
      catalog.autoplay = checkbox.checked;
    } catch (error) {
      checkbox.checked = catalog?.autoplay === true;
      notice(error.message);
    } finally { checkbox.disabled = false; }
  };
  $('#personal-item-close').onclick = () => details.close();
  $('#personal-rename-form').onsubmit = async event => {
    event.preventDefault();
    try {
      await send('/api/personal/manage', {action: 'rename', id: selected.id, title: $('#personal-item-name').value});
      details.close();
      load();
    } catch (error) { $('#personal-item-error').textContent = error.message; }
  };
  $('#personal-remove-cancel').onclick=()=>removeDialog.close();
  $('#personal-remove-confirm').onclick = async () => {
    try {
      await send('/api/personal/manage', {action: 'remove', id: selected.id});
      removeDialog.close();
      load();
    } catch (error) { $('#personal-remove-error').textContent = error.message; }
  };
  $('#personal-photo-close').onclick = () => photo.close();
  $('#personal-photo-previous').onclick = () => showPhoto(-1);
  $('#personal-photo-next').onclick = () => showPhoto(1);
  $('#personal-photo').onerror = () => { if (photo.open) $('#personal-photo-error').hidden = false; };
  photo.addEventListener('close', () => {lockPhotoScroll(false);$('#personal-photo').removeAttribute('src');});
  photo.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      showPhoto(event.key === 'ArrowLeft' ? -1 : 1);
    }
  });
  $('#personal-play-next').onclick = () => pendingNext?.();
  $('#personal-cancel-next').onclick = cancelNext;
  player.addEventListener('pointerdown', event => { if (!nextPanel.contains(event.target)) cancelNext(); });
  player.addEventListener('keydown', event => {
    if (!nextPanel.contains(event.target) && event.key !== 'Tab') cancelNext();
  });
  return {
    setOwner,
    enter() { if (!catalog) load(); else if(Date.now()-lastRefresh>12000)load(true); else refreshArt(0); },
    leave() { clearTimeout(artTimer); cancelNext(); closeContext(); },
    refresh() { if (!gallery && !document.querySelector('dialog[open]') && !document.querySelector('.personal-context') && Date.now()-lastRefresh>12000) return load(true); },
    importing() {return Boolean(transfer);},
    find(id) { return catalog?.items.find(item => item.id === id); },
    queue() { return visible.filter(item => item.kind === 'video' && item.preview); },
    original, nextVideo, cancelNext,
    progress(id, seconds) {
      if (owner) return send('/api/personal/manage', {action: 'progress', id, seconds}).then(() => {
        const item = catalog?.items.find(entry => entry.id === id);
        if (item) item.position = seconds;
      }).catch(() => {});
    },
  };
};
