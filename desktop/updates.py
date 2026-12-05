"""Optional GitHub release checks and Windows publisher-verified downloads."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from connection import VERSION

PROJECT = 'AHCITY/LocalCinema'
RELEASES = 'https://github.com/' + PROJECT + '/releases'
API = 'https://api.github.com/repos/' + PROJECT + '/releases?per_page=20'
VERSION_PATTERN = re.compile(r'v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
MAX_INSTALLER = 256 * 1024 * 1024
CHECK_INTERVAL = 6 * 60 * 60


def version_tuple(value):
    match = VERSION_PATTERN.fullmatch(value) if isinstance(value, str) and len(value) <= 32 else None
    return tuple(map(int, match.groups())) if match else None


def choose_release(rows, system=None, machine=None):
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    candidates = []
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or row.get('draft') is not False or row.get('prerelease') is not False:
            continue
        version = version_tuple(row.get('tag_name'))
        if not version or version <= version_tuple(VERSION):
            continue
        label = '.'.join(map(str, version))
        name = (f'LocalCinema-Setup-v{label}-x64.exe' if system == 'Windows' and machine in ('amd64', 'x86_64')
                else f'LocalCinema-Ubuntu-v{label}.tar.gz' if system == 'Linux' else '')
        page = RELEASES + '/tag/v' + label
        assets = row.get('assets')
        for asset in assets if isinstance(assets, list) else ():
            if not isinstance(asset, dict) or asset.get('name') != name or asset.get('state') != 'uploaded':
                continue
            url = RELEASES + '/download/v' + label + '/' + name
            digest = asset.get('digest')
            size = asset.get('size')
            if (asset.get('browser_download_url') != url or not isinstance(digest, str)
                    or not digest.startswith('sha256:') or not SHA256.fullmatch(digest[7:])
                    or type(size) is not int or not 0 < size <= MAX_INSTALLER):
                continue
            notes = row.get('body')
            asset_id = asset.get('id')
            candidates.append((version, dict(version=label, asset=name, url=url, page=page,
                                             assetId=asset_id if type(asset_id) is int and asset_id > 0 else None,
                                             sha256=digest[7:], size=size, notes=notes[:12000] if isinstance(notes, str) else '')))
    return max(candidates, key=lambda pair: pair[0])[1] if candidates else None


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        allowed = ('github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com')
        if url.scheme != 'https' or url.hostname not in allowed or url.username or url.password or url.port:
            raise OSError('Unexpected release download address.')
        redirected = super().redirect_request(request, fp, code, msg, headers, newurl)
        if redirected:
            redirected.remove_header('Authorization')
        return redirected


def publisher_pin(root):
    try:
        pin = (Path(root) / 'update-publisher.sha256').read_text(encoding='ascii').strip().lower()
        return pin if SHA256.fullmatch(pin) else ''
    except (OSError, UnicodeError):
        return ''


def verify_installer(path, release, pin):
    if not pin or platform.system() != 'Windows':
        raise OSError('No trusted Windows publisher certificate is available.')
    with open(path, 'rb') as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(256 * 1024), b''):
            digest.update(chunk)
        if os.fstat(stream.fileno()).st_size != release['size'] or digest.hexdigest() != release['sha256']:
            raise OSError('The installer checksum does not match the release.')
    env = {**os.environ, 'LOCALCINEMA_UPDATE_PATH': str(path)}
    shell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    command = ("$s=Get-AuthenticodeSignature -LiteralPath $env:LOCALCINEMA_UPDATE_PATH;"
               "if($s.Status -ne 'Valid' -or !$s.SignerCertificate){exit 1};"
               "$h=[Security.Cryptography.SHA256]::Create();"
               "([BitConverter]::ToString($h.ComputeHash($s.SignerCertificate.RawData))).Replace('-','')")
    cert = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', command],
                          env=env, capture_output=True, text=True, timeout=30,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if cert.returncode or cert.stdout.strip().lower() != pin:
        raise OSError('The installer was not signed by this build’s trusted publisher.')


class Updates:
    def __init__(self, home, root):
        self.directory = Path(home) / 'Updates'
        self.pin = publisher_pin(root)
        self.token = os.environ.get('LOCALCINEMA_RELEASE_TOKEN', '').strip()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.etag = ''
        self.available = None
        self.verified = None
        self.status = 'idle'
        self.percent = 0
        self.message = ''
        self.next_check = 0
        self.last_attempt = 0
        self.retry_delay = 300
        self._clean_partials()

    def _clean_partials(self, keep=None):
        try:
            for path in self.directory.iterdir():
                old_partial = path.name.startswith('download-') and path.name.endswith('.exe') and time.time() - path.stat().st_mtime > 86400
                match = re.fullmatch(r'LocalCinema-Setup-v([0-9]+\.[0-9]+\.[0-9]+)-x64\.exe', path.name)
                obsolete = match and (version_tuple(match[1]) <= version_tuple(VERSION) or (keep and path.name != keep))
                if path.is_file() and not path.is_symlink() and (old_partial or obsolete):
                    path.unlink(missing_ok=True)
        except (OSError,TypeError):
            pass

    def start(self):
        def loop():
            if self.stop.wait(4):
                return
            while not self.stop.is_set():
                self.check()
                self.stop.wait(60)
        threading.Thread(target=loop, name='release-check', daemon=True).start()

    def state(self):
        with self.lock:
            return {'status': self.status, 'percent': self.percent, 'message': self.message,
                    'release': self.available, 'verified': bool(self.verified),
                    'canDownload': bool(self.pin and platform.system() == 'Windows'),
                    'releasesUrl': RELEASES}

    def check(self, manual=False):
        with self.lock:
            now = time.monotonic()
            if self.status in ('checking', 'downloading') or (now < self.next_check and not manual):
                return
            self.status = 'checking'
            self.message = ''
            self.last_attempt = now
            self.next_check = now + (60 if manual else CHECK_INTERVAL)
        threading.Thread(target=self._check, name='release-metadata', daemon=True).start()

    def _check(self):
        headers = {'User-Agent': 'LocalCinema/' + VERSION, 'Accept': 'application/vnd.github+json',
                   'X-GitHub-Api-Version': '2022-11-28'}
        if self.etag:
            headers['If-None-Match'] = self.etag
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        try:
            request = urllib.request.Request(API, headers=headers)
            with urllib.request.urlopen(request, timeout=10) as response:
                rows = json.loads(response.read(2 * 1024 * 1024))
                release = choose_release(rows)
                etag = response.headers.get('ETag', '')
        except urllib.error.HTTPError as error:
            with self.lock:
                if error.code == 304:
                    self.status = 'downloaded' if self.verified else 'available' if self.available else 'current'
                    return
                if error.code == 404:
                    self.status = 'private'
                    self.message = 'The release feed needs GitHub repository access. Open Releases to sign in and download the setup manually.'
                    self.next_check = time.monotonic() + CHECK_INTERVAL
                    return
                retry = self.retry_delay
                if error.code in (403, 429):
                    reset = error.headers.get('X-RateLimit-Reset', '')
                    after = error.headers.get('Retry-After', '')
                    retry = max(retry, min(CHECK_INTERVAL, int(after)) if after.isdigit() else 0,
                                min(CHECK_INTERVAL, int(reset) - time.time()) if reset.isdigit() else 0)
                self.failed_check(retry)
            return
        except (OSError, ValueError):
            with self.lock:
                self.failed_check(self.retry_delay)
            return
        cached = None
        if release and self.pin and platform.system() == 'Windows':
            path = self.directory / release['asset']
            if path.is_file():
                try:
                    verify_installer(path, release, self.pin)
                    cached = path
                except (OSError, subprocess.SubprocessError):
                    pass
            self._clean_partials(release['asset'])
        with self.lock:
            if self.available != release:
                self.verified = cached
            self.available = release
            self.etag = etag
            self.status = 'downloaded' if self.verified else 'available' if release else 'current'
            self.retry_delay = 300
            self.next_check = time.monotonic() + CHECK_INTERVAL

    def failed_check(self, delay):
        self.status = 'offline'
        self.message = 'GitHub is unavailable. Local playback can continue.'
        self.next_check = time.monotonic() + delay
        self.retry_delay = min(self.retry_delay * 2, CHECK_INTERVAL)

    def download(self):
        with self.lock:
            if not self.pin or platform.system() != 'Windows' or not self.available:
                raise ValueError('Open the official release to update this installation.')
            if self.status in ('checking', 'downloading'):
                return
            if self.verified:
                return
            release = self.available
            self.status = 'downloading'
            self.percent = 0
            self.message = ''
        threading.Thread(target=self._download, args=(release,), name='release-download', daemon=True).start()

    def _download(self, release):
        partial = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            opener = urllib.request.build_opener(ReleaseRedirect())
            request = urllib.request.Request(release['url'], headers={'User-Agent': 'LocalCinema/' + VERSION})
            if self.token and release['assetId']:
                url = 'https://api.github.com/repos/' + PROJECT + '/releases/assets/' + str(release['assetId'])
                request = urllib.request.Request(url, headers={'User-Agent': 'LocalCinema/' + VERSION,
                    'Accept': 'application/octet-stream'})
                request.add_unredirected_header('Authorization', 'Bearer ' + self.token)
            total = 0
            with opener.open(request, timeout=30) as response:
                with tempfile.NamedTemporaryFile(dir=self.directory, prefix='download-', suffix='.exe', delete=False) as target:
                    partial = Path(target.name)
                    while chunk := response.read(256 * 1024):
                        total += len(chunk)
                        if self.stop.is_set() or total > release['size']:
                            raise OSError('The installer download stopped.')
                        target.write(chunk)
                        with self.lock:
                            self.percent = min(99, int(100 * total / release['size']))
            verify_installer(partial, release, self.pin)
            destination = self.directory / release['asset']
            os.replace(partial, destination)
            with self.lock:
                self.verified = destination
                self.percent = 100
                self.status = 'downloaded'
        except (OSError, subprocess.SubprocessError) as error:
            with self.lock:
                self.status = 'available'
                self.message = str(error) if type(error) is OSError and error.errno is None else 'The update did not download or verify. Try again.'
        finally:
            if partial:
                try:
                    partial.unlink(missing_ok=True)
                except OSError:
                    pass

    def install(self):
        with self.lock:
            path, release = self.verified, self.available
        if not path or not release or version_tuple(release['version']) <= version_tuple(VERSION):
            raise ValueError('Download and verify a newer update first.')
        verify_installer(path, release, self.pin)
        subprocess.Popen([str(path), '/NOCLOSEAPPLICATIONS', '/NORESTART'])
