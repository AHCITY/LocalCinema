/* ES5 entry point shared by desktop and older browsers. */
(function () {
  if (location.search !== '?legacy') {
    try {
      new Function('const x={...{a:1}}; let y=x?.a ?? 0; async function f(){await Promise.resolve(y);}');
      if (window.fetch && window.HTMLDialogElement && Element.prototype.replaceChildren) {
        location.replace('/#personal');
        return;
      }
    } catch (ignore) {}
  }
  function byId(id) { return document.getElementById(id); }
  var form = byId('personal-upload'), picker = byId('personal-files');
  var grid = byId('personal-grid'), preview = byId('personal-preview');
  var status = byId('upload-status'), progress = byId('upload-progress');
  var message = byId('personal-message'), more = byId('personal-more');
  var owner, limit, items = [], rendered = 0, active, cancelled, selected;

  function json(request) {
    try { return JSON.parse(request.responseText); } catch (ignore) { return {}; }
  }

  function load() {
    var request = new XMLHttpRequest();
    byId('personal-refresh').disabled = true;
    message.textContent = 'Refreshing…';
    request.open('GET', '/api/personal');
    request.timeout = 12000;
    request.onloadend = function () {
      byId('personal-refresh').disabled = false;
      if (request.status !== 200) {
        message.textContent = request.status === 401 ? 'Choose a profile to open your personal media. ' :
          'The server could not load Personal Media. Check your connection and refresh.';
        if (request.status === 401) {
          owner = null;
          form.hidden = true;
          grid.textContent = '';
          more.hidden = true;
          closePreview();
          var signIn = document.createElement('a');
          signIn.href = '/';
          signIn.textContent = 'Sign in';
          message.appendChild(signIn);
        }
        return;
      }
      var value = json(request);
      owner = value.profileId;
      limit = value.limit;
      form.hidden = !owner;
      byId('personal-profile').textContent = value.profileName || '';
      items = value.items || [];
      message.textContent = items.length ? '' : 'Your personal media library is empty.';
      grid.textContent = '';
      rendered = 0;
      showMore();
    };
    request.send();
  }

  function size(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  }

  function closePreview() {
    var video = byId('personal-preview-media').querySelector('video');
    if (video) { video.pause(); video.removeAttribute('src'); video.load(); }
    preview.hidden = true;
    byId('personal-preview-media').textContent = '';
    if (selected && grid.contains(selected)) selected.focus();
    selected = null;
  }

  function openPreview(item, control) {
    closePreview();
    var media = document.createElement(item.kind === 'video' ? 'video' : 'img');
    if (item.kind === 'video') {
      media.controls = true;
      media.setAttribute('playsinline', '');
    } else media.alt = item.name;
    byId('personal-playback-error').hidden = true;
    media.onerror = function () { byId('personal-playback-error').hidden = false; };
    media.src = '/personal-file/' + item.id;
    byId('personal-preview-media').appendChild(media);
    byId('personal-preview-title').textContent = item.name;
    byId('personal-save').href = media.src + '?download=1';
    preview.hidden = false;
    selected = control;
    preview.focus();
    preview.scrollIntoView();
  }

  function showMore() {
    var first;
    var fragment = document.createDocumentFragment();
    items.slice(rendered, rendered + 48).forEach(function (item) {
      var card = document.createElement('article');
      card.className = 'personal-item';
      var button = document.createElement(item.preview ? 'button' : 'div');
      var art = document.createElement('span');
      art.className = 'personal-art';
      art.textContent = item.kind === 'photo' ? 'Photo' : item.kind === 'video' ? 'Video' : 'Original file';
      if (item.kind === 'photo' && item.preview && item.size <= 1024 * 1024 && 'loading' in HTMLImageElement.prototype) {
        var photo = document.createElement('img');
        photo.alt = '';
        photo.loading = 'lazy';
        photo.onerror = function () { this.hidden = true; };
        photo.src = '/personal-file/' + item.id;
        art.appendChild(photo);
      }
      var name = document.createElement('strong');
      name.textContent = item.name;
      name.title = item.name;
      var detail = document.createElement('small');
      detail.textContent = size(item.size);
      button.appendChild(art);
      button.appendChild(name);
      button.appendChild(detail);
      if (item.preview) button.onclick = function () { openPreview(item, button); };
      var save = document.createElement('a');
      save.href = '/personal-file/' + item.id + '?download=1';
      save.textContent = 'Save original';
      save.setAttribute('aria-label', 'Save original ' + item.name);
      card.appendChild(button);
      card.appendChild(save);
      if (!first) first = item.preview ? button : save;
      fragment.appendChild(card);
    });
    rendered += fragment.childNodes.length;
    grid.appendChild(fragment);
    more.hidden = rendered >= items.length;
    return first;
  }

  function submit(event) {
    event.preventDefault();
    if (!owner || active || !picker.files || !picker.files.length) return;
    var files = Array.prototype.slice.call(picker.files), index = 0, saved = 0, errors = [];
    var uploadOwner = owner;
    cancelled = false;
    picker.disabled = byId('upload-start').disabled = byId('personal-refresh').disabled = true;
    byId('upload-cancel').hidden = progress.hidden = false;
    function next() {
      if (cancelled || index >= files.length) {
        active = null;
        picker.disabled = byId('upload-start').disabled = false;
        byId('upload-cancel').hidden = progress.hidden = true;
        status.textContent = (cancelled ? 'Upload cancelled. ' : '') + saved + ' of ' + files.length + ' files saved.' +
          (errors.length ? '\n' + errors.join('\n') : '');
        if (!cancelled && !errors.length) picker.value = '';
        load();
        return;
      }
      var file = files[index++];
      if (!file.size || file.size > limit) {
        errors.push(file.name + (file.size ? ' is larger than the 20 GB limit.' : ' is empty.'));
        setTimeout(next, 0);
        return;
      }
      var request = active = new XMLHttpRequest();
      var label = 'File ' + index + ' of ' + files.length + ' · ' + file.name;
      progress.value = 0;
      status.textContent = label;
      request.open('POST', '/api/personal?name=' + encodeURIComponent(file.name));
      request.setRequestHeader('X-Profile-ID', uploadOwner);
      request.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
      request.upload.onprogress = function (change) {
        if (!change.lengthComputable) return;
        var percent = Math.floor(100 * change.loaded / change.total);
        progress.value = percent;
        status.textContent = label + (percent < 100 ? ' · ' + percent + '%' : ' · Saving on server…');
      };
      request.onloadend = function () {
        if (request.status === 201) saved++;
        else if (!cancelled) errors.push(file.name + ' — ' + (json(request).error || 'Connection lost. Please retry.'));
        if (request.status === 401 || request.status === 409) index = files.length;
        next();
      };
      request.send(file);
    }
    next();
  }

  byId('personal-refresh').onclick = load;
  byId('personal-close').onclick = closePreview;
  more.onclick = function () { var first = showMore(); if (first) first.focus(); };
  form.onsubmit = submit;
  byId('upload-cancel').onclick = function () { cancelled = true; if (active) active.abort(); };
  document.addEventListener('keydown', function (event) {
    if ((event.key === 'Escape' || event.keyCode === 27) && !preview.hidden) closePreview();
  });
  load();
})();
