"""Loopback-only stream fault proxy for emulator tests; never proxies production."""
import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

check = http.client.HTTPConnection('127.0.0.1', 8765, timeout=4)
try:
    check.request('GET', '/api/health')
    assert json.loads(check.getresponse().read())['serverId'] == 'a' * 32
finally:
    check.close()

lock = threading.Lock()
state = {'armed': False, 'faults': 0, 'mediaRequests': 0}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.proxy()

    def do_POST(self):
        self.proxy()

    def do_HEAD(self):
        self.proxy()

    def proxy(self):
        size = min(16384, int(self.headers.get('Content-Length', '0')))
        body = self.rfile.read(size) if size else None
        if self.path == '/__fault':
            with lock:
                if self.command == 'POST':
                    state.update(armed=True, faults=0, mediaRequests=0)
                result = json.dumps(state).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(result)))
            self.end_headers()
            self.wfile.write(result)
            return
        fail = False
        if self.path.startswith('/media/') and self.command == 'GET':
            with lock:
                state['mediaRequests'] += 1
                if state['armed']:
                    state['armed'] = False
                    state['faults'] += 1
                    fail = True
        upstream = http.client.HTTPConnection('127.0.0.1', 8765, timeout=8)
        try:
            headers = {k: v for k, v in self.headers.items() if k.lower() not in ('host', 'connection')}
            upstream.request(self.command, self.path, body, headers)
            response = upstream.getresponse()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() not in ('connection', 'server', 'date'):
                    self.send_header(key, value)
            self.end_headers()
            if fail:
                # Real incomplete HTTP body: exceeds the app's 25-second watchdog.
                time.sleep(35)
                return
            if self.command != 'HEAD':
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (OSError, http.client.HTTPException):
            pass
        finally:
            upstream.close()

print('Emulator stream fault proxy: 127.0.0.1:8766', flush=True)
ThreadingHTTPServer(('127.0.0.1', 8766), Handler).serve_forever()
