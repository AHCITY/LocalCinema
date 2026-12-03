"""Private, profile-scoped originals. Files become visible after complete uploads."""

import errno
import json
import mimetypes
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path


MAX_BYTES = 20 * 1024 ** 3
BUFFER = 128 * 1024
IDENTIFIER = re.compile(r'[a-f0-9]{32}')
INLINE = {
    'image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/bmp',
    'image/avif', 'image/heic', 'image/heif', 'image/tiff',
    'video/mp4', 'video/webm', 'video/ogg', 'video/quicktime', 'video/mpeg',
    'video/x-matroska', 'video/x-msvideo', 'video/3gpp', 'video/mp2t',
}


class UploadError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def owner_directory(data, owner):
    if not IDENTIFIER.fullmatch(owner):
        raise ValueError('Invalid profile')
    return data / 'personal-media' / owner


def original(data, owner, key):
    if not IDENTIFIER.fullmatch(key):
        return None
    entry = owner_directory(data, owner) / key
    try:
        row = json.loads((entry / 'info.json').read_text(encoding='utf-8'))
        payload = entry / 'original'
        return (row, payload) if row['id'] == key and payload.is_file() else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def catalog(data, owner):
    directory = owner_directory(data, owner)
    entries = (original(data, owner, child.name) for child in directory.glob('*'))
    return sorted((entry[0] for entry in entries if entry), key=lambda row: row['added'], reverse=True)


def receive(data, owner, stream, length, filename, declared_type):
    name = Path(filename.replace('\\', '/')).name
    name = re.sub(r'[\x00-\x1f\x7f]', '', name).strip()
    if not name or name in ('.', '..') or len(name) > 255:
        raise UploadError(400, 'Choose a file with a valid name of up to 255 characters.')
    if length is None:
        raise UploadError(411, 'The client must provide the file size.')
    if length <= 0:
        raise UploadError(400, 'Empty files cannot be uploaded.')
    if length > MAX_BYTES:
        raise UploadError(413, 'The maximum upload size is 20 GB per file.')
    guessed = mimetypes.guess_type(name)[0]
    declared_type = declared_type.partition(';')[0].strip().lower()
    mime = guessed or declared_type
    kind = 'photo' if mime.startswith('image/') else 'video' if mime.startswith('video/') else 'file'
    key = uuid.uuid4().hex
    directory = owner_directory(data, owner)
    row = {'id': key, 'name': name, 'size': length, 'kind': kind, 'added': time.time(),
           'mime': mime if mime in INLINE else 'application/octet-stream', 'preview': mime in INLINE}
    try:
        directory.mkdir(parents=True, exist_ok=True)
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
                    remaining -= len(chunk)
            (entry / 'info.json').write_text(json.dumps(row, ensure_ascii=False), encoding='utf-8')
            entry.rename(directory / key)
    except TimeoutError as exc:
        raise UploadError(408, 'The upload stalled. Please retry.') from exc
    except OSError as exc:
        message = 'There is not enough free space on the server.' if exc.errno == errno.ENOSPC else 'The server could not save the upload. Check its storage and retry.'
        raise UploadError(507 if exc.errno == errno.ENOSPC else 500, message) from exc
    return row
