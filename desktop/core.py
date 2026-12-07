"""Desktop connection and process management. No GUI or third-party imports."""
from __future__ import annotations
import ipaddress
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from connection import VERSION, user_home, atomic_json, private_address, normalize_address, verify_server, local_ips, discover, server_name


def media_tools_path(configured=''):
    locations = [configured] if configured else []
    local = os.environ.get('LOCALAPPDATA')
    if os.name == 'nt' and local:
        locations.append(str(Path(local) / 'Microsoft' / 'WinGet' / 'Links'))
    locations.append(os.environ.get('PATH', ''))
    return os.pathsep.join(locations)


class Manager:
    START_TIMEOUT = 20

    def __init__(self, home=None, command=None):
        self.home = Path(home or user_home())
        self.home.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            self.home.chmod(0o700)
        self.config_path = self.home / 'desktop.json'
        defaults = {'media': str(self.home / 'Library'), 'data': str(self.home / 'Server'),
                    'port': 8000, 'autostart': False, 'lastServer': None, 'tools': '', 'trayNoticeShown': False,
                    'serverName': '', 'advancedEffects': True, 'mediaFolders': []}
        fresh = not self.config_path.exists()
        try:
            saved = json.loads(self.config_path.read_text(encoding='utf-8'))
            if isinstance(saved, dict):
                for key in defaults:
                    value = saved.get(key)
                    if key in ('media', 'data', 'tools') and isinstance(value, str) and not any(c in value for c in '\n\r\x00') and (value or key == 'tools'):
                        defaults[key] = value
                    elif key == 'port' and type(value) is int and 1024 <= value <= 65535:
                        defaults[key] = value
                    elif key == 'mediaFolders' and isinstance(value, list):
                        defaults[key] = [path for path in value[:64] if isinstance(path, str) and path
                                         and not any(char in path for char in '\n\r\x00')]
                    elif key in ('autostart', 'trayNoticeShown', 'advancedEffects') and type(value) is bool:
                        defaults[key] = value
                    elif key == 'lastServer' and isinstance(value, dict) and isinstance(value.get('url'), str) and isinstance(value.get('id'), str):
                        defaults[key] = value
                    elif key == 'serverName' and value:
                        try:
                            defaults[key] = server_name(value)
                        except ValueError:
                            pass
        except (OSError, ValueError, TypeError):
            pass
        self.config = defaults
        self.process = None
        self.start_deadline = None
        self.command = command
        self.lock = threading.RLock()
        self.admin_lock = threading.Lock()
        self.error = ''
        self.log_handle = None
        self.stop_file = None
        self.compat_process = None
        self.compat_job = None
        self.compat_status = ''
        if fresh:
            self.create_default_library()

    def create_default_library(self):
        library = self.home / 'Library'
        for name in ('Movies', 'TV Shows', 'Posters', 'Thumbnails'):
            (library / name).mkdir(parents=True, exist_ok=True)
        return str(library)

    def save(self, changes):
        with self.lock:
            if self.running and any(field in changes for field in ('media','mediaFolders','data','tools','port')):
                raise ValueError('Stop this server before changing its folders or port.')
            updated = dict(self.config)
            port = int(changes.get('port', updated['port']))
            if not 1024 <= port <= 65535:
                raise ValueError('Choose a port between 1024 and 65535.')
            for field in ('media', 'data', 'tools'):
                if field in changes:
                    raw = str(changes[field]).strip()
                    if '\n' in raw or '\r' in raw or '\x00' in raw:
                        raise ValueError('Invalid folder path.')
                    updated[field] = str(Path(raw).expanduser().resolve()) if raw else ''
            if not updated['data'] or not updated['media']:
                raise ValueError('Choose media and data folders.')
            updated.update(port=port, autostart=bool(changes.get('autostart', updated['autostart'])))
            if type(changes.get('advancedEffects')) is bool:
                updated['advancedEffects']=changes['advancedEffects']
            atomic_json(self.config_path, updated)
            self.config = updated

    def edit_media_folders(self, paths, remove=False):
        with self.lock:
            if self.running:
                raise ValueError('Stop sharing before changing the Main Library folders.')
            folders = list(self.config['mediaFolders'])
            for value in paths:
                if remove:
                    folders = [path for path in folders if path != value]
                    continue
                path = Path(value).resolve(strict=True)
                storage = (Path(self.config['data']) / '.media_server_data').resolve()
                if not path.is_dir() or path == path.parent or path.is_relative_to(storage):
                    raise ValueError('Choose an accessible media folder.')
                if str(path) not in folders and path != Path(self.config['media']).resolve():
                    folders.append(str(path))
            if len(folders) > 64:
                raise ValueError('Choose up to 64 additional library folders.')
            updated = {**self.config, 'mediaFolders': folders}
            atomic_json(self.config_path, updated)
            self.config = updated

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    def rename(self, value):
        name = server_name(value)
        with self.lock:
            updated = {**self.config, 'serverName': name}
            atomic_json(self.config_path, updated)
            self.config = updated
            if self.running and self.stop_file:
                atomic_json(self.stop_file.with_suffix('.name'), name)
        return name

    def admin(self, action, value=None):
        # The backend accepts commands only from this per-process mailbox in the
        # OS user's desktop data directory. It is never reachable via HTTP.
        with self.admin_lock:
            with self.lock:
                flag = self.stop_file
                if not self.running or not flag or not flag.with_suffix('.ready').is_file():
                    raise ValueError('Start your server in this manager first.')
            request = flag.with_suffix('.admin')
            response = flag.with_suffix('.result')
            nonce = secrets.token_hex(16)
            atomic_json(request, {'id': nonce, 'action': action, 'value': value})
            try:
                deadline = time.monotonic() + 6
                while self.running and time.monotonic() < deadline:
                    try:
                        result = json.loads(response.read_text(encoding='utf-8'))
                        if result['id'] == nonce:
                            if 'error' in result:
                                raise ValueError(result['error'])
                            return result['value']
                    except FileNotFoundError:
                        pass
                    time.sleep(.08)
                raise ValueError('The server did not answer this request. Try again after it finishes its current work.')
            finally:
                response.unlink(missing_ok=True)

    def diagnostics(self):
        entries = []
        for name in ('diagnostics.log.1', 'diagnostics.log'):
            try:
                with (self.home / name).open('rb') as stream:
                    stream.seek(max(0, os.fstat(stream.fileno()).st_size - 65536))
                    data = stream.read(65536).decode('utf-8', 'replace')
                for line in data.splitlines():
                    try:
                        event = json.loads(line)
                        if all(isinstance(event.get(key), str) for key in ('time', 'level', 'message')):
                            entries.append({key: event[key][:180] for key in ('time', 'level', 'message')})
                    except (ValueError, TypeError, AttributeError):
                        continue
            except OSError:
                continue
        try:
            free = shutil.disk_usage(self.config['data']).free
        except OSError:
            free = None
        return {'entries': entries[-300:], 'version': VERSION,
                'platform': platform.system(), 'availableBytes': free, 'running': self.running}

    def system_startup(self, enable=None):
        args = [str(Path(sys.executable).resolve())]
        if not getattr(sys, 'frozen', False):
            args.append(str(Path(__file__).with_name('main.py').resolve()))
        args.append('--system-startup')
        if os.name == 'nt':
            import winreg
            key_path = r'Software\Microsoft\Windows\CurrentVersion\Run'
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                                winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if enable is not None else 0)) as key:
                if enable:
                    winreg.SetValueEx(key, 'LocalCinema Server', 0, winreg.REG_SZ, subprocess.list2cmdline(args))
                try:
                    current, _ = winreg.QueryValueEx(key, 'LocalCinema Server')
                    if enable is False:
                        winreg.DeleteValue(key, 'LocalCinema Server')
                        return False
                    return bool(current)
                except FileNotFoundError:
                    return False
        path = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'autostart' / 'localcinema-server.desktop'
        if enable is True:
            def quote(arg):
                if any(ord(c) < 32 for c in arg):
                    raise ValueError('The install path cannot be used for login startup.')
                for char in ('\\', '"', '`', '$'):
                    arg = arg.replace(char, '\\' + char)
                return '"' + arg.replace('%', '%%').replace('\\', '\\\\') + '"'
            command = ' '.join(map(quote, args))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('[Desktop Entry]\nType=Application\nName=LocalCinema Server\nExec=' + command + '\nTerminal=false\n', encoding='utf-8')
        elif enable is False:
            path.unlink(missing_ok=True)
        return path.is_file()

    def metadata_key(self, value):
        with self.lock:
            value = str(value).strip()
            if not value or len(value) > 2048 or any(c in value for c in '\n\r\x00'):
                raise ValueError('Enter a valid TMDB API key or read access token.')
            path = Path(self.config['data']) / '.env'
            path.parent.mkdir(parents=True, exist_ok=True)
            original = path.read_text(encoding='utf-8-sig') if path.exists() else ''
            # Preserve downloader configuration and unrelated private settings.
            lines = [line for line in original.splitlines()
                     if line.partition('=')[0].strip() not in ('TMDB_API_KEY', 'TMDB_READ_ACCESS_TOKEN')]
            lines.append(('TMDB_READ_ACCESS_TOKEN=' if value.startswith('eyJ') else 'TMDB_API_KEY=') + value)
            temp = path.with_suffix('.tmp')
            temp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            if os.name != 'nt':
                temp.chmod(0o600)
            os.replace(temp, path)
            if self.running and self.stop_file:
                self.stop_file.with_suffix('.reload').write_text('metadata', encoding='ascii')

    def validate_key(self, value):
        value = str(value).strip()
        if not value:
            try:
                for line in (Path(self.config['data']) / '.env').read_text(encoding='utf-8-sig').splitlines():
                    key, separator, saved = line.partition('=')
                    if separator and key.strip() in ('TMDB_API_KEY', 'TMDB_READ_ACCESS_TOKEN') and saved.strip():
                        value = saved.strip().strip('\"\'')
            except OSError:
                pass
        if not value or len(value) > 2048 or any(c in value for c in '\r\n\x00'):
            raise ValueError('Enter a TMDB API key or read token first.')
        headers = {'Accept': 'application/json', 'User-Agent': 'LocalCinema/1.3'}
        url = 'https://api.themoviedb.org/3/authentication'
        if value.startswith('eyJ'):
            headers['Authorization'] = 'Bearer ' + value
        else:
            url += '?' + urllib.parse.urlencode({'api_key': value})
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=8) as response:
                data = json.loads(response.read(4096))
            if not isinstance(data, dict) or not data.get('success'):
                raise ValueError('TMDB could not validate this key.')
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise ValueError('TMDB rejected this key. Check the copied value and try again.') from None
            raise ValueError('TMDB is unavailable. Try again later.') from None
        except json.JSONDecodeError:
            raise ValueError('TMDB returned an unexpected response. Try again later.') from None
        except OSError:
            raise ValueError('Could not reach TMDB. Check this computer’s internet connection.') from None
        return True

    def start(self):
        with self.lock:
            if self.running:
                return
            self.error = ''
            media = Path(self.config['media'])
            if not any(folder.is_dir() for folder in [media, *map(Path, self.config['mediaFolders'])]):
                raise ValueError('Choose an existing media folder first.')
            with socket.socket() as probe:
                if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    probe.bind(('0.0.0.0', self.config['port']))
                except OSError:
                    try:
                        verify_server('http://127.0.0.1:' + str(self.config['port']))
                    except (OSError, ValueError):
                        pass
                    else:
                        raise ValueError('A server already uses this port. Open its library, or choose another port. This app will not stop a server it did not start.') from None
                    raise ValueError('This port is unavailable. Close the app using it, or choose another port in Connection options.') from None
            data = Path(self.config['data'])
            data.mkdir(parents=True, exist_ok=True)
            if os.name != 'nt':
                data.chmod(0o700)
            log = self.home / 'server.log'
            if log.exists() and log.stat().st_size > 2 * 1024 * 1024:
                os.replace(log, log.with_suffix('.previous.log'))
            if self.log_handle:
                self.log_handle.close()
            self.log_handle = log.open('a', encoding='utf-8')
            env = os.environ.copy()
            env['LOCALCINEMA_HOME'] = str(data)
            env['LOCALCINEMA_SERVER_NAME'] = self.config['serverName'] or 'LocalCinema'
            env['LOCALCINEMA_DIAGNOSTIC_FILE'] = str(self.home / 'diagnostics.log')
            env['PYTHONUNBUFFERED'] = '1'
            self.stop_file = self.home / ('stop-' + secrets.token_hex(16))
            env['LOCALCINEMA_STOP_FILE'] = str(self.stop_file)
            env['LOCALCINEMA_READY_FILE'] = str(self.stop_file.with_suffix('.ready'))
            env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
            env['PATH'] = media_tools_path(self.config['tools'])
            args = self.command or ([sys.executable] if getattr(sys, 'frozen', False)
                    else [sys.executable, str(Path(__file__).with_name('main.py'))])
            try:
                folders = [arg for path in self.config['mediaFolders'] for arg in ('--media-folder', path)]
                self.process = subprocess.Popen([*args, '--backend', '--media', str(media), *folders, '--port', str(self.config['port']), '--host', '0.0.0.0'],
                    stdin=subprocess.DEVNULL, stdout=self.log_handle, stderr=subprocess.STDOUT,
                    env=env, encoding='utf-8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except OSError:
                self.stop()
                raise
            self.start_deadline = time.monotonic() + self.START_TIMEOUT

    def stop(self):
        with self.lock:
            process = self.process
            if process is not None and process.poll() is None:
                try:
                    self.stop_file.write_text('stop', encoding='ascii')
                    process.wait(timeout=6)
                except (OSError, subprocess.TimeoutExpired):
                    process.kill()
                    process.wait(timeout=3)
            if process and process.stdin:
                process.stdin.close()
            self.process = None
            self.start_deadline = None
            if self.stop_file:
                self.stop_file.unlink(missing_ok=True)
                for suffix in ('.reload', '.ready', '.name', '.applying-name', '.admin', '.processing', '.result'):
                    self.stop_file.with_suffix(suffix).unlink(missing_ok=True)
                self.stop_file = None
            if self.log_handle:
                self.log_handle.close()
                self.log_handle = None

    def prepare_compatible(self, filename):
        with self.lock:
            if self.compat_process and self.compat_process.poll() is None:
                raise ValueError('A compatible copy is already being prepared.')
            self._compatibility_result()
            if not getattr(sys,'frozen',False):
                server_path = str(Path(__file__).resolve().parents[1] / 'server')
                if server_path not in sys.path:sys.path.insert(0,server_path)
            from compatibility import plan
            primary = Path(self.config['media']).resolve()
            source = Path(filename).resolve(strict=True)
            roots = [primary, *[Path(path).resolve() for path in self.config['mediaFolders']]]
            root = next((path for path in roots if source.is_relative_to(path)), primary)
            job = plan(root, source, Path(self.config['data'])/'.media_server_data',
                       media_tools_path(self.config['tools']), namespaced=root != primary)
            log = (self.home/'compatibility.log').open('w',encoding='utf-8')
            try:
                self.compat_process = subprocess.Popen(job['args'],stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            finally:log.close()
            self.compat_job = job
            self.compat_status = 'Preparing a compatible copy… You can keep browsing.'

    def _compatibility_result(self):
        process = self.compat_process
        if process is None or process.poll() is None:return
        from compatibility import commit
        job = self.compat_job
        try:
            if process.returncode:raise ValueError('Preparation failed. Check the complete source file and FFmpeg diagnostics.')
            commit(job)
            self.compat_status = 'Compatible copy ready. It is offered if direct browser playback fails.'
        except (OSError,ValueError) as error:
            self.compat_status = str(error) if isinstance(error,ValueError) else 'Could not save the compatible copy. Check folder permissions and free space.'
        finally:
            job['temp'].unlink(missing_ok=True)
            self.compat_process = None;self.compat_job = None

    def close(self):
        self.stop()
        with self.lock:
            self._compatibility_result()
            if self.compat_process and self.compat_process.poll() is None:
                self.compat_process.terminate()
                try:self.compat_process.wait(timeout=3)
                except subprocess.TimeoutExpired:self.compat_process.kill();self.compat_process.wait()
            if self.compat_job:self.compat_job['temp'].unlink(missing_ok=True)
            self.compat_process = None;self.compat_job = None

    def state(self):
        with self.lock:
            self._compatibility_result()
            port = self.config['port']
            online = False
            if self.running and self.stop_file:
                online = self.stop_file.with_suffix('.ready').is_file()
            elif not self.running:
                try:
                    verify_server('http://127.0.0.1:' + str(port))
                    online = True
                except (OSError, ValueError):
                    pass
            if self.process and self.process.poll() is not None:
                self.stop()
                self.error = 'The server stopped before it was available. Open diagnostics for the local server log.'
            elif self.running and online:
                self.start_deadline = None
            elif self.running and self.start_deadline is not None and time.monotonic() >= self.start_deadline:
                self.stop()
                self.error = 'The server did not become ready in time. Open diagnostics, then try Start again.'
        env = Path(self.config['data']) / '.env'
        configured = False
        try:
            configured = any(line.strip() and not line.lstrip().startswith('#') and line.partition('=')[0].strip() in ('TMDB_API_KEY', 'TMDB_READ_ACCESS_TOKEN') and line.partition('=')[2].strip() for line in env.read_text(encoding='utf-8-sig').splitlines())
        except OSError:
            pass
        tools = self.config['tools']
        ffmpeg = shutil.which('ffmpeg', path=media_tools_path(tools))
        return {'version': VERSION, 'config': self.config, 'online': online, 'owned': self.running,
                'urls': [f'http://{x}:{port}' for x in local_ips()],
                'localUrl': f'http://127.0.0.1:{port}', 'metadata': configured,
                'thumbnails': bool(ffmpeg), 'error': self.error, 'compatibility':self.compat_status, 'preparing':bool(self.compat_process and self.compat_process.poll() is None)}
