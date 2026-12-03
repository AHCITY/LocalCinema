'use strict';

const $ = selector => document.querySelector(selector);
const results = $('#servers');
const status = $('#discovery-status');
const error = $('#connection-error');
let connecting = false;
let searchEpoch = 0;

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
  searchEpoch++;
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
  }
}

async function search(auto = false) {
  if (connecting) return;
  const epoch = ++searchEpoch;
  showError();
  showDiscovery('Looking on your network…', true);
  results.replaceChildren();
  try {
    const {servers} = await request('discover');
    if (epoch !== searchEpoch) return;
    for (const server of servers) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'server-choice';
      const address = document.createElement('span');
      address.textContent = server.url;
      const action = document.createElement('span');
      action.textContent = 'Connect';
      button.append(address, action);
      button.onclick = () => connect(server);
      results.append(button);
    }
    showDiscovery(servers.length ? 'Choose a server below.' : 'No servers found on your network.');
    if (auto && servers.length === 1) connect(servers[0]);
  } catch (failure) {
    if (epoch !== searchEpoch) return;
    showDiscovery('Discovery is unavailable.');
    showError(failure.message);
  }
}

$('#discover').onclick = () => search();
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
  $('.version').textContent = 'v' + state.version;
  if (state.lastServer) {
    $('#address').value = state.lastServer.url;
    $('#saved-address').textContent = state.lastServer.url;
    $('#saved-server').classList.remove('hidden');
    $('#reconnect').onclick = () => connect(state.lastServer);
  }
  search(location.hash !== '#choose');
});
