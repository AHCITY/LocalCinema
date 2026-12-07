"""Desktop connection and process management. No GUI or third-party imports."""
from __future__ import annotations
import http.client
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import tempfile
import time
import urllib.parse

VERSION = '1.5.5'


def http_origin(url):
    try:
        parsed = urllib.parse.urlsplit(url or '')
        if parsed.scheme in ('http', 'https') and parsed.hostname and not (parsed.username or parsed.password):
            host = f'[{parsed.hostname}]' if ':' in parsed.hostname else parsed.hostname
            return parsed.scheme, host, parsed.port if parsed.port is not None else (443 if parsed.scheme == 'https' else 80)
    except ValueError:
        pass
    return None


def server_name(value):
    if not isinstance(value, str):
        raise ValueError('Enter a server name.')
    value = ' '.join(part for part in value.split(' ') if part)
    if not 1 <= len(value) <= 32 or not all(c == ' ' or c.isalpha() or c.isdecimal() for c in value):
        raise ValueError('Use 1–32 letters, numbers or spaces for the server name.')
    return value


def user_home():
    override = os.environ.get('LOCALCINEMA_DESKTOP_HOME')
    if override:
        return Path(override).resolve()
    base = Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local/share'))
    return base / 'LocalCinema'


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, indent=2)
            stream.close()
            os.replace(temporary, path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def private_address(address):
    ip = ipaddress.ip_address(address.split('%')[0])
    return (ip.is_loopback or ip in ipaddress.ip_network('10.0.0.0/8')
            or ip in ipaddress.ip_network('172.16.0.0/12')
            or ip in ipaddress.ip_network('192.168.0.0/16')
            or ip in ipaddress.ip_network('fc00::/7') or ip.is_link_local)


def normalize_address(value):
    value = str(value).strip()
    if '://' not in value:
        value = 'http://' + value
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname
            or parsed.username or parsed.password or parsed.path not in ('', '/')
            or parsed.query or parsed.fragment):
        raise ValueError('Enter a local server address, for example 192.168.1.10:8000.')
    port = parsed.port
    if port is None:
        port = 8000 if parsed.scheme == 'http' else 443
    if not 1 <= port <= 65535:
        raise ValueError('Choose a port between 1 and 65535.')
    addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    if not addresses or not all(private_address(a[4][0]) for a in addresses):
        raise ValueError('Connect to a server on your local network.')
    host = '[' + parsed.hostname + ']' if ':' in parsed.hostname else parsed.hostname
    return f'{parsed.scheme}://{host}:{port}'


def verify_server(address, expected_id=None):
    url = normalize_address(address)
    parsed = urllib.parse.urlsplit(url)
    connection_type = http.client.HTTPSConnection if parsed.scheme == 'https' else http.client.HTTPConnection
    connection = connection_type(parsed.netloc, timeout=2.5)
    try:
        connection.request('GET', '/api/health', headers={'Accept': 'application/json', 'Connection': 'close'})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError('This address did not return a LocalCinema server.')
        payload = response.read(4097)
    except http.client.HTTPException as error:
        raise OSError('The server closed the connection or returned an invalid HTTP response.') from error
    finally:
        connection.close()
    if len(payload) > 4096:
        raise ValueError('This address did not return a LocalCinema server.')
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError('This address is not a LocalCinema server.')
    identity = data.get('serverId', '')
    if (data.get('service') != 'localcinema' or data.get('protocol') != 1
            or not isinstance(identity, str) or len(identity) != 32 or any(c not in '0123456789abcdef' for c in identity)
            or data.get('status') != 'ready'):
        raise ValueError('This address is not a ready LocalCinema server.')
    if expected_id and identity != expected_id:
        raise ValueError('A different server is using the remembered address. Choose it again to connect.')
    try:
        name = server_name(data.get('name'))
    except ValueError:
        name = 'LocalCinema'
    device = data.get('device')
    if device not in ('computer', 'laptop', 'phone', 'tv'):
        device = 'server'
    return {'url': url, 'id': identity, 'name': name, 'device': device}


def local_ips():
    found = []
    # UDP connect selects a route without sending a packet or changing settings.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 9))
            found.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return list(dict.fromkeys(x for x in found if private_address(x) and not x.startswith('127.')))


def discover(last=None):
    results = []
    if last:
        try:
            results.append(verify_server(last['url'], last.get('id')))
        except (OSError, ValueError, KeyError):
            pass
    nonce = secrets.token_hex(16)
    targets = [*local_ips(), '127.0.0.1', '255.255.255.255']
    # Limited broadcast plus interface-local probes; no IP/subnet scanning.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(.2)
        for target in targets:
            try:
                sock.sendto(('LOCALCINEMA_DISCOVER_V1 ' + nonce).encode(), (target, 8001))
            except OSError:
                pass
        end = time.monotonic() + 2.2
        replies = {}
        while time.monotonic() < end and len(replies) < 12:
            try:
                packet, peer = sock.recvfrom(1024)
                data = json.loads(packet)
                if not isinstance(data, dict) or data.get('nonce') != nonce or not private_address(peer[0]):
                    continue
                identity, port = data.get('serverId'), data.get('port')
                if (data.get('service') == 'localcinema' and data.get('protocol') == 1
                        and isinstance(identity, str) and len(identity) == 32
                        and all(c in '0123456789abcdef' for c in identity)
                        and type(port) is int and 1 <= port <= 65535):
                    replies[(peer[0], port)] = identity
            except (OSError, ValueError, TypeError):
                continue
    pending = {address: identity for address, identity in replies.items()
               if not any(x['id'] == identity for x in results)}
    from concurrent.futures import ThreadPoolExecutor

    def confirm(reply):
        (host, port), identity = reply
        try:
            return verify_server(f'http://{host}:{port}', identity)
        except (OSError, ValueError):
            return None

    if pending:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for candidate in pool.map(confirm, pending.items()):
                if candidate and not any(x['id'] == candidate['id'] for x in results):
                    results.append(candidate)
    if not results:
        # Same-computer discovery still works if the OS blocks UDP broadcast.
        try:
            results.append(verify_server('http://127.0.0.1:8000'))
        except (OSError, ValueError):
            pass
    return results
