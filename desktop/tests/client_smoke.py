"""Exercise the real desktop host and synthetic QA server (never production).

Start server/tests/run_ui_server.py on loopback 8766 first. Synthetic profiles
have PIN 1234. This test changes only that fixture's progress/preferences.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import webview
import client as main
from core import verify_server

found = verify_server('http://127.0.0.1:'+os.getenv('LC_TEST_PORT','8766'), 'a' * 32)
temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ['LOCALCINEMA_DESKTOP_HOME'] = temporary.name
results = []
errors = []
original = webview.create_window


def create(*args, **kwargs):
    api = kwargs.get('js_api')
    if api:
        request = api.request
        def traced(action, value=None):
            print('API:', action, flush=True)
            result = request(action, value)
            print('API completed:', action, flush=True)
            return result
        api.request = traced
    window = original(*args, **kwargs)
    def run():
        def wait(expression, seconds=20):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                value = window.evaluate_js(expression)
                if value:
                    return value
                time.sleep(.2)
            raise AssertionError('Timed out: ' + expression)
        try:
            window.events.loaded.wait(20)
            wait("document.querySelector('#client:not(.hidden)') && document.getElementById('boot').classList.contains('hidden')")
            results.append('Desktop connection screen initializes')
            window.evaluate_js("connect(" + json.dumps(found) + ")")
            wait("document.querySelectorAll('[data-profile]').length===3")
            results.append('Verified server connection opens the shared profile selector')
            window.evaluate_js("window.pywebview.api.request('state').then(()=>window.qaPrivilege='allowed').catch(()=>window.qaPrivilege='blocked')")
            assert wait("window.qaPrivilege") == 'blocked'
            results.append('Remote library cannot invoke privileged desktop management')
            window.evaluate_js("document.querySelector('[data-profile]').click();document.getElementById('profile-pin-input').value='1234';document.getElementById('profile-form').requestSubmit()")
            wait("document.querySelectorAll('#grid [data-play]').length>=3 && !document.getElementById('profile-gate').open")
            results.append('Profile PIN login and catalog retrieval work')
            wait("Array.from(document.querySelectorAll('#grid .poster img')).filter(i=>i.complete&&i.naturalWidth>0).length>=3")
            results.append('Startup artwork loads without requiring playback')
            window.evaluate_js("document.querySelector('#video-wrap video').muted=true;document.querySelector('#grid [data-play]').click()")
            wait("document.querySelector('#video-wrap video').readyState>=2")
            window.evaluate_js("document.querySelector('#video-wrap video').play().catch(e=>window.qaPlayError=String(e))")
            wait("document.querySelector('#video-wrap video').currentTime>1")
            expected='videojs8' if os.getenv('LC_TEST_FALLBACK')=='1' else 'videojs10'
            wait("document.getElementById('player').dataset.engine==="+json.dumps(expected))
            results.append(expected+' decodes and advances synthetic H.264/AAC playback')
            window.evaluate_js("document.querySelector('#video-wrap video').currentTime=35")
            wait("document.querySelector('#video-wrap video').currentTime>=35 && !document.querySelector('#video-wrap video').seeking")
            results.append('HTTP playback seeking works')
            for mode, expected in [('fit','contain'),('crop','cover'),('stretch','fill'),('auto',None)]:
                window.evaluate_js("document.querySelector('[data-fit-mode=\"" + mode + "\"]').click()")
                actual = window.evaluate_js("getComputedStyle(document.querySelector('#video-wrap video')).objectFit")
                if expected:
                    assert actual == expected, (mode, actual)
            results.append('All four display modes update the actual video element')
            window.evaluate_js("document.getElementById('back').click()")
            wait("document.getElementById('player').classList.contains('hidden')")
            window.evaluate_js("document.querySelector('#grid [data-play]').click()")
            wait("document.querySelector('#video-wrap video').currentTime>=34")
            wait("document.getElementById('player').dataset.engine==='videojs10'")
            results.append('Returning to the library and reopening resumes playback; primary player recovers')
            assert window.evaluate_js("(()=>{const root=document.querySelector('video-skin').shadowRoot;return root.querySelectorAll('media-gesture[type=doubletap][pointer=mouse][action=toggleFullscreen]').length===1&&!root.querySelector('media-gesture[type=doubletap][action=seekStep]:not([pointer=touch])')})()")
            if os.getenv('LC_QA_HOLD')=='1':
                print('READY FOR VISUAL GESTURE CHECK',flush=True)
                time.sleep(100)

        except Exception as error:
            errors.append(str(error))
            errors.append(str(window.get_current_url()))
            errors.append(str(window.evaluate_js("document.body.innerText.slice(0,1200)")))
        finally:
            window.destroy()
    threading.Thread(target=run, daemon=True).start()
    return window

webview.create_window = create
timer = threading.Timer(120, lambda: [w.destroy() for w in list(webview.windows)])
timer.daemon = True
timer.start()
main.desktop()
timer.cancel()
print(json.dumps({'passed': results, 'errors': errors}, indent=2))
temporary.cleanup()
if errors or len(results) != 9:
    raise SystemExit(1)
