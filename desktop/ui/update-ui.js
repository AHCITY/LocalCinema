'use strict';
(() => {
  const action = async name => {
    const value = await window.pywebview.api.request('update_' + name);
    if (!value.ok) throw Error(value.error || 'The update operation could not complete.');
    return value;
  };
  const byId = id => document.getElementById('updates-' + id);
  const toggle = byId('toggle'), dialog = byId('dialog');
  const status = byId('status'), progress = byId('progress');
  let timer, reminded;
  async function refresh() {
    try {
      const state = await action('state');
      const release = state.release;
      toggle.textContent = release ? 'Update available' : 'Check for updates';
      if (release && reminded!==release.version && !document.hidden && !document.querySelector('dialog[open]')) {
        reminded=release.version;
        dialog.showModal();
        clearInterval(timer);
        timer=setInterval(refresh,950);
      }
      if (!dialog.open) return;
      status.textContent = state.message || ({
        checking:'Checking GitHub…', current:'You’re up to date.',
        available:release ? 'LocalCinema ' + release.version + ' is available.' : 'Checking for updates…',
        downloading:'Downloading and verifying…', downloaded:'The update is verified and ready to install.',
      })[state.status] || 'Checking for updates…';
      byId('details').hidden = !release?.notes;
      byId('notes').textContent = release?.notes || '';
      progress.hidden = state.status !== 'downloading';
      progress.value = state.percent;
      byId('release').hidden = state.canDownload && Boolean(release);
      byId('download').hidden = !release || !state.canDownload || state.verified || state.status === 'downloading';
      byId('install').hidden = !state.verified;
    } catch (error) {
      if (dialog.open) status.textContent = error.message;
    }
  }
  toggle.onclick = async () => {
    dialog.showModal();
    try { await action('check'); await refresh(); }
    catch (error) { status.textContent = error.message; }
    clearInterval(timer);
    timer = setInterval(refresh, 950);
  };
  dialog.addEventListener('close', () => clearInterval(timer));
  byId('close').onclick = () => dialog.close();
  for (const [id, method] of [['release', 'page'], ['download', 'download'], ['install', 'install']]) {
    byId(id).onclick = async () => {
      try { await action(method); await refresh(); }
      catch (error) { clearInterval(timer); status.textContent = error.message; }
    };
  }
  addEventListener('pywebviewready', () => {
    if(location.hash==='#updates')toggle.click();
    else refresh();
    setInterval(() => { if (!document.hidden && !dialog.open) refresh(); }, 30000);
  });
})();
