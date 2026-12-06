"""Native-engine smoke check, isolated from real profiles. Run under Xvfb on Ubuntu.

Tests the actual DOM/JS bridge, not a mock browser. Does not expose a test bridge
in shipping builds. Optional screenshot is the rendered test window only.
"""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import webview
from core import Manager
from native import attach_fullscreen

errors = []
results = []
temp = tempfile.TemporaryDirectory()
manager = Manager(Path(temp.name))
with socket.socket() as port_probe:
    port_probe.bind(('127.0.0.1', 0))
    manager.save({'port': port_probe.getsockname()[1]})

class Api:
    def request(self, action, value=None):
        if action == 'state':
            return {'ok': True, 'mode': 'server', **manager.state()}
        return {'ok': True}

page = Path(__file__).resolve().parents[1] / 'ui/index.html'
window = webview.create_window('LocalCinema QA', str(page), js_api=Api(), width=1120, height=800)
attach_fullscreen(window)
def check():
    try:
        if not window.events.loaded.wait(25):
            raise AssertionError('Native engine did not load')
        for _ in range(100):
            value = window.evaluate_js("({ready:document.getElementById('boot').classList.contains('hidden'),text:document.getElementById('status-text').textContent,overflow:document.documentElement.scrollWidth>innerWidth})")
            if value and value.get('ready'):
                break
            time.sleep(.1)
        assert value['ready'], 'Bridge did not initialize'
        assert value['text'] == 'Stopped', value
        assert not value['overflow'], value
        results.append('Native engine loads shared UI and Python bridge without horizontal overflow')
        window.evaluate_js("document.getElementById('settings-form').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('port').value='9000'")
        assert window.evaluate_js("document.getElementById('port').value") == '9000'
        results.append('Server controls remain editable and responsive')
        # Fullscreen event wiring exists before navigation to the movie library.
        assert getattr(window, '_lc_fullscreen_attached', False)
        results.append('Native fullscreen event handlers attached')
    except Exception as error:
        errors.append(str(error))
    finally:
        window.destroy()
timer = threading.Timer(45, window.destroy)
timer.daemon = True
timer.start()
webview.start(check, gui='edgechromium' if os.name == 'nt' else 'gtk', private_mode=True)
timer.cancel()
temp.cleanup()
print(json.dumps({'passed': results, 'errors': errors}, indent=2))
if errors or len(results) != 3:
    raise SystemExit(1)
