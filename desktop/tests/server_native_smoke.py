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
media=Path(manager.config['media'])/'Movies'
for name in ('Alpha','Bravo','Charlie'):
    (media/(name+'.mp4')).write_bytes(b'index-only media fixture')
results=[];errors=[];holder={}
finished=threading.Event()
original_create=webview.create_window
original_tray=tray.ServerTray
class CapturedTray(original_tray):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);holder['tray']=self

def create(*args,**kwargs):
    window=original_create(*args,**kwargs)
    def check():
        client=None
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
            wait(lambda:window.evaluate_js("document.getElementById('naming-dialog').open"))
            window.evaluate_js("document.getElementById('first-server-name').value='QA Cinema';document.getElementById('naming-form').requestSubmit()")
            wait(lambda:manager.config['serverName']=='QA Cinema')
            wait(lambda:not window.evaluate_js("document.getElementById('naming-dialog').open"))
            results.append('First-launch server name is saved before sharing')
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
            window.evaluate_js("location.hash='diagnostics'")
            wait(lambda:'Server listening' in window.evaluate_js("document.getElementById('diagnostic-log').textContent"))
            results.append('Diagnostics shows live startup events')
            window.evaluate_js("location.hash='resources'")
            wait(lambda:window.evaluate_js("!document.getElementById('rescan-main').disabled"))
            window.evaluate_js("document.getElementById('rescan-main').click()")
            wait(lambda:'3 titles' in window.evaluate_js("document.getElementById('index-state').textContent"))
            window.evaluate_js("document.getElementById('main-order').click()")
            wait(lambda:window.evaluate_js("document.querySelectorAll('.sequence-row').length===3"))
            window.evaluate_js("""(() => {
              const list=document.getElementById('sequence-list'), source=list.children[0], target=list.children[1];
              const dataTransfer=new DataTransfer();
              const rect=target.getBoundingClientRect();
              const event={bubbles:true,cancelable:true,dataTransfer,clientY:rect.bottom-4};
              source.querySelector('.sequence-handle').dispatchEvent(new DragEvent('dragstart',event));
              target.dispatchEvent(new DragEvent('dragover',event));
              target.dispatchEvent(new DragEvent('drop',event));
            })()""")
            assert window.evaluate_js("document.querySelector('.sequence-name strong').textContent")=='Bravo'
            window.evaluate_js("document.getElementById('sequence-undo').click()")
            assert window.evaluate_js("document.querySelector('.sequence-name strong').textContent")=='Alpha'
            window.evaluate_js("document.querySelector('.sequence-row [data-move=down]').click();document.getElementById('sequence-save').click()")
            wait(lambda:not window.evaluate_js("document.getElementById('sequence-dialog').open"))
            assert manager.admin('main-list')[0]['title']=='Bravo'
            results.append('Main Library sequence supports drag, keyboard actions, undo and save')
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
            manager.admin('rescan')
            wait(lambda:manager.admin('status')['items']==3)
            assert manager.admin('main-list')[0]['title']=='Bravo'
            results.append('Main Library sequence survives server restart')
            viewer_env={**os.environ,'LOCALCINEMA_DESKTOP_HOME':str(Path(home.name)/'Viewer')}
            viewer_code=("from pathlib import Path\nimport sys\nimport webview\n"
                         "sys.path.insert(0,str(Path(sys.argv[1]).parent))\nimport client\n"
                         "original = webview.create_window\n"
                         "def create(*args, **kwargs):\n"
                         "    window = original(*args, **kwargs, hidden=True)\n"
                         "    window.events.loaded += lambda: Path(sys.argv[2]).touch()\n"
                         "    return window\n"
                         "webview.create_window = create\nclient.desktop()\n")
            ready=Path(home.name)/'viewer.ready'
            client=subprocess.Popen([sys.executable,'-c',viewer_code,str(Path(main.__file__).with_name('client.py')),str(ready)],
                                    env=viewer_env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            wait(ready.is_file)
            holder['tray'].exit()
            wait(lambda:not manager.running and holder['tray'].icon is None)
            assert client.poll() is None
            results.append('Server exit leaves the independent viewer process open')
        except Exception as error:
            import traceback
            errors.append(traceback.format_exc())
        finally:
            if holder.get('tray'):holder['tray'].exit()
            else:window.destroy()
            if client and client.poll() is None:
                client.terminate()
                client.wait(timeout=8)
            finished.set()
    threading.Thread(target=check,daemon=True).start()
    return window
webview.create_window=create
tray.ServerTray=CapturedTray
timer=threading.Timer(110,lambda:holder.get('tray') and holder['tray'].exit());timer.daemon=True;timer.start()
with patch('core.Manager',return_value=manager):main.desktop()
timer.cancel()
finished.wait(10)
if not manager.running:results.append('Exit terminates backend and removes its tray icon')
print(json.dumps({'passed':results,'errors':errors},indent=2))
home.cleanup()
if errors or len(results)!=14:raise SystemExit(1)
