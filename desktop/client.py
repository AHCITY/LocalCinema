"""Viewer-only entry point. No server code, admin API, or process manager imports."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import sys
import threading
import webbrowser
import urllib.parse
import webview
from connection import VERSION, user_home, atomic_json, discover, verify_server, local_ips, http_origin
from native import attach_fullscreen
from updates import Updates


def desktop():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    home = user_home()
    home.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('localcinema.client')
    try:
        logger.addHandler(RotatingFileHandler(home / 'client.log', maxBytes=131072, backupCount=1, encoding='utf-8'))
    except OSError:
        pass  # A diagnostic file is optional.
    config_path = home / 'client.json'
    config = {'lastServer': None}
    try:
        saved = json.loads(config_path.read_text(encoding='utf-8'))
        last = saved.get('lastServer') if isinstance(saved, dict) else None
        if isinstance(last, dict) and isinstance(last.get('url'), str) and isinstance(last.get('id'), str):
            config['lastServer'] = last
    except (OSError, ValueError):
        pass
    closed = threading.Event()
    updater = Updates(home, root)
    reminded = set()
    class Api:
        def __init__(self):
            self.home_url = None
            self.ready = threading.Event()
            self.lock = threading.Lock()
            self.menu_key = ''
            self.menu_origin = None
        def request(self, action, value=None):
            self.ready.wait(5)
            if action in ('home','menu_servers','menu_verify','open_local_folder','library_update'):
                value = value if isinstance(value,dict) else {}
                current_url = window.get_current_url()
                with self.lock:
                    allowed = (self.menu_key and value.get('key') == self.menu_key
                               and http_origin(current_url) == self.menu_origin
                               and self.menu_origin == http_origin((config['lastServer'] or {}).get('url')))
                if not allowed:
                    raise PermissionError('Use the LocalCinema viewer controls.')
                try:
                    if action == 'home':
                        return {'ok': True, 'url': self.home_url+'#choose'}
                    if action == 'library_update':
                        release = updater.state()['release']
                        version = release['version'] if release else None
                        with self.lock:
                            remind = bool(version and version not in reminded)
                            if value.get('ack') == version and version:
                                reminded.add(version)
                        return {'ok': True, 'version': version, 'remind': remind, 'url': self.home_url+'#updates'}
                    last = config.get('lastServer') or {}
                    if action == 'menu_servers':
                        return {'ok': True, 'servers': [row for row in discover(last or None) if row['id'] != last.get('id')]}
                    if action == 'menu_verify':
                        found = verify_server(value['url'],value['id'])
                        with self.lock:
                            atomic_json(config_path, {'lastServer': found})
                            config['lastServer'] = found
                        return {'ok': True, 'url': found['url']}
                    current = urllib.parse.urlsplit(current_url or '')
                    if current.hostname not in {'localhost','127.0.0.1','::1',*local_ips()}:
                        return {'ok':False,'error':'Choose a master folder on the computer running the server.'}
                    atomic_json(home / 'personal-folder-picker.request', {})
                    return {'ok': True}
                except (OSError, ValueError, KeyError):
                    return {'ok':False,'error':'The server could not be reached. Your current connection is unchanged.'}
            if not self.home_url or (window.get_current_url() or '').split('#')[0] != self.home_url:
                raise PermissionError('Only the connection screen can manage this connection.')
            try:
                if action == 'update_state':
                    return {'ok': True, **updater.state()}
                if action == 'update_check':
                    updater.check(manual=True)
                    return {'ok': True}
                if action == 'update_page':
                    state = updater.state()
                    webbrowser.open((state['release'] or {}).get('page', state['releasesUrl']))
                    return {'ok': True}
                if action == 'update_download':
                    if (Path(sys.executable).resolve().parent.parent / 'Server' / 'LocalCinema.Server.exe').is_file():
                        raise ValueError('Use LocalCinema Server to update this App + Server installation.')
                    updater.download()
                    return {'ok': True}
                if action == 'update_install':
                    if (Path(sys.executable).resolve().parent.parent / 'Server' / 'LocalCinema.Server.exe').is_file():
                        raise ValueError('Use LocalCinema Server to update this App + Server installation.')
                    updater.install()
                    threading.Timer(.5, window.destroy).start()
                    return {'ok': True}
                if action == 'state':
                    with self.lock:
                        return {'ok': True, 'version': VERSION, **config}
                if action == 'discover':
                    with self.lock:
                        remembered = config['lastServer']
                    return {'ok': True, 'servers': discover(remembered)}
                if action == 'connect':
                    found = verify_server(value['url'], value.get('id'))
                    with self.lock:
                        config['lastServer'] = found
                        try:
                            atomic_json(config_path, {'lastServer': found})
                        except OSError:
                            logger.warning('Could not save the connected server', exc_info=True)
                    return {'ok': True, 'url': found['url']}
                raise ValueError('Choose a LocalCinema server.')
            except (OSError, ValueError, KeyError, TypeError) as error:
                logger.warning('Connection action %s failed', action, exc_info=True)
                if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError):
                    message = str(error)
                elif isinstance(error, TimeoutError):
                    message = 'The server did not respond. Check its address and make sure both devices are on the same network.'
                else:
                    message = 'Could not reach this LocalCinema server. Check the address shown in LocalCinema Server.'
                return {'ok': False, 'error': message}
    api = Api()
    window = webview.create_window('LocalCinema', str(root / 'ui/client.html'), js_api=api,
        width=1280, height=800, min_size=(800,560), background_color='#101010')
    attach_fullscreen(window)
    def loaded():
        url = (window.get_current_url() or '').split('#')[0]
        with api.lock:
            api.menu_key = ''
            api.menu_origin = None
            if api.home_url is None:
                api.home_url = url
                api.ready.set()
            origin = http_origin(url)
            if not origin or url == api.home_url or origin != http_origin((config['lastServer'] or {}).get('url')):
                return
            api.menu_origin = origin
            key = api.menu_key = secrets.token_hex(16)
        source = (root / 'ui/viewer-tools.js').read_text(encoding='utf-8')
        # Recheck in the document to cover navigation between URL lookup and script execution.
        scheme, host, port = origin
        window.run_js(f'if (location.protocol === {json.dumps(scheme + ":")} && '
                      f'location.hostname === {json.dumps(host)} && '
                      f'Number(location.port || {443 if scheme == "https" else 80}) === {port}) {{'
                      + source.replace('__LOCALCINEMA_KEY__', json.dumps(key)) + '}')
    window.events.loaded += loaded
    def close():
        closed.set()
        updater.stop.set()
    window.events.closed += close
    def monitor():
        updater.start()
        failures = 0
        while not closed.wait(5):
            last = config.get('lastServer')
            if not last or not api.home_url or (window.get_current_url() or '').split('#')[0] == api.home_url:
                failures = 0
                continue
            try:
                verify_server(last['url'], last.get('id'))
                failures = 0
            except (OSError, ValueError):
                failures += 1
                if failures >= 2:
                    window.load_url(api.home_url + '#offline')
                    failures = 0
    # Persistent server cookies use the server's origin; setup itself needs no fixed port.
    webview.settings['DEFAULT_HTTP_PORT'] = 0
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
    webview.settings['ALLOW_DOWNLOADS'] = True
    webview.start(monitor, gui='edgechromium' if os.name=='nt' else 'gtk', private_mode=False,
                  storage_path=str(home / 'ClientWebView'))


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    try:
        desktop()
    except Exception:
        from errors import show_startup_error
        show_startup_error()
