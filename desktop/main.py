"""LocalCinema desktop host. Uses WebView2 on Windows and GTK/WebKit on Ubuntu."""
from __future__ import annotations
import atexit
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import webbrowser

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))


def backend():
    # The same binary runs the bundled server, without opening a GUI.
    from connection import atomic_json, server_name, user_home
    os.environ.setdefault('LOCALCINEMA_HOME', str(user_home() / 'Server'))
    home = Path(os.environ['LOCALCINEMA_HOME'])
    home.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:
        sys.stdout = (home / 'backend.log').open('a', encoding='utf-8')
        sys.stderr = sys.stdout
    if not getattr(sys, 'frozen', False):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
    import server
    if getattr(sys, 'frozen', False):
        server.APP_DIR = ROOT / 'server'
    stop = threading.Event()
    def commands(http):
        flag = os.environ.get('LOCALCINEMA_STOP_FILE')
        if flag:
            flag = Path(flag)
            update_name = flag.with_suffix('.name')
            admin_request = flag.with_suffix('.admin')
            reload_file = flag.with_suffix('.reload')
            while not stop.wait(.2):
                if flag.is_file():
                    stop.set()
                    return
                if update_name.is_file():
                    try:
                        # Claim the message before a newer rename can replace it.
                        claimed = update_name.with_suffix('.applying-name')
                        update_name.replace(claimed)
                        try:
                            http.display_name = server_name(json.loads(claimed.read_text(encoding='utf-8')))
                            http.report("Info", "Server display name updated.")
                        finally:
                            claimed.unlink(missing_ok=True)
                    except (OSError, ValueError):
                        http.report("Warning", "Server display name could not be updated live.")
                if reload_file.is_file():
                    values = {'TMDB_API_KEY':'','TMDB_READ_ACCESS_TOKEN':''}
                    try:
                        for line in (home / '.env').read_text(encoding='utf-8-sig').splitlines():
                            key, separator, value = line.partition('=')
                            if separator and key.strip() in values:
                                values[key.strip()] = value.strip().strip('"\'')
                        with server.TMDB_SETTINGS_LOCK:
                            os.environ.update(values)
                        reload_file.unlink(missing_ok=True)
                    except OSError:
                        pass
                if admin_request.is_file():
                    try:
                        claimed = admin_request.with_suffix('.processing')
                        admin_request.replace(claimed)
                        try:
                            msg = json.loads(claimed.read_text(encoding='utf-8'))
                        finally:
                            claimed.unlink(missing_ok=True)
                        result = {'id': msg['id']}
                        try:
                            result['value'] = server.admin_command(http, msg['action'], msg.get('value'))
                        except ValueError as error:
                            result['error'] = str(error)
                        except OSError:
                            result['error'] = 'The server could not complete this operation. Check folder access and free space.'
                        atomic_json(flag.with_suffix('.result'), result)
                    except (OSError, ValueError, TypeError, KeyError):
                        http.report("Warning", "A server management request could not be processed.")
    sys.argv.remove('--backend')
    def mark_ready():
        flag = os.environ.get('LOCALCINEMA_READY_FILE')
        if flag:
            Path(flag).touch()
    def start_commands(http):
        threading.Thread(target=commands, args=(http,), name='desktop-commands', daemon=True).start()
    server.main(stop_event=stop, on_ready=mark_ready, on_start=start_commands)


def desktop():
    import webview
    from core import Manager
    from updates import Updates
    manager = Manager()
    updates = Updates(manager.home, ROOT)
    folder_request = manager.home / 'personal-folder-picker.request'
    instance = tray = None
    if os.name == 'nt':
        from tray import SingleInstance
    else:
        from tray_linux import SingleInstance
    instance = SingleInstance(manager.home)
    if not instance.acquired:
        instance.close()
        return
    class Api:
        def __init__(self):
            self.home_url = None
            self.ready = threading.Event()
            self.lock = threading.Lock()
        def request(self, action, value=None):
            self.ready.wait(5)
            if not self.home_url or (window.get_current_url() or '').split('#')[0] != self.home_url:
                raise PermissionError('Administration is available only in this server window.')
            with self.lock:
                try:
                    if action == 'state':
                        return {'ok':True, 'mode':'server', 'background':os.name=='nt' or bool(tray and tray.available), **manager.state()}
                    if action == 'update_state':
                        return {'ok': True, **updates.state()}
                    if action == 'save': manager.save(value)
                    elif action == 'start': manager.start()
                    elif action == 'stop':
                        if manager.running and manager.stop_file and manager.stop_file.with_suffix('.ready').exists():
                            work = manager.admin('status')
                            if work['activeImports']:
                                raise ValueError('Personal Media is importing. Wait for the upload to finish, then stop sharing.')
                            if work['streamingDevices'] and not window.create_confirmation_dialog(
                                'Stop sharing?', 'A device is receiving media now. Stopping may interrupt playback.'):
                                return {'ok': True}
                        manager.stop()
                    elif action == 'key': manager.metadata_key(value)
                    elif action == 'validate': manager.validate_key(value)
                    elif action == 'tmdb': webbrowser.open('https://www.themoviedb.org/settings/api')
                    elif action == 'update_check': updates.check(manual=True)
                    elif action == 'update_download': updates.download()
                    elif action == 'update_page':
                        update = updates.state()
                        webbrowser.open((update['release'] or {}).get('page') or update['releasesUrl'])
                    elif action == 'update_install':
                        if manager.state()['online'] or manager.compat_process:
                            raise ValueError('Stop sharing and finish any media preparation before restarting for the update.')
                        updates.install()
                        tray.exit()
                    elif action == 'rename':
                        return {'ok': True, 'name': manager.rename(value)}
                    elif action == 'system-startup':
                        return {'ok': True, 'enabled': manager.system_startup(value if isinstance(value, bool) else None)}
                    elif action == 'diagnostics':
                        return {'ok': True, **manager.diagnostics()}
                    elif action == 'export-diagnostics':
                        selected = window.create_file_dialog(webview.FileDialog.SAVE, save_filename='LocalCinema-diagnostics.json')
                        if selected:
                            destination = Path(selected[0] if isinstance(selected, (tuple, list)) else selected)
                            from connection import atomic_json
                            atomic_json(destination, manager.diagnostics())
                        return {'ok': True, 'saved': bool(selected)}
                    elif action == 'personal-folder-pick':
                        selected = window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=True)
                        if selected:
                            folders = list(selected) if isinstance(selected, (tuple, list)) else [selected]
                            manager.admin('personal-folder', {'profile': value, 'path': folders, 'operation': 'add'})
                        return {'ok': True, 'saved': bool(selected)}
                    elif action in {'status', 'rescan', 'profiles', 'personal-info', 'personal-thumbnail',
                                    'personal-order', 'personal-cache', 'main-list', 'main-thumbnail', 'main-order'}:
                        return {'ok': True, 'result': manager.admin(action, value)}
                    elif action == 'personal-folder-remove':
                        return {'ok': True, 'result': manager.admin('personal-folder', {**value, 'operation': 'remove'})}
                    elif action == 'main-folders-pick':
                        selected = window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=True)
                        if selected:
                            manager.edit_media_folders(selected if isinstance(selected, (tuple, list)) else [selected])
                        return {'ok': True, 'saved': bool(selected)}
                    elif action == 'main-folder-remove':
                        manager.edit_media_folders([value], remove=True)
                    elif action == 'browse':
                        folder = str(value or '')
                        if not Path(folder).is_dir():
                            folder = str(Path(manager.config['media']))
                        selected = window.create_file_dialog(webview.FileDialog.FOLDER, directory=folder)
                        return {'ok':True,'path':selected[0] if selected else None}
                    elif action == 'prepare':
                        selected=window.create_file_dialog(webview.FileDialog.OPEN,directory=manager.config['media'],allow_multiple=False,file_types=('Video files (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.m4v;*.wmv;*.ts)',))
                        if selected and window.create_confirmation_dialog('Prepare a compatible copy?', 'Choose only a fully downloaded video. This creates an additional H.264/AAC MP4 copy and can take time and disk space. Unsupported video/audio is converted with possible quality loss. Text subtitles are retained where possible; image subtitles and attachments are omitted. The original stays unchanged. Continue?'):
                            manager.prepare_compatible(selected[0])
                    elif action == 'default':
                        return {'ok':True,'path':manager.create_default_library()}
                    elif action == 'watch': open_library()
                    elif action == 'logs':
                        if os.name == 'nt': os.startfile(str(manager.home))
                        else:
                            subprocess.Popen(['xdg-open',str(manager.home)])
                    elif action == 'ffmpeg': webbrowser.open('https://ffmpeg.org/download.html')
                    elif action == 'exit':
                        if tray: tray.exit()
                        else: window.destroy()
                    else: raise ValueError('Unknown action.')
                    return {'ok':True}
                except (OSError,ValueError,KeyError,TypeError) as error:
                    return {'ok':False,'error':str(error) if isinstance(error,ValueError) else 'Could not finish. Check folder access, the server port and your network.'}
    api = Api()
    window = webview.create_window('LocalCinema Server',str(ROOT/'ui/index.html'),js_api=api,
                width=1120,height=800,min_size=(800,600),background_color='#101010')
    def loaded():
        url = window.get_current_url()
        if api.home_url is None and url:
            api.home_url=url.split('#')[0]
            api.ready.set()
    window.events.loaded += loaded
    def open_library():
        try:
            state = manager.state()
            if not state['online']:
                raise ValueError('Start the server before opening its library.')
            if os.name == 'nt' and getattr(sys, 'frozen', False):
                viewer = Path(sys.executable).resolve().parent.parent / 'Client' / 'LocalCinema.exe'
                if viewer.is_file():
                    subprocess.Popen([str(viewer)], env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
                    return
            if os.name != 'nt':
                viewer = shutil.which('localcinema')
                if viewer:
                    subprocess.Popen([viewer])
                    return
            webbrowser.open(state['localUrl'])
        except (OSError,ValueError):
            manager.error='Start the server before opening its library.'
    if os.name == 'nt':
        from tray import ServerTray
    else:
        from tray_linux import ServerTray
    tray=ServerTray(window,manager,instance,open_library)
    def closing():
        if tray and tray.closing() is False:
            return False
        if (not tray or (os.name!='nt' and not tray.available)) and manager.running and not window.create_confirmation_dialog('Stop server?','Closing stops the server. Keep this window minimized to continue streaming.'):
            return False
        manager.stop()
    window.events.closing += closing
    atexit.register(manager.close)
    def start():
        updates.start()
        if manager.config.get('serverName') and (manager.config.get('autostart') or '--system-startup' in sys.argv):
            try: manager.start()
            except (OSError,ValueError) as error: manager.error=str(error)
        import time
        while not updates.stop.wait(1):
            if not folder_request.is_file():
                continue
            try:
                fresh = 0 <= time.time() - folder_request.stat().st_mtime < 15
                folder_request.unlink()
                if fresh:
                    tray.show()
                    window.run_js("location.hash='resources';")
            except (OSError, webview.errors.WebViewException):
                pass
    webview.settings['DEFAULT_HTTP_PORT']=0
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER']=True
    try:
        webview.start(start,gui='edgechromium' if os.name=='nt' else 'gtk',private_mode=False,
                    storage_path=str(manager.home/'ServerWebView'))
    finally:
        updates.stop.set()
        manager.close()
        if os.name!='nt' and tray: tray.cleanup()
        if instance: instance.close()


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    try:
        backend() if '--backend' in sys.argv else desktop()
    except Exception:
        from errors import show_startup_error
        show_startup_error()
