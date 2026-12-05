"""Small, bounded LAN discovery responder; never scans clients or changes networking."""
import ipaddress
import json
import re
import socket
import threading
import time

DISCOVERY_PORT = 8001
SERVICE = "localcinema"


def health(server_id, port, name="LocalCinema", device="server"):
    return {"service": SERVICE, "protocol": 1, "serverId": server_id,
            "name": name, "device": device, "port": port, "status": "ready"}


def reply_for(packet, source, server_id, port, name="LocalCinema", device="server"):
    try:
        address = ipaddress.ip_address(source)
        if not (address.is_private or address.is_loopback) or address.is_multicast or address.is_unspecified:
            return None
        match = re.fullmatch(rb"LOCALCINEMA_DISCOVER_V1 ([a-f0-9]{32})", packet)
        if not match:
            return None
        return json.dumps({**health(server_id, port, name, device), "nonce": match[1].decode("ascii")}).encode("utf-8")
    except ValueError:
        return None


class DiscoveryResponder:
    def __init__(self, host, http_port, server_id, udp_port=DISCOVERY_PORT, identity=None):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.bind((host, udp_port))
            self.socket.settimeout(1)
        except OSError:
            self.socket.close()
            raise
        self.port = http_port
        self.server_id = server_id
        self.identity = identity or (lambda: ("LocalCinema", "server"))
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.run, name="lan-discovery", daemon=True)

    def start(self):
        self.thread.start()

    def run(self):
        seen = {}
        while not self.stopped.is_set():
            try:
                packet, address = self.socket.recvfrom(256)
                response = reply_for(packet, address[0], self.server_id, self.port, *self.identity())
                now = time.monotonic()
                if response and now - seen.get(address[0], -10) >= 1:
                    if len(seen) >= 128:
                        seen = {key: value for key, value in seen.items() if now - value < 10}
                    if len(seen) < 128:
                        seen[address[0]] = now
                        self.socket.sendto(response, address)
            except socket.timeout:
                continue
            except OSError:
                break

    def close(self):
        self.stopped.set()
        self.socket.close()
        self.thread.join(timeout=2)
