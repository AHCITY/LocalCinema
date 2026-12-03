"""LocalCinema desktop host. Uses WebView2 on Windows and GTK/WebKit on Ubuntu."""
from __future__ import annotations
import atexit
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.parse
import webbrowser

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))


def backend():
    # The same binary runs the bundled server, without opening a GUI.
    from core import user_home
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
    def commands():
        flag = os.environ.get('LOCALCINEMA_STOP_FILE')
        if flag:
            while not stop.wait(.5):
                reload_file = Path(flag).with_suffix('.reload')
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
                if Path(flag).is_file():
                    stop.set()
    threading.Thread(target=commands, daemon=True).start()
    sys.argv.remove('--backend')
    def mark_ready():
        flag = os.environ.get('LOCALCINEMA_READY_FILE')
        if flag:
            Path(flag).touch()
    server.main(stop_event=stop, on_ready=mark_ready)


def desktop():
    import webview
    from core import Manager
    from native import attach_fullscreen
    manager = Manager()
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
            if not self.home_url or window.get_current_url().split('#')[0] != self.home_url:
                raise PermissionError('Administration is available only in this server window.')
            with self.lock:
                try:
                    if action == 'state':
                        return {'ok':True, 'mode':'server', 'background':os.name=='nt' or bool(tray and tray.available), **manager.state()}
                    if action == 'save': manager.save(value)
                    elif action == 'start': manager.start()
                    elif action == 'stop': manager.stop()
                    elif action == 'key': manager.metadata_key(value)
                    elif action == 'validate': manager.validate_key(value)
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
                            import subprocess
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
        if api.home_url is None:
            api.home_url=window.get_current_url().split('#')[0]
            api.ready.set()
    window.events.loaded += loaded
    def open_library():
        try:
            state = manager.state()
            if not state['online']:
                raise ValueError('Start the server before opening its library.')
            viewer=webview.create_window('LocalCinema',state['localUrl'],width=1280,height=800,min_size=(800,560),background_color='#101010')
            attach_fullscreen(viewer)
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
        if manager.config.get('autostart'):
            try: manager.start()
            except (OSError,ValueError) as error: manager.error=str(error)
    webview.settings['DEFAULT_HTTP_PORT']=0
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER']=True
    try:
        webview.start(start,gui='edgechromium' if os.name=='nt' else 'gtk',private_mode=False,
                    storage_path=str(manager.home/'ServerWebView'))
    finally:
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
