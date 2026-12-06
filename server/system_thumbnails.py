"""Use the desktop's thumbnail providers without adding a runtime dependency."""

import hashlib
import os
from pathlib import Path
import struct
import sys
import zlib


def existing_thumbnail(path):
    if not sys.platform.startswith('linux'):
        return None
    base = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'thumbnails'
    uri = path.as_uri().encode()
    name = hashlib.md5(uri, usedforsecurity=False).hexdigest() + '.png'
    modified = str(int(path.stat().st_mtime)).encode()
    for size in ('large', 'normal', 'x-large'):
        entry = base / size / name
        try:
            if not entry.is_file() or entry.is_symlink() or entry.stat().st_size > 384 * 1024:
                continue
            png = entry.read_bytes()
            if not png.startswith(b'\x89PNG\r\n\x1a\n'):
                continue
            offset, metadata = 8, {}
            while offset + 12 <= len(png):
                length, kind = struct.unpack_from('>I4s', png, offset)
                end = offset + 12 + length
                if end > len(png):
                    break
                if kind == b'tEXt':
                    key, _, value = png[offset+8:end-4].partition(b'\0')
                    metadata[key] = value
                offset = end
            if metadata.get(b'Thumb::URI') == uri and metadata.get(b'Thumb::MTime') == modified:
                return entry
        except OSError:
            continue
    return None


def windows_thumbnail(path, target, suffix):
    if os.name != 'nt':
        return False
    import ctypes as c
    from ctypes import wintypes as w
    import uuid

    class Bitmap(c.Structure):
        _fields_ = [('type', w.LONG), ('width', w.LONG), ('height', w.LONG),
                    ('stride', w.LONG), ('planes', w.WORD), ('bits_pixel', w.WORD), ('bits', c.c_void_p)]

    # Uploaded originals are stored without a suffix. A temporary hard link gives
    # Explorer the type hint it needs while keeping the original bytes in place.
    if path.suffix.lower() != suffix:
        alias = target.with_name('source' + suffix)
        os.link(path, alias)
        path = alias

    ole, shell, gdi = c.windll.ole32, c.windll.shell32, c.windll.gdi32
    if ole.CoInitializeEx(None, 2) < 0:
        return False
    factory, handle = c.c_void_p(), c.c_void_p()
    dc = None
    try:
        iid = c.create_string_buffer(uuid.UUID('bcc18b79-ba16-442f-80c4-8a59c30c463b').bytes_le)
        shell.SHCreateItemFromParsingName.argtypes = (w.LPCWSTR, c.c_void_p, c.c_void_p, c.POINTER(c.c_void_p))
        if shell.SHCreateItemFromParsingName(str(path), None, iid, c.byref(factory)) < 0:
            return False
        vtable = c.cast(factory, c.POINTER(c.POINTER(c.c_void_p)))[0]
        get_image = c.WINFUNCTYPE(c.c_long, c.c_void_p, w.SIZE, w.DWORD, c.POINTER(c.c_void_p))(vtable[3])
        for flags in (0x18, 0x08):  # cached thumbnail first, then the installed provider
            if get_image(factory, w.SIZE(320, 200), flags, c.byref(handle)) >= 0:
                break
        if not handle:
            return False
        bitmap = Bitmap()
        gdi.GetObjectW.argtypes = (c.c_void_p, c.c_int, c.c_void_p)
        if not gdi.GetObjectW(handle, c.sizeof(bitmap), c.byref(bitmap)):
            return False
        width, height = bitmap.width, bitmap.height
        if not (0 < width <= 512 and 0 < height <= 512):
            return False
        gdi.CreateCompatibleDC.restype = c.c_void_p
        dc = gdi.CreateCompatibleDC(None)
        if not dc:
            return False
        info = c.create_string_buffer(struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0))
        data = c.create_string_buffer(width * height * 4)
        gdi.GetDIBits.argtypes = (c.c_void_p, c.c_void_p, w.UINT, w.UINT, c.c_void_p, c.c_void_p, w.UINT)
        if gdi.GetDIBits(dc, handle, 0, height, data, info, 0) != height:
            return False
        pixels = data.raw
        rows = bytearray()
        step = max(1, (width + 319)//320, (height + 199)//200)
        output_width = (width + step - 1)//step
        output_height = (height + step - 1)//step
        for start in range(0, len(pixels), width * 4 * step):
            line = pixels[start:start+width*4]
            rgb = bytearray(output_width * 3)
            stride = 4 * step
            rgb[::3], rgb[1::3], rgb[2::3] = line[2::stride], line[1::stride], line[::stride]
            rows.extend(b'\0' + rgb)
        def chunk(name, value):
            return struct.pack('>I', len(value)) + name + value + struct.pack('>I', zlib.crc32(name + value))
        header = struct.pack('>IIBBBBB', output_width, output_height, 8, 2, 0, 0, 0)
        target.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
                           + chunk(b'IDAT', zlib.compress(rows, 2)) + chunk(b'IEND', b''))
        return True
    finally:
        if dc:
            gdi.DeleteDC.argtypes = (c.c_void_p,)
            gdi.DeleteDC(dc)
        if handle:
            gdi.DeleteObject.argtypes = (c.c_void_p,)
            gdi.DeleteObject(handle)
        if factory:
            release = c.WINFUNCTYPE(w.ULONG, c.c_void_p)(vtable[2])
            release(factory)
        ole.CoUninitialize()
