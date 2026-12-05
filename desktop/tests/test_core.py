import copy
import http.server
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Manager, normalize_address, verify_server, discover


class Health(http.server.BaseHTTPRequestHandler):
    identity = 'a' * 32
    def do_GET(self):
        body = json.dumps({'service': 'localcinema', 'protocol': 1, 'status': 'ready', 'serverId': self.identity}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.manager = Manager(self.home / 'app')
    def tearDown(self):
        self.manager.stop()
        self.temp.cleanup()
    def test_private_addresses_only(self):
        self.assertEqual(normalize_address('127.0.0.1:8766'), 'http://127.0.0.1:8766')
        self.assertEqual(normalize_address('[::1]:8000'), 'http://[::1]:8000')
        for value in ['https://8.8.8.8', 'file:///tmp/a', 'http://user:pass@localhost', 'localhost/a', 'localhost?x=1', '127.0.0.1:99999', '127.0.0.1:0']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_address(value)
    def test_corrupt_config_uses_safe_defaults(self):
        for content in ['not json', '[]', '{"port": "bad", "data": null, "media": 5, "autostart": "true", "lastServer": []}']:
            self.manager.config_path.write_text(content)
            manager = Manager(self.manager.home)
            self.assertEqual(manager.config['port'], 8000)
            self.assertIsInstance(manager.config['data'], str)
            self.assertFalse(manager.config['autostart'])
            self.assertIsNone(manager.config['lastServer'])

    def test_server_name_preserves_library_and_rejects_controls(self):
        before = self.manager.config['media']
        self.assertEqual(self.manager.rename('  Living   Room 2  '), 'Living Room 2')
        for value in ('', 'A\u200bB', '\tRoom', 'Room/TV', 'A' * 33):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.manager.rename(value)
        recovered = Manager(self.manager.home)
        self.assertEqual(recovered.config['serverName'], 'Living Room 2')
        self.assertEqual(recovered.config['media'], before)

    def test_private_server_management_rename_and_logs(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        self.manager.save({'port': port})
        self.manager.rename('First Room')
        self.manager.start()
        address = f'http://127.0.0.1:{port}'
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline and not self.manager.state()['online']:
            time.sleep(.05)
        initial = verify_server(address)
        self.assertEqual(initial['name'], 'First Room')
        self.assertEqual(initial['device'], 'computer')
        self.manager.rename('Cinema 2')
        self.assertEqual(self.manager.admin('profiles'), [])
        self.assertEqual(verify_server(address, initial['id'])['name'], 'Cinema 2')
        self.assertEqual(self.manager.admin('status')['items'], 0)
        self.manager.stop()
        events = self.manager.diagnostics()['entries']
        self.assertTrue(any('listening' in item['message'] for item in events))
        self.assertTrue(any('stopped' in item['message'] for item in events))
        self.assertNotIn(str(self.manager.home), json.dumps(events))
    def test_failed_save_does_not_mutate_config(self):
        before = copy.deepcopy(self.manager.config)
        with self.assertRaises(ValueError):
            self.manager.save({'media': str(self.home), 'data': ''})
        self.assertEqual(self.manager.config, before)
    def test_preferences_and_private_key_persist(self):
        self.manager.save({'media': str(self.home), 'data': str(self.home / 'data'), 'port': 18342})
        data = Path(self.manager.config['data'])
        data.mkdir()
        (data / '.env').write_text('DOWNLOAD_EXPERIMENTAL=true\nTMDB_API_KEY=old\n')
        self.manager.metadata_key('test-private-key')
        self.assertIn('DOWNLOAD_EXPERIMENTAL=true', (data / '.env').read_text())
        self.assertNotIn('old', (data / '.env').read_text())
        self.assertEqual(Manager(self.manager.home).config['port'], 18342)
        with patch('core.verify_server', side_effect=OSError), patch('core.local_ips', return_value=[]):
            state = self.manager.state()
        self.assertTrue(state['metadata'])
        self.assertNotIn('test-private-key', json.dumps(state))
    def test_health_identity_and_foreign_ownership(self):
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Health)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = 'http://127.0.0.1:' + str(server.server_port)
        try:
            with patch('ssl.create_default_context', side_effect=FileNotFoundError('missing TLS data')):
                self.assertEqual(verify_server(url)['id'], 'a' * 32)
            with self.assertRaises(ValueError):
                verify_server(url, 'b' * 32)
            with patch('core.local_ips', return_value=[]):
                self.assertEqual(discover({'url': url, 'id': 'a' * 32})[0]['url'], url)
            self.manager.save({'media': str(self.home), 'port': server.server_port})
            with self.assertRaisesRegex(ValueError, 'already uses'):
                self.manager.start()
            self.manager.stop()
            self.assertEqual(verify_server(url)['id'], 'a' * 32)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    def test_default_library_is_idempotent_and_preserves_files(self):
        root = Path(self.manager.config['media'])
        self.assertEqual({p.name for p in root.iterdir()}, {'Movies','TV Shows','Posters','Thumbnails'})
        media = root / 'Movies/keep.mp4'
        media.write_bytes(b'original')
        self.manager.create_default_library()
        self.assertEqual(media.read_bytes(), b'original')
        custom = self.home / 'custom'
        custom.mkdir()
        self.manager.save({'media':str(custom)})
        self.assertEqual(Manager(self.manager.home).config['media'],str(custom))
        self.assertEqual(list(custom.iterdir()),[])

    def test_tmdb_validation_uses_private_saved_key(self):
        import io
        import urllib.error
        self.manager.metadata_key('private-test-key')
        with patch('core.urllib.request.urlopen',return_value=io.BytesIO(b'{"success":true}')) as opened:
            self.assertTrue(self.manager.validate_key(''))
            self.assertIn('api_key=private-test-key', opened.call_args.args[0].full_url)
        with patch('core.urllib.request.urlopen',side_effect=urllib.error.HTTPError('private',401,'invalid',{},None)):
            with self.assertRaisesRegex(ValueError,'rejected'):
                self.manager.validate_key('private-test-key')
        with patch('core.urllib.request.urlopen',return_value=io.BytesIO(b'not-json')):
            with self.assertRaisesRegex(ValueError,'unexpected'):
                self.manager.validate_key('private-test-key')

    def test_occupied_non_localcinema_port_has_actionable_error(self):
        with socket.socket() as occupied:
            occupied.bind(('0.0.0.0',0))
            occupied.listen()
            self.manager.save({'port':occupied.getsockname()[1]})
            with patch('core.verify_server',side_effect=OSError):
                with self.assertRaisesRegex(ValueError,'port is unavailable'):
                    self.manager.start()
        self.assertFalse(self.manager.running)

    def test_starting_has_a_deadline_even_when_backend_never_replies(self):
        process = Mock()
        process.poll.return_value = None
        self.manager.process = process
        self.manager.start_deadline = time.monotonic() - 1
        self.manager.stop_file = self.manager.home / 'test-stop'
        with patch('core.verify_server', side_effect=TimeoutError), patch('core.local_ips', return_value=[]):
            state = self.manager.state()
        self.assertFalse(state['owned'])
        self.assertFalse(state['online'])
        self.assertIn('did not become ready', state['error'])
        process.wait.assert_called_once()

    def test_clean_backend_exit_reports_diagnostics(self):
        self.manager.process = Mock()
        self.manager.process.poll.return_value = 0
        with patch('core.verify_server', side_effect=OSError), patch('core.local_ips', return_value=[]):
            state = self.manager.state()
        self.assertFalse(state['owned'])
        self.assertIn('Open diagnostics', state['error'])

    def test_owned_backend_reports_ready_without_the_gui_http_probe(self):
        self.manager.process = Mock()
        self.manager.process.poll.return_value = None
        self.manager.stop_file = self.manager.home / 'test-stop'
        self.manager.stop_file.with_suffix('.ready').touch()
        self.manager.start_deadline = time.monotonic() - 1
        with patch('core.verify_server', side_effect=TimeoutError) as probe, patch('core.local_ips', return_value=[]):
            state = self.manager.state()
        self.assertTrue(state['online'])
        self.assertTrue(state['owned'])
        self.assertIsNone(self.manager.start_deadline)
        probe.assert_not_called()

    def test_real_backend_lifecycle_and_range(self):
        media = self.home / 'media'
        media.mkdir()
        (media / 'sample.mp4').write_bytes(bytes(range(256)) * 32)
        data = self.home / 'data'
        data.mkdir()
        (data / '.env').write_text('TMDB_ENABLED=false\n')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.manager.save({'media': str(media), 'data': str(data), 'port': port})
        self.manager.start()
        url = 'http://127.0.0.1:' + str(port)
        for _ in range(80):
            try:
                verify_server(url)
                break
            except (ValueError, OSError):
                time.sleep(.1)
        else:
            self.fail('Backend failed: ' + (self.manager.home / 'server.log').read_text())
        import urllib.request
        with urllib.request.urlopen(url + '/') as response:
            self.assertIn(b'LocalCinema', response.read())
        identity = verify_server(url)['id']
        process = self.manager.process
        self.manager.metadata_key('test-live-replacement')
        flag = self.manager.stop_file.with_suffix('.reload')
        for _ in range(30):
            if not flag.exists(): break
            time.sleep(.1)
        self.assertFalse(flag.exists(), 'Backend did not consume the metadata reload signal')
        self.assertIs(self.manager.process, process)
        self.assertTrue(self.manager.running)
        self.assertNotIn('test-live-replacement', json.dumps(self.manager.state()))
        self.manager.stop()
        self.assertFalse(self.manager.running)
        self.assertIn('TMDB_ENABLED=false', (data / '.env').read_text())
        self.assertEqual((data / '.media_server_data/server-id').read_text().strip(), identity)
        with self.assertRaises(OSError):
            verify_server(url)


if __name__ == '__main__':
    unittest.main()
