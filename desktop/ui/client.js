'use strict';

const $ = selector => document.querySelector(selector);
const results = $('#servers');
const status = $('#discovery-status');
const error = $('#connection-error');
let connecting = false;
let remembered = null;
let previousServer = null;
let ready = false;
let searching = false;
let searchTimer;
let retryDelay = 3000;
let displayedServers = '';

function queueSearch(delay = retryDelay) {
  clearTimeout(searchTimer);
  if (ready && !connecting && !document.hidden) {
    searchTimer = setTimeout(() => search(false, true), delay);
  }
}

function deviceIcon(type) {
  const shapes = {
    computer: 'M3 4h18v12H3z M8 21h8 M12 16v5',
    laptop: 'M5 5h14v12H5z M5 17l-3 3h20l-3-3',
    phone: 'M7 2h10v20H7z M11 18h2',
    tv: 'M3 5h18v14H3z M7 22h10',
    server: 'M3 4h18v7H3z M3 13h18v7H3z M7 8h.1 M7 17h.1'
  };
  const icon = document.createElement('span');
  icon.className = 'server-device-icon';
  icon.setAttribute('aria-hidden', 'true');
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg'), path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.5');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  path.setAttribute('d', Object.prototype.hasOwnProperty.call(shapes, type) ? shapes[type] : shapes.server);
  svg.append(path);
  icon.append(svg);
  return icon;
}

function serverRow(server) {
  const row = document.createElement('div');
  row.className = 'server-result';
  const info = document.createElement('div');
  info.className = 'server-description';
  const name = document.createElement('strong');
  name.textContent = server.name || 'LocalCinema';
  const availability = document.createElement('small');
  availability.textContent = remembered && remembered.id === server.id ? 'Available · Previously connected' : 'Available on your network';
  info.append(name, availability);
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'secondary';
  button.textContent = 'Connect';
  button.setAttribute('aria-label', 'Connect to ' + name.textContent);
  button.onclick = () => connect(server);
  const details = document.createElement('details');
  details.className = 'server-address-details';
  const summary = document.createElement('summary');
  summary.textContent = 'Address';
  const address = document.createElement('span');
  address.textContent = server.url;
  details.append(summary, address);
  row.append(deviceIcon(server.device), info, button, details);
  return row;
}

async function request(action, value) {
  const result = await window.pywebview.api.request(action, value);
  if (!result.ok) throw Error(result.error || 'Could not connect.');
  return result;
}

function showError(message = '') {
  error.textContent = message;
  error.classList.toggle('hidden', !message);
}

function showDiscovery(message, searching = false) {
  status.lastElementChild.textContent = message;
  status.firstElementChild.classList.toggle('hidden', !searching);
  $('#discover').disabled = searching;
}

function setConnecting(busy) {
  connecting = busy;
  for (const button of document.querySelectorAll('.connection button')) button.disabled = busy;
  $('#address').readOnly = busy;
  $('#connect').textContent = busy ? 'Connecting…' : 'Connect';
}

async function connect(server) {
  if (connecting) return;
  const trigger = document.activeElement;
  clearTimeout(searchTimer);
  showError();
  setConnecting(true);
  try {
    const result = await request('connect', server);
    location.assign(result.url);
  } catch (failure) {
    setConnecting(false);
    showDiscovery(results.childElementCount ? 'Choose a server below.' : 'Search for servers or enter an address.');
    showError(failure.message);
    trigger.focus();
    queueSearch();
  }
}

async function search(auto = false, quiet = false) {
  if (connecting || searching) return;
  searching = true;
  clearTimeout(searchTimer);
  if (!quiet) {
    showError();
    showDiscovery('Looking on your network…', true);
  }
  try {
    const {servers} = await request('discover');
    if (connecting) return;
    const snapshot = JSON.stringify(servers);
    // Keep active buttons and open details intact when a background search refreshes the list.
    if (snapshot !== displayedServers && (!quiet || (!results.contains(document.activeElement)
        && !results.querySelector('details[open]')))) {
      results.replaceChildren(...servers.map(serverRow));
      displayedServers = snapshot;
    }
    const available = results.childElementCount;
    showDiscovery(available ? 'Choose a server below.' : location.hash === '#offline'
      ? 'Your server went offline. It will appear here when it is available again.'
      : 'Waiting for a server on your network…');
    retryDelay = available ? 20000 : Math.min(20000, retryDelay * 2);
    previousServer = remembered && servers.find(server => server.id === remembered.id);
    if (auto && !document.hidden && !document.querySelector('dialog[open]')
        && document.activeElement !== $('#address') && (previousServer || !remembered && servers.length === 1)) {
      await connect(previousServer || servers[0]);
    }
  } catch (failure) {
    if (!quiet) {
      showDiscovery('Discovery is unavailable.');
      showError(failure.message);
    }
  } finally {
    searching = false;
    queueSearch();
  }
}

$('#discover').onclick = () => {
  retryDelay = 3000;
  search();
};
document.addEventListener('visibilitychange', () => queueSearch(0));
window.addEventListener('online', () => queueSearch(0));
$('#connect-form').onsubmit = event => {
  event.preventDefault();
  connect({url: $('#address').value.trim()});
};

window.addEventListener('pywebviewready', async () => {
  $('#client').classList.remove('hidden');
  $('#boot').classList.add('hidden');
  let state;
  try {
    state = await request('state');
  } catch (failure) {
    showDiscovery('Connection preferences are unavailable.');
    showError(failure.message);
    return;
  }
  ready = true;
  $('.version').textContent = 'v' + state.version;
  if (state.lastServer) {
    remembered = state.lastServer;
    $('#address').value = state.lastServer.url;
    $('#saved-address').textContent = state.lastServer.name || 'LocalCinema';
    $('#saved-server').classList.remove('hidden');
    $('#reconnect').onclick = async () => {
      if (!previousServer) await search();
      if (!connecting) await connect(previousServer || remembered);
    };
  }
  search(location.hash !== '#choose' && location.hash !== '#updates');
});
