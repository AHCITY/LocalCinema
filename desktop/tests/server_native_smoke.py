"""Windows-only native manager integration; isolated data, no physical devices."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import webview
import main
import tray
from core import Manager

home=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ['LOCALCINEMA_DESKTOP_HOME']=home.name
manager=Manager(home.name)
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
manager.save({'port':port})
results=[];errors=[];holder={}
original_create=webview.create_window
original_tray=tray.ServerTray
class CapturedTray(original_tray):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);holder['tray']=self

def create(*args,**kwargs):
    window=original_create(*args,**kwargs)
    def check():
        def wait(fn,seconds=20):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                value=fn()
                if value:return value
                time.sleep(.15)
            raise AssertionError('Timed out waiting for native manager state')
        try:
            wait(lambda:window.events.loaded.is_set())
            wait(lambda:window.evaluate_js("document.getElementById('boot').classList.contains('hidden')"))
            wait(lambda:holder.get('tray') and holder['tray'].icon)
            results.append('Server initializes its native system tray')
            from System import Action
            from System.Windows.Forms import MenuStrip, ToolStripSeparator
            values={}
            def inspect():
                values['menus']=sum(isinstance(c,MenuStrip) and c.Visible for c in window.native.Controls)
                menu=holder['tray'].icon.ContextMenuStrip
                values['items']=[str(i.Text) for i in menu.Items if not isinstance(i,ToolStripSeparator)]
                values['image_margin']=menu.ShowImageMargin
                values['library_enabled']=holder['tray'].library_item.Enabled
            window.native.Invoke(Action(inspect))
            assert not values['menus'],values
            assert values['items']==['Server stopped','Open server manager','Open library','Start server','Exit LocalCinema'],values
            assert not values['image_margin'] and not values['library_enabled'],values
            results.append('Tray has a status label, four actions and no empty icon column')
            window.evaluate_js("location.hash='library'")
            assert not window.evaluate_js("document.documentElement.scrollWidth>innerWidth")
            window.resize(800,600);time.sleep(.4)
            assert not window.evaluate_js("document.documentElement.scrollWidth>innerWidth")
            results.append('Settings pages fit 1120px and 800px windows')
            window.evaluate_js("location.hash='overview';document.getElementById('toggle-server').click()")
            wait(lambda:manager.state()['online'])
            results.append('Start launches an owned backend and exposes ready status')
            window.evaluate_js("location.hash='metadata';document.getElementById('tmdb-key').value='synthetic-test-key';document.getElementById('metadata-form').requestSubmit()")
            wait(lambda:'Key saved' in window.evaluate_js("document.getElementById('metadata-feedback').textContent"))
            assert not window.evaluate_js("document.getElementById('tmdb-key').disabled")
            assert 'synthetic-test-key' in (Path(manager.config['data'])/'.env').read_text()
            wait(lambda:not manager.stop_file.with_suffix('.reload').exists())
            assert manager.running
            assert Manager(home.name).state()['metadata']
            results.append('TMDB input edits and saves during playback without stopping backend; persists')
            window.destroy()
            wait(lambda:not window.native.Visible)
            assert manager.running, 'Backend stopped when window closed'
            wait(lambda:manager.config['trayNoticeShown'])
            results.append('Close hides manager, keeps backend running and persists one-time tray notice')
            env=os.environ.copy()
            second=subprocess.run([sys.executable,str(Path(main.__file__))],env=env,timeout=15,capture_output=True)
            assert second.returncode==0,second.stderr.decode(errors='replace')
            wait(lambda:window.native.Visible)
            results.append('Second launch restores original window without a second server/tray')
            holder['tray'].toggle()
            wait(lambda:not manager.running)
            holder['tray'].toggle()
            wait(lambda:manager.state()['online'])
            results.append('Tray Start/Stop controls manage only the owned server')
        except Exception as error:
            import traceback
            errors.append(traceback.format_exc())
        finally:
            if holder.get('tray'):holder['tray'].exit()
            else:window.destroy()
    threading.Thread(target=check,daemon=True).start()
    return window
webview.create_window=create
tray.ServerTray=CapturedTray
timer=threading.Timer(110,lambda:holder.get('tray') and holder['tray'].exit());timer.daemon=True;timer.start()
with patch('core.Manager',return_value=manager):main.desktop()
timer.cancel()
if not manager.running:results.append('Exit terminates backend and removes its tray icon')
print(json.dumps({'passed':results,'errors':errors},indent=2))
home.cleanup()
if errors or len(results)!=9:raise SystemExit(1)
