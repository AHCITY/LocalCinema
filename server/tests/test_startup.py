import json
import subprocess
import unittest
from unittest.mock import patch
import server


class StartupTests(unittest.TestCase):
    def test_second_server_cannot_share_listening_port(self):
        first=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        try:
            with self.assertRaises(OSError):
                server.ThreadingHTTPServer(('127.0.0.1',first.server_port),server.Handler)
        finally:
            first.server_close()

    def test_active_adapter_order_and_filtering(self):
        rows = [
            {'address':'10.9.0.2','name':'VPN','physical':False,'metric':1},
            {'address':'192.168.10.5','name':'Wi-Fi','physical':True,'metric':30},
            {'address':'127.0.0.1','name':'Loopback','physical':True,'metric':1},
            {'address':'169.254.1.2','name':'Disconnected','physical':True,'metric':1},
            {'address':'192.168.10.5','name':'Duplicate','physical':True,'metric':40},
        ]
        with patch.object(server.os,'name','nt'), patch.object(server.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(rows))):
            self.assertEqual(server.lan_addresses(),[('192.168.10.5','Wi-Fi'),('10.9.0.2','VPN')])

    def test_adapter_discovery_failure_has_safe_fallback(self):
        with patch.object(server.os,'name','nt'), patch.object(server.subprocess,'run',side_effect=subprocess.TimeoutExpired([],8)), patch.object(server.socket,'getaddrinfo',return_value=[(2,1,6,'',('192.168.1.8',0))]):
            self.assertEqual(server.lan_addresses(),[('192.168.1.8','host adapter')])


if __name__ == '__main__':
    unittest.main()
