"""Profile-private originals, linked folders and bounded artwork processing."""

from dataclasses import dataclass, field
import errno
import hashlib
import json
import logging
import math
import mimetypes
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from system_thumbnails import existing_thumbnail, windows_thumbnail


MAX_BYTES = 20 * 1024 ** 3
BUFFER = 128 * 1024
IDENTIFIER = re.compile(r'[a-f0-9]{32}')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
RESCAN_SECONDS = 20
MAX_ARTWORK_BYTES = 384 * 1024
MAX_ARTWORK_CACHE = 256 * 1024 ** 2
MAX_CONCURRENT_IMPORTS = 3
TOOLS = {
    '.mp4': ('video/mp4', 'mov'), '.m4v': ('video/mp4', 'mov'),
    '.mov': ('video/quicktime', 'mov'), '.3gp': ('video/3gpp', 'mov'),
    '.mkv': ('video/x-matroska', 'matroska'), '.webm': ('video/webm', 'matroska'),
    '.avi': ('video/x-msvideo', 'avi'), '.wmv': ('video/x-ms-wmv', 'asf'),
    '.mpeg': ('video/mpeg', 'mpeg'), '.mpg': ('video/mpeg', 'mpeg'),
    '.ogv': ('video/ogg', 'ogg'), '.ts': ('video/mp2t', 'mpegts'),
    '.jpg': ('image/jpeg', 'jpeg_pipe'), '.jpeg': ('image/jpeg', 'jpeg_pipe'),
    '.png': ('image/png', 'png_pipe'), '.webp': ('image/webp', 'webp_pipe'),
    '.gif': ('image/gif', 'gif'), '.bmp': ('image/bmp', 'bmp_pipe'),
    '.tif': ('image/tiff', 'tiff_pipe'), '.tiff': ('image/tiff', 'tiff_pipe'),
    '.avif': ('image/avif', 'mov'), '.heic': ('image/heic', 'mov'), '.heif': ('image/heif', 'mov'),
}
INLINE = {mime for mime, _ in TOOLS.values()}
IMPORT_LOCKS = [threading.Lock() for _ in range(16)]
LOGGER = logging.getLogger('localcinema.personal')
SAFE_IMAGES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}


def media_tool(name, path=None):
    found = shutil.which(name, path=path)
    if found or os.name != 'nt':
        return found
    locations = []
    if local := os.environ.get('LOCALAPPDATA'):
        locations.append(Path(local) / 'Microsoft' / 'WinGet' / 'Links')
    if profile := os.environ.get('USERPROFILE'):
        locations.extend((Path(profile) / 'scoop' / 'apps' / 'ffmpeg' / 'current' / 'bin',
                          Path(profile) / 'scoop' / 'shims'))
    if program := os.environ.get('ProgramFiles'):
        locations.extend((Path(program) / 'ffmpeg' / 'bin', Path(program) / 'WinGet' / 'Links'))
    if common := os.environ.get('ProgramData'):
        locations.append(Path(common) / 'chocolatey' / 'bin')
    return next((str(candidate) for base in locations if (candidate := base / (name + '.exe')).is_file()), None)


class UploadError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def owner_directory(data, owner):
    if not isinstance(owner, str) or not IDENTIFIER.fullmatch(owner):
        raise ValueError('Invalid profile')
    return Path(data) / 'personal-media' / owner


def create_private_directory(path):
    if path.resolve() != path.absolute():
        raise OSError('Personal Media folders must not be links')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != 'nt':
        path.chmod(0o700)


def read_object(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_object(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='.personal-', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False)
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def folder_name(value):
    if not isinstance(value, str) or len(value) > 1024 or '\\' in value or CONTROL.search(value):
        raise UploadError(400, 'That folder name is invalid.')
    if value and any(part in ('', '.', '..') or len(part) > 255 for part in value.split('/')):
        raise UploadError(400, 'That folder name is invalid.')
    return value


def media_info(name, declared_type=''):
    mime = TOOLS.get(Path(name).suffix.lower(), (None,))[0] or mimetypes.guess_type(name)[0]
    mime = mime or declared_type.partition(';')[0].strip().lower()
    kind = 'photo' if mime.startswith('image/') else 'video' if mime.startswith('video/') else 'file'
    return {'kind': kind, 'mime': mime if mime in INLINE else 'application/octet-stream', 'preview': mime in INLINE}


def ordinary_file(path):
    try:
        info = path.lstat()
        reparse = stat.FILE_ATTRIBUTE_REPARSE_POINT if os.name == 'nt' else 0
        if stat.S_ISREG(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & reparse:
            return info
    except OSError:
        pass
    return None


def opaque_static_png(path):
    with path.open('rb') as image:
        prefix = image.read(33)
        if len(prefix) != 33 or prefix[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' or prefix[25] not in (0, 2, 3):
            return False
        # The animation and transparency chunks must appear before image data.
        for _ in range(128):
            chunk = image.read(8)
            if len(chunk) != 8 or chunk[4:] in (b'acTL', b'tRNS', b'IEND'):
                return False
            if chunk[4:] == b'IDAT':
                return True
            image.seek(int.from_bytes(chunk[:4], 'big') + 4, os.SEEK_CUR)
    return False


def original(data, owner, key):
    """Resolve an original written by either the legacy or current uploader."""
    if not isinstance(key, str) or not IDENTIFIER.fullmatch(key):
        return None
    entry = owner_directory(data, owner) / key
    try:
        if entry.resolve() != entry:
            return None
        row = read_object(entry / 'info.json')
        payload = entry / 'original'
        info = ordinary_file(payload)
        if row.get('id') != key or not isinstance(row.get('name'), str) or not info:
            return None
        added = row.get('added')
        clean = {'id': key, 'name': row['name'], 'size': info.st_size, 'source': 'upload',
                 'added': added if type(added) in (int, float) and math.isfinite(added) else info.st_mtime,
                 **media_info(row['name'], str(row.get('mime', '')))}
        try:
            clean['folder'] = folder_name(row.get('folder', ''))
        except UploadError:
            clean['folder'] = ''
        return clean, payload
    except (OSError, ValueError):
        return None


def catalog(data, owner):
    directory = owner_directory(data, owner)
    entries = (original(data, owner, child.name) for child in directory.glob('*'))
    return sorted((entry[0] for entry in entries if entry), key=lambda row: (row['added'], row['id']))


class UploadIndex:
    """A lazily loaded digest index protected by the uploader's owner lock."""

    def __init__(self):
        self.checksums = None
        self.legacy = {}

    def find(self, directory, folder, size, digest):
        if self.checksums is None:
            self.checksums = {}
            for entry in directory.iterdir():
                if not IDENTIFIER.fullmatch(entry.name):
                    continue
                info = read_object(entry / 'info.json')
                prefix, length = info.get('folder', ''), info.get('size')
                if not isinstance(prefix, str) or type(length) is not int:
                    continue
                stored = info.get('sha256')
                if isinstance(stored, str):
                    self.checksums.setdefault((prefix, length, stored), entry.name)
                else:
                    self.legacy.setdefault((prefix, length), []).append(entry)
        for entry in self.legacy.pop((folder, size), ()):
            # Migration of older originals is limited to candidates of equal size.
            try:
                if entry.resolve() != entry or not ordinary_file(entry / 'original'):
                    continue
                with (entry / 'original').open('rb') as stream:
                    checksum = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(BUFFER), b''):
                        checksum.update(chunk)
                stored = checksum.hexdigest()
                self.checksums.setdefault((folder, size, stored), entry.name)
                info = read_object(entry / 'info.json')
                if info.get('id') == entry.name:
                    write_object(entry / 'info.json', {**info, 'sha256': stored})
            except OSError:
                continue
        return self.checksums.get((folder, size, digest))


def receive(data, owner, stream, length, filename, declared_type, folder='', index=None):
    folder = folder_name(folder)
    name = CONTROL.sub('', Path(filename.replace('\\', '/')).name).strip()
    if not name or name in ('.', '..') or len(name) > 255:
        raise UploadError(400, 'Choose a file with a valid name of up to 255 characters.')
    if length is None:
        raise UploadError(411, 'The client must provide the file size.')
    if length <= 0:
        raise UploadError(400, 'Empty files cannot be uploaded.')
    if length > MAX_BYTES:
        raise UploadError(413, 'The maximum upload size is 20 GB per file.')
    key = uuid.uuid4().hex
    directory = owner_directory(data, owner)
    row = {'id': key, 'name': name, 'size': length, 'source': 'upload', 'folder': folder,
           **media_info(name, declared_type)}
    digest = hashlib.sha256()
    try:
        create_private_directory(directory)
        if shutil.disk_usage(directory).free < length:
            raise UploadError(507, 'There is not enough free space on the server.')
        with tempfile.TemporaryDirectory(prefix='.upload-', dir=directory) as temporary:
            entry = Path(temporary) / 'entry'
            entry.mkdir()
            with (entry / 'original').open('wb') as out:
                remaining = length
                while remaining:
                    chunk = stream.read(min(BUFFER, remaining))
                    if not chunk:
                        raise UploadError(400, 'The upload ended early. Please retry.')
                    out.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            checksum = digest.hexdigest()
            with IMPORT_LOCKS[int(owner[-1], 16)]:
                if index is None:
                    index = UploadIndex()
                duplicate = index.find(directory, folder, length, checksum)
                if duplicate and (previous := original(data, owner, duplicate)):
                    return {**previous[0], 'duplicate': True}
                row['added'] = time.time()
                write_object(entry / 'info.json', {**row, 'sha256': checksum})
                entry.rename(directory / key)
                index.checksums[folder, length, checksum] = key
    except TimeoutError as exc:
        raise UploadError(408, 'The upload stalled. Please retry.') from exc
    except OSError as exc:
        no_space = exc.errno == errno.ENOSPC
        message = 'There is not enough free space on the server.' if no_space else 'The server could not save the upload. Check its storage and retry.'
        raise UploadError(507 if no_space else 500, message) from exc
    return row


def master_settings(data, owner):
    """Read server-only folder config. Never send its path to a remote client."""
    folders = master_folders(data, owner)
    return folders[0] if folders else None


def master_file(data, owner):
    return Path(data) / 'personal-media' / 'shared-folders.json' if owner == 'all' else owner_directory(data, owner) / 'master.json'


def master_folders(data, owner):
    value = read_object(master_file(data, owner))
    if isinstance(value.get('folders'), list):
        return [row for row in value['folders'] if isinstance(row, dict) and
                all(isinstance(row.get(field), str) for field in ('path', 'name', 'alias')) and row['path']]
    if isinstance(value.get('path'), str) and value['path']:
        return [{'path': value['path'], 'name': Path(value['path']).name, 'alias': ''}]
    return []


def personal_roots(data, owner):
    rows = master_folders(data, owner) + master_folders(data, 'all')
    return list({os.path.normcase(row['path']): row for row in reversed(rows)}.values())[::-1]


def configure_master(data, owner, value, operation='replace'):
    target = master_file(data, owner)
    if operation == 'remove':
        folders = [row for row in master_folders(data, owner) if row['path'] != value]
        create_private_directory(target.parent)
        write_object(target, {'folders': folders})
        return folders
    if value is None and operation == 'replace':
        target.unlink(missing_ok=True)
        return None
    if operation == 'add':
        paths = value if isinstance(value, list) else [value]
        folders = master_folders(data, owner)
        shared = master_folders(data, 'all') if owner != 'all' else []
        used = {row['alias'].casefold() for row in folders + shared}
        known = {os.path.normcase(row['path']) for row in folders}
        for entry in paths:
            path = validate_master_folder(data, entry)
            normalized = os.path.normcase(str(path))
            if normalized in known:
                continue
            alias = path.name
            if alias.casefold() in used or owner == 'all':
                alias = f'{alias} ({hashlib.sha256(normalized.encode()).hexdigest()[:7]})'
            used.add(alias.casefold())
            known.add(normalized)
            folders.append({'path': str(path), 'name': path.name, 'alias': alias})
        if len(folders) > 64:
            raise ValueError('Choose up to 64 folders for this profile selection.')
        create_private_directory(target.parent)
        write_object(target, {'folders': folders})
        return folders
    if operation != 'replace':
        raise ValueError('Choose a valid folder action.')
    path = validate_master_folder(data, value)
    create_private_directory(target.parent)
    write_object(target, {'path': str(path)})
    return master_settings(data, owner)


def validate_master_folder(data, value):
    try:
        path = Path(value).expanduser().resolve(strict=True)
        storage = Path(data).resolve()
        if not path.is_dir() or path == path.parent or path.is_relative_to(storage) or storage.is_relative_to(path):
            raise ValueError
        # Check actual access without opening or copying any media.
        with os.scandir(path):
            pass
    except (OSError, TypeError, ValueError):
        raise ValueError('Choose an accessible media folder on this server.') from None
    return path


def signature(info):
    return f'{info.st_mtime_ns:x}-{info.st_size:x}'


def natural(value):
    return tuple((1, int(part)) if part.isdecimal() else (0, part)
                 for part in re.split(r'([0-9]+)', value.casefold()))


@dataclass
class Owner:
    uploads: dict = field(default_factory=dict)
    linked: dict = field(default_factory=dict)
    directories: dict = field(default_factory=dict)
    artwork: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    master: dict | None = None
    indexed: bool = False
    due: float = 0
    generation: int = 0
    candidates: object = field(default_factory=lambda: iter(()))
    priority: OrderedDict = field(default_factory=OrderedDict)
    import_index: UploadIndex = field(default_factory=UploadIndex)

    @property
    def rows(self):
        return {**self.uploads, **self.linked}


class Store:
    """One lazy worker scans selected folders and prepares each preview once."""

    def __init__(self, data, ffmpeg=None, ffprobe=None, *, interval=RESCAN_SECONDS, library_artwork=None):
        self.data = Path(data).resolve()
        self.ffmpeg = ffmpeg if ffmpeg is not None else media_tool('ffmpeg')
        self.ffprobe = ffprobe if ffprobe is not None else media_tool('ffprobe')
        self.library_artwork = library_artwork
        self.photo_tool = shutil.which('gdk-pixbuf-thumbnailer') if os.name != 'nt' else None
        self.video_tool = shutil.which('totem-video-thumbnailer') if os.name != 'nt' else None
        self.interval = interval
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.owners = {}
        self.import_slots = threading.BoundedSemaphore(MAX_CONCURRENT_IMPORTS)
        self.display_slot = threading.Lock()
        self.active_imports = 0
        self.worker = None
        self.tool = None
        self.stopping = False

    def _owner(self, owner):
        directory = owner_directory(self.data, owner)
        if owner not in self.owners:
            self.owners[owner] = Owner(settings=read_object(directory / 'settings.json'),
                                       uploads=self._uploads(owner))
        if self.worker is None and not self.stopping:
            self.worker = threading.Thread(target=self._work, name='personal-index', daemon=True)
            self.worker.start()
        return self.owners[owner]

    def close(self):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
            if self.tool:
                try:
                    self.tool.kill()
                except OSError:
                    pass
        if self.worker is not None and self.worker is not threading.current_thread():
            self.worker.join(timeout=1)

    def invalidate(self, owner):
        with self.condition:
            state = self._owner(owner)
            state.generation += 1
            state.due = 0
            self.condition.notify()

    def import_file(self, owner, stream, length, filename, mime, folder):
        if not self.import_slots.acquire(blocking=False):
            raise UploadError(429, 'The server is already receiving several files. Retry this import shortly.')
        with self.condition:
            self.active_imports += 1
        try:
            return self._receive(owner, stream, length, filename, mime, folder)
        finally:
            with self.condition:
                self.active_imports -= 1
            self.import_slots.release()

    def _receive(self, owner, stream, length, filename, mime, folder):
        with self.condition:
            state = self._owner(owner)
        row = receive(self.data, owner, stream, length, filename, mime, folder, state.import_index)
        duplicate = row.pop('duplicate', False)
        source = owner_directory(self.data, owner) / row['id'] / 'original'
        with self.condition:
            info = ordinary_file(source)
            if not info:
                raise UploadError(409, 'This media changed while it was being imported. Try again.')
            state.uploads[row['id']] = (row, source, signature(info))
            self.invalidate(owner)
            result = self._present(owner, state, row['id'], state.uploads[row['id']])
            return {**result, 'duplicate': True} if duplicate else result

    @staticmethod
    def _setting(state, key, kind, default):
        value = state.settings.get(key)
        return value if isinstance(value, kind) else default

    def _present(self, owner, state, key, entry):
        row, _, stamp = entry
        artwork = state.artwork.get(key, {})
        if artwork.get('stamp') != stamp:
            artwork = {}
        result = {**row, 'title': self._setting(state, 'titles', dict, {}).get(key) or Path(row['name']).stem,
                  'position': self._setting(state, 'positions', dict, {}).get(key, 0),
                  'duration': artwork.get('duration'), 'thumbnail': None}
        if artwork.get('thumbnail'):
            result['thumbnail'] = f'/personal-thumb/{key}?v={stamp}'
        return result

    def _visible(self, state):
        hidden = {key for key in self._setting(state, 'hidden', list, []) if isinstance(key, str)}
        return {key: entry for key, entry in state.rows.items() if key not in hidden}

    def view(self, owner, priority=()):
        with self.condition:
            state = self._owner(owner)
            entries = self._visible(state)
            for key in priority:
                if key in entries and state.artwork.get(key, {}).get('stamp') != entries[key][2]:
                    state.priority[key] = None
                    state.priority.move_to_end(key)
            while len(state.priority) > 64:
                state.priority.popitem(last=False)
            orders = self._setting(state, 'orders', dict, {})
            ranks = {folder: {key: index for index, key in enumerate(keys) if isinstance(key, str)}
                     for folder, keys in orders.items() if isinstance(keys, list)}
            def rank(pair):
                key, (row, _, _) = pair
                folder = row['folder']
                order = ranks.get(folder, {})
                default = (0, row['added']) if row['source'] == 'upload' else (1, natural(row['name']))
                return natural(folder), order.get(key, len(order)), default, key
            folders = set(state.directories) if state.master and state.master['state'] != 'offline' else set()
            for entry in entries.values():
                folder = entry[0]['folder']
                while folder:
                    folders.add(folder)
                    folder = folder.rpartition('/')[0]
            folders.discard('')
            self.condition.notify()
            processing = any(
                Path(entry[0]['name']).suffix.lower() in TOOLS and state.artwork.get(key, {}).get('stamp') != entry[2]
                for key, entry in entries.items())
            return {'items': [self._present(owner, state, key, entry) for key, entry in sorted(entries.items(), key=rank)],
                    'folders': sorted(folders, key=natural), 'master': state.master, 'indexing': not state.indexed,
                    'processing': processing,
                    'autoplay': self._setting(state, 'autoplay', bool, False)}

    def _current(self, owner, key):
        if not isinstance(key, str) or not IDENTIFIER.fullmatch(key):
            return None
        state = self._owner(owner)
        entry = state.linked.get(key) or state.uploads.get(key)
        if not entry:
            legacy = original(self.data, owner, key)
            if legacy:
                row, path = legacy
                info = ordinary_file(path)
                if info:
                    entry = (row, path, signature(info))
        if not entry or key in self._setting(state, 'hidden', list, []):
            return None
        row, path, stamp = entry
        try:
            if row['source'] == 'master':
                if path.resolve(strict=True) != path or not any(path.is_relative_to(root['path']) for root in personal_roots(self.data, owner)):
                    return None
            info = ordinary_file(path)
            if info and info.st_size:
                return row, path, signature(info)
        except (OSError, ValueError):
            pass
        return None

    def original(self, owner, key):
        with self.condition:
            entry = self._current(owner, key)
            return entry[:2] if entry else None

    def display_photo(self, owner, key):
        """Keep one screen-sized JPEG per current source, beside the small previews."""
        with self.condition:
            entry = self._current(owner, key)
        if not entry:
            return None
        row, source, stamp = entry
        if row['kind'] != 'photo' or not self.ffmpeg or row['size'] <= 512 * 1024:
            return None
        suffix = Path(row['name']).suffix.lower()
        if suffix not in {'.jpg', '.jpeg', '.png'}:
            return None
        format_info = TOOLS[suffix]
        cache = self._cache(owner) / 'display'
        target = cache / f'{key}-{stamp}.jpg'
        if ordinary_file(target):
            return target
        if not self.display_slot.acquire(timeout=0.2):
            return None
        try:
            if ordinary_file(target):
                return target
            if suffix == '.png' and not opaque_static_png(source):
                return None
            cache.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.render-', dir=cache) as work:
                image = Path(work) / 'photo.jpg'
                result = subprocess.run([self.ffmpeg, '-v', 'error', '-nostdin', '-threads', '1',
                    '-max_pixels', '120000000', '-protocol_whitelist', 'file,pipe', '-f', format_info[1],
                    '-i', str(source), '-map', '0:v:0', '-frames:v', '1', '-map_metadata', '-1',
                    '-vf', "scale='min(iw,2048)':'min(ih,2048)':force_original_aspect_ratio=decrease",
                    '-filter_threads', '1', '-threads', '1', '-q:v', '3', str(image)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                output = ordinary_file(image)
                if result.returncode or not output or not 0 < output.st_size < min(row['size'], 2 * 1024 * 1024):
                    return None
                with self.condition:
                    current = self._current(owner, key)
                    if not current or current[1:] != (source, stamp):
                        return None
                    image.replace(target)
            return target
        except (OSError, subprocess.TimeoutExpired):
            return None
        finally:
            self.display_slot.release()

    def _cache(self, owner):
        return owner_directory(self.data, owner) / 'previews'

    def thumbnail(self, owner, key, version=None):
        with self.condition:
            entry = self._current(owner, key)
            if not entry or version is not None and version != entry[2]:
                return None
            meta = self._read_preview(owner, key, entry[2])
            if meta.get('thumbnail'):
                return self._cache(owner) / f'{key}-{entry[2]}{meta.get("extension", ".jpg")}'
            return None

    def manage(self, owner, payload):
        if not isinstance(payload, dict):
            raise UploadError(400, 'Invalid media action.')
        with self.condition:
            state = self._owner(owner)
            settings = dict(state.settings)
            action = payload.get('action')
            if action == 'autoplay':
                if type(payload.get('enabled')) is not bool:
                    raise UploadError(400, 'Choose whether to enable autoplay.')
                settings['autoplay'] = payload['enabled']
            elif action == 'order':
                folder = folder_name(payload.get('folder', ''))
                ids = payload.get('ids')
                if not isinstance(ids, list) or any(not isinstance(key, str) or not IDENTIFIER.fullmatch(key) for key in ids):
                    raise UploadError(400, 'Choose a valid media sequence.')
                present = self._visible(state)
                if len(set(ids)) != len(ids) or any(key not in present or present[key][0]['folder'] != folder for key in ids):
                    raise UploadError(409, 'The folder changed. Refresh before saving this sequence.')
                orders = dict(self._setting(state, 'orders', dict, {}))
                if ids:
                    orders[folder] = ids
                else:
                    orders.pop(folder, None)
                settings['orders'] = orders
            elif action in ('rename', 'remove', 'progress'):
                key = payload.get('id')
                entry = self._current(owner, key)
                if not entry:
                    raise UploadError(404, 'This media is unavailable.')
                row, _, _ = entry
                if action == 'rename':
                    title = payload.get('title')
                    if not isinstance(title, str) or len(title.strip()) > 160 or CONTROL.search(title):
                        raise UploadError(400, 'Enter a title of up to 160 characters.')
                    titles = dict(self._setting(state, 'titles', dict, {}))
                    if title.strip():
                        titles[key] = title.strip()
                    else:
                        titles.pop(key, None)
                    settings['titles'] = titles
                elif action == 'progress':
                    seconds = payload.get('seconds')
                    if row['kind'] != 'video' or type(seconds) not in (float, int) or not 0 <= seconds <= 1e9:
                        raise UploadError(400, 'Invalid playback position.')
                    positions = dict(self._setting(state, 'positions', dict, {}))
                    if seconds:
                        positions[key] = seconds
                    else:
                        positions.pop(key, None)
                    settings['positions'] = positions
                else:
                    # Linked originals stay put. Uploaded originals move to a local
                    # recoverable folder under the profile, outside the live catalog.
                    if row['source'] == 'upload':
                        directory = owner_directory(self.data, owner)
                        trash = directory / '.removed'
                        trash.mkdir(exist_ok=True)
                        with IMPORT_LOCKS[int(owner[-1], 16)]:
                            (directory / key).replace(trash / key)
                        state.uploads.pop(key, None)
                        self.invalidate(owner)
                        return {'ok': True}
                    settings['hidden'] = list(dict.fromkeys([*self._setting(state, 'hidden', list, []), key]))
            else:
                raise UploadError(400, 'Unknown media action.')
            directory = owner_directory(self.data, owner)
            create_private_directory(directory)
            write_object(directory / 'settings.json', settings)
            state.settings = settings
            return {'ok': True}

    def usage(self, owner):
        cache = self._cache(owner)
        with self.lock:
            state = self._owner(owner)
            stored = sum(row['size'] for row, _, _ in state.uploads.values())
        thumbnails = sum(info.st_size for path in cache.glob('*')
                         if path.suffix in SAFE_IMAGES and (info := ordinary_file(path)))
        display = sum(info.st_size for path in (cache / 'display').glob('*.jpg')
                      if (info := ordinary_file(path)))
        return {'uploads': stored, 'thumbnails': thumbnails, 'displayCache': display}

    def clear_cache(self, owner):
        cache = self._cache(owner)
        with self.display_slot, self.condition:
            state = self._owner(owner)
            for asset in cache.iterdir() if cache.is_dir() else ():
                if asset.suffix in {*SAFE_IMAGES, '.json'}:
                    asset.unlink(missing_ok=True)
            for asset in (cache / 'display').glob('*.jpg'):
                asset.unlink(missing_ok=True)
            state.artwork = {}
            self.invalidate(owner)

    def _uploads(self, owner):
        directory = owner_directory(self.data, owner)
        uploads = {}
        for row in catalog(self.data, owner):
            path = directory / row['id'] / 'original'
            info = ordinary_file(path)
            if info:
                uploads[row['id']] = (row, path, signature(info))
        return uploads

    def _scan(self, owner, previous, publish=None):
        uploads = self._uploads(owner)
        roots = personal_roots(self.data, owner)
        if not roots:
            return uploads, {}, {}, None
        linked, directories, labels = {}, {}, []
        for selected in roots:
            def publish_root(entries, scanned, current):
                publish({**linked, **entries}, {**directories, **scanned}, self._master_summary(labels + [current]))
            items, folders, label = self._scan_root(owner, previous, selected, publish_root if publish else None)
            linked.update(items)
            directories.update(folders)
            labels.append(label)
        return uploads, linked, directories, self._master_summary(labels)

    @staticmethod
    def _master_summary(labels):
        states = {label['state'] for label in labels}
        return {'name': labels[0]['name'] if len(labels) == 1 else 'Server folders',
                'state': next(iter(states)) if len(states) == 1 else 'partial'}

    def _scan_root(self, owner, previous, selected, publish):
        root = Path(selected['path'])
        alias = selected['alias']
        label = {'name': selected['name'], 'state': 'ready'}
        if not root.is_dir() or root.resolve() != root:
            return {}, {}, {**label, 'state': 'offline'}
        linked, directories = {}, {}
        pending = [root]
        published = 0
        # Publish batches on first scan only. Existing catalogs remain intact during rescans.
        while pending and not self.stopping:
            path = pending.pop()
            folder = path.relative_to(root).as_posix() if path != root else ''
            folder = '/'.join(part for part in (alias, folder) if part)
            try:
                info = path.lstat()
                if getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0):
                    continue
                if not stat.S_ISDIR(info.st_mode):
                    continue
                stamp = (str(root), info.st_ino, info.st_dev, info.st_mtime_ns)
                if folder in previous and previous[folder][0] == stamp:
                    names = previous[folder][1]
                else:
                    with os.scandir(path) as children:
                        names = tuple((child.name, child.is_dir(follow_symlinks=False)) for child in children
                                      if not child.name.startswith('.'))
            except OSError:
                label['state'] = 'partial' if path != root else 'offline'
                continue
            directories[folder] = (stamp, names)
            for name, is_dir in names:
                try:
                    name.encode('utf-8')
                    folder_name(f'{folder}/{name}' if folder else name)
                except (UnicodeError, UploadError):
                    continue
                source = path / name
                if is_dir:
                    pending.append(source)
                elif source.suffix.lower() in TOOLS and (info := ordinary_file(source)) and info.st_size:
                    relative = source.relative_to(root).as_posix()
                    identity = f'{info.st_dev}:{info.st_ino}' if info.st_ino else os.path.normcase(relative)
                    key = hashlib.sha256(f'{owner}/{os.path.normcase(str(root))}/{identity}'.encode()).hexdigest()[:32]
                    row = {'id': key, 'name': name, 'size': info.st_size, 'source': 'master', 'folder': folder,
                           'added': info.st_mtime, **media_info(name)}
                    previous_path = linked[key][1] if key in linked else None
                    if previous_path is None or natural(relative) < natural(previous_path.relative_to(root).as_posix()):
                        linked[key] = (row, source, signature(info))
                    if publish and len(linked)-published>=128:
                        publish(linked, directories, label)
                        published=len(linked)
        return linked, directories, label

    def _read_preview(self, owner, key, stamp):
        base = self._cache(owner) / f'{key}-{stamp}'
        meta = read_object(base.with_suffix('.json'))
        if meta:
            extension = meta.get('extension', '.jpg')
            if meta.get('thumbnail') and (extension not in SAFE_IMAGES or not ordinary_file(base.with_suffix(extension))):
                return {}
            if not meta['thumbnail'] and meta.get('revision') != 3:
                return {}
        return meta

    def _run_media_tool(self, program, args, timeout, capture=False):
        with self.condition:
            if self.stopping:
                raise OSError('Preview worker is stopping')
            process = self.tool = subprocess.Popen([program, *args], stdin=subprocess.DEVNULL,
                                                   stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                                   stderr=subprocess.DEVNULL,
                                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        with process:
            try:
                stdout, _ = process.communicate(timeout=timeout)
                return subprocess.CompletedProcess(process.args, process.returncode, stdout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            finally:
                with self.condition:
                    self.tool = None

    def _preview(self, row, path, scratch):
        suffix = Path(row['name']).suffix.lower()
        _, demuxer = TOOLS[suffix]
        # An explicit demuxer and local-only protocol list reject playlist
        # content disguised with a media file extension.
        options = ['-f', demuxer, '-protocol_whitelist', 'file,pipe']
        if demuxer == 'mov':
            options += ['-enable_drefs', '0']
        duration = None
        has_cover = not self.ffprobe
        if self.ffprobe and row['kind'] == 'video':
            try:
                probe = self._run_media_tool(self.ffprobe, ['-v', 'error', '-select_streams', 'v',
                                             '-show_entries', 'format=duration:stream=duration:stream_disposition=attached_pic',
                                             '-of', 'json', *options, str(path)], 8, capture=True)
                if probe.returncode == 0:
                    result = json.loads(probe.stdout)
                    has_cover = any(stream.get('disposition', {}).get('attached_pic')
                                    for stream in result.get('streams', []))
                    value = result.get('format', {}).get('duration')
                    if value in (None, 'N/A') and result.get('streams'):
                        value = result['streams'][0].get('duration')
                    duration = float(value)
                    if not 0 < duration <= 1e9:
                        duration = None
            except (OSError, subprocess.TimeoutExpired, TypeError, ValueError):
                pass
        thumbnail = False
        if self.ffmpeg:
            seek = min(12, duration * .25) if duration else 2
            attempts = [(0, '0:v:0')]
            if row['kind'] == 'video':
                attempts = ([(0, '0:v:disp:attached_pic')] if has_cover else [])
                attempts.extend([(seek, '0:V:0'), (0, '0:V:0')])
            for position, stream in attempts:
                try:
                    inputs = [*options, '-i', str(path)]
                    filters = 'scale=480:270:force_original_aspect_ratio=decrease'
                    result = self._run_media_tool(
                        self.ffmpeg, ['-v', 'error', '-nostdin', '-y', '-threads', '1', '-max_pixels', '67108864',
                                      *(['-ss', str(position)] if position else []), *inputs, '-map', stream,
                                      '-an', '-sn', '-dn', '-map_metadata', '-1', '-frames:v', '1',
                                      '-vf', filters, '-threads', '1', '-q:v', '5', '-f', 'image2', str(scratch)], 10)
                    if (result.returncode == 0 and (info := ordinary_file(scratch))
                            and 0 < info.st_size <= MAX_ARTWORK_BYTES):
                        thumbnail = True
                        break
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if not thumbnail:
                LOGGER.warning('Personal Media could not create a thumbnail for a %s file.', row['kind'])
        return {'duration': duration, 'thumbnail': thumbnail}

    def _publish_preview(self, owner, key, entry, generation):
        row, path, stamp = entry
        cache = self._cache(owner)
        if cached := self._read_preview(owner, key, stamp):
            with self.lock:
                state = self.owners[owner]
                if generation == state.generation:
                    state.artwork[key] = {**cached, 'stamp': stamp}
            return
        if path.resolve(strict=True) != path:
            return
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.preview-', dir=cache) as temporary:
            scratch = Path(temporary) / 'preview.jpg'
            art = self.library_artwork(owner, path) if self.library_artwork and row['source'] == 'master' else None
            if not art:
                art = existing_thumbnail(path)
            source = ordinary_file(art) if art else None
            if source and 0 < source.st_size <= MAX_ARTWORK_BYTES and art.suffix.lower() in SAFE_IMAGES:
                shutil.copyfile(art, scratch)
                meta = {'duration': None, 'thumbnail': True, 'extension': art.suffix.lower()}
            else:
                meta = self._preview(row, path, scratch)
                if not meta['thumbnail']:
                    suffix = Path(row['name']).suffix.lower()
                    png = scratch.with_suffix('.png')
                    try:
                        provider = self.photo_tool if row['kind']=='photo' else self.video_tool
                        if os.name == 'nt':
                            windows_thumbnail(path, png, suffix)
                        elif provider:
                            self._run_media_tool(provider, ['-s', '320', str(path), str(png)], 10)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    if (info := ordinary_file(png)) and 0 < info.st_size <= MAX_ARTWORK_BYTES:
                        png.replace(scratch)
                        meta.update(thumbnail=True, extension='.png')
                    elif row['kind']=='photo' and suffix in SAFE_IMAGES and path.stat().st_size <= MAX_ARTWORK_BYTES:
                        shutil.copyfile(path, scratch)
                        meta.update(thumbnail=True, extension=suffix)
            meta['revision'] = 3
            with self.lock:
                state = self.owners[owner]
                current = self._current(owner, key)
                if self.stopping or not current or current[2] != stamp or generation != state.generation:
                    return
                target = cache / f'{key}-{stamp}{meta.get("extension", ".jpg")}'
                if meta['thumbnail']:
                    scratch.replace(target)
                write_object(target.with_suffix('.json'), meta)
                state.artwork[key] = {**meta, 'stamp': stamp}

    def _purge(self, owner, entries, master):
        cache = self._cache(owner)
        valid = {f'{key}-{entry[2]}' for key, entry in entries.items()}
        objects = []
        for path in cache.glob('*'):
            if path.suffix not in {*SAFE_IMAGES, '.json'}:
                continue
            if path.stem not in valid and (not master or master['state'] == 'ready'):
                path.unlink(missing_ok=True)
            elif path.suffix in SAFE_IMAGES and (info := ordinary_file(path)):
                objects.append((info.st_mtime_ns, path, info.st_size))
        total = sum(item[2] for item in objects)
        if total > MAX_ARTWORK_CACHE:
            for _, path, size in sorted(objects):
                path.unlink(missing_ok=True)
                with self.lock:
                    key = path.stem.partition('-')[0]
                    if item := self.owners[owner].artwork.get(key):
                        item['thumbnail'] = False
                total -= size
                if total <= MAX_ARTWORK_CACHE:
                    break
        display = []
        for path in (cache / 'display').glob('*.jpg'):
            try:
                if path.stem not in valid and (not master or master['state'] == 'ready'):
                    path.unlink(missing_ok=True)
                elif info := ordinary_file(path):
                    display.append((info.st_mtime_ns, path, info.st_size))
            except OSError:
                continue
        total = sum(size for _, _, size in display)
        if total > MAX_ARTWORK_CACHE:
            for _, path, size in sorted(display):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    continue
                total -= size
                if total <= MAX_ARTWORK_CACHE:
                    break

    def _work(self):
        while True:
            job = None
            with self.condition:
                if self.stopping:
                    return
                now = time.monotonic()
                for owner, state in self.owners.items():
                    if state.due <= now:
                        job = (owner, state.generation, state.directories)
                        break
                if job is None:
                    for owner, state in self.owners.items():
                        while state.priority:
                            key, _ = state.priority.popitem(last=False)
                            entry = state.uploads.get(key) or state.linked.get(key)
                            if (entry and Path(entry[0]['name']).suffix.lower() in TOOLS
                                    and state.artwork.get(key, {}).get('stamp') != entry[2]
                                    and key not in self._setting(state, 'hidden', list, [])):
                                job = (owner, state.generation, key, entry)
                                break
                        if job is not None:
                            break
                if job is None:
                    for owner, state in self.owners.items():
                        for key, entry in state.candidates:
                            row, path, stamp = entry
                            if Path(row['name']).suffix.lower() not in TOOLS or state.artwork.get(key, {}).get('stamp') == stamp:
                                continue
                            job = (owner, state.generation, key, entry)
                            break
                        if job is not None:
                            break
                if job is None:
                    deadline = min((state.due for state in self.owners.values()), default=now + self.interval)
                    self.condition.wait(max(.1, deadline - time.monotonic()))
                    continue
            owner, generation = job[:2]
            try:
                if len(job) == 3:
                    def publish_batch(entries, scanned, master):
                        with self.lock:
                            state = self.owners[owner]
                            if generation == state.generation and not state.indexed:
                                state.linked = dict(entries)
                                state.directories = dict(scanned)
                                state.master = dict(master)
                    publish = publish_batch if not job[2] else None
                    uploads, linked, directories, master = self._scan(owner, job[2], publish)
                    with self.lock:
                        state = self.owners[owner]
                        if generation != state.generation:
                            continue
                        state.uploads, state.linked, state.directories = uploads, linked, directories
                        state.master = master
                        state.indexed = True
                        state.due = time.monotonic() + self.interval
                        entries = state.rows
                        state.candidates = iter(self._visible(state).items())
                        state.artwork = {key: value for key, value in state.artwork.items()
                                         if key in entries and value['stamp'] == entries[key][2]}
                    self._purge(owner, entries, master)
                else:
                    self._publish_preview(owner, job[2], job[3], generation)
            except (OSError, RuntimeError, ValueError):
                LOGGER.warning('Personal Media could not access the configured storage.')
                with self.lock:
                    if len(job) == 3:
                        state = self.owners[owner]
                        state.due = time.monotonic() + self.interval
                    else:
                        self.owners[owner].artwork[job[2]] = {'stamp': job[3][2], 'thumbnail': False}
