import json
import socket
import unittest
from lan_discovery import DiscoveryResponder, reply_for


class DiscoveryTests(unittest.TestCase):
    def test_bounded_protocol(self):
        packet = b"LOCALCINEMA_DISCOVER_V1 " + b"a" * 32
        data = json.loads(reply_for(packet, "192.168.10.5", "b" * 32, 8000))
        self.assertEqual(data["nonce"], "a" * 32)
        self.assertEqual(data["serverId"], "b" * 32)
        self.assertIsNone(reply_for(packet, "8.8.8.8", "b" * 32, 8000))
        self.assertIsNone(reply_for(packet, "239.1.1.1", "b" * 32, 8000))
        self.assertIsNone(reply_for(b"not discovery", "127.0.0.1", "b" * 32, 8000))
        self.assertIsNone(reply_for(packet + b"\nextra", "127.0.0.1", "b" * 32, 8000))

    def test_udp_response_and_shutdown(self):
        responder = DiscoveryResponder("127.0.0.1", 8100, "c" * 32, udp_port=0)
        port = responder.socket.getsockname()[1]
        responder.start()
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(2)
                client.sendto(b"LOCALCINEMA_DISCOVER_V1 " + b"d" * 32, ("127.0.0.1", port))
                data = json.loads(client.recvfrom(1024)[0])
                self.assertEqual(data["port"], 8100)
                self.assertEqual(data["serverId"], "c" * 32)
        finally:
            responder.close()
        self.assertFalse(responder.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
