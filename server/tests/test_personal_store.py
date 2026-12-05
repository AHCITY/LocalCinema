"""Personal Media regression coverage with isolated originals and selected folders."""

import io
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import personal_media as media


class PersonalStoreTests(unittest.TestCase):
    owner = 'a' * 32
    other = 'b' * 32

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / 'data'
        self.store = media.Store(self.data, ffmpeg='', ffprobe='', interval=.1)
        self.addCleanup(self.store.close)

    def wait_for(self, match):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            view = self.store.view(self.owner)
            if match(view):
                return view
            time.sleep(.05)
        self.fail(f'Personal Media did not finish the requested work. {view}')

    def upload(self, content, filename, folder=''):
        return self.store.import_file(self.owner, io.BytesIO(content), len(content), filename, '', folder)

    def test_large_import_reads_with_bounded_memory_and_preserves_virtual_paths(self):
        total = 5 * 1024 ** 2 + 7
        class SyntheticStream:
            remaining = total
            largest_read = 0

            def read(self, size):
                size = min(size, self.remaining)
                self.largest_read = max(size, self.largest_read)
                self.remaining -= size
                return b'x' * size

        stream = SyntheticStream()
        with self.assertRaises(media.UploadError):
            self.store.import_file(self.owner, stream, total, 'large.mp4', 'video/mp4', '../escape')
        self.assertEqual(stream.remaining, total)
        row = self.store.import_file(self.owner, stream, total, 'large.mp4', 'video/mp4', 'Family/Trips')
        self.assertEqual((stream.remaining, stream.largest_read), (0, media.BUFFER))
        self.assertEqual(self.store.view(self.owner)['folders'], ['Family', 'Family/Trips'])
        source = self.store.original(self.owner, row['id'])[1]
        self.assertEqual(source.stat().st_size, total)

    def test_legacy_uploads_and_manual_order_preserve_originals(self):
        previous = media.receive(self.data, self.owner, io.BytesIO(b'data'), 4, 'first.mp4', 'video/mp4')
        info = media.owner_directory(self.data, self.owner) / previous['id'] / 'info.json'
        legacy = json.loads(info.read_text(encoding='utf-8'))
        legacy.pop('folder')
        legacy.pop('source')
        legacy.pop('sha256')
        info.write_text(json.dumps(legacy), encoding='utf-8')
        second = self.upload(b'second', 'second.mp4')
        self.assertTrue(self.upload(b'data', 'same bytes.mp4')['duplicate'])
        self.assertEqual(self.store.view(self.other)['items'], [])
        self.assertIsNone(self.store.original(self.other, previous['id']))
        self.store.manage(self.owner, {'action': 'rename', 'id': previous['id'], 'title': 'My clip'})
        self.store.manage(self.owner, {'action': 'autoplay', 'enabled': True})
        self.store.manage(self.owner, {'action': 'progress', 'id': previous['id'], 'seconds': 2.5})
        self.store.manage(self.owner, {'action': 'order', 'folder': '', 'ids': [second['id'], previous['id']]})
        third = self.upload(b'third', 'third.mp4')
        with self.assertRaises(media.UploadError):
            self.store.manage(self.other, {'action': 'remove', 'id': previous['id']})
        self.store.close()
        persisted = media.Store(self.data, ffmpeg='', ffprobe='')
        self.addCleanup(persisted.close)
        rows = persisted.view(self.owner)['items']
        self.assertEqual([row['id'] for row in rows], [second['id'], previous['id'], third['id']])
        self.assertEqual((rows[1]['title'], rows[1]['position']), ('My clip', 2.5))
        self.assertTrue(persisted.view(self.owner)['autoplay'])
        self.assertEqual(persisted.original(self.owner, previous['id'])[1].read_bytes(), b'data')
        persisted.manage(self.owner, {'action': 'remove', 'id': previous['id']})
        self.assertIsNone(persisted.original(self.owner, previous['id']))
        removed = media.owner_directory(self.data, self.owner) / '.removed' / previous['id'] / 'original'
        self.assertEqual(removed.read_bytes(), b'data')

    def test_selected_folder_scans_changes_and_never_removes_source_media(self):
        master = self.root / 'collection'
        nested = master / 'events' / 'winter'
        nested.mkdir(parents=True)
        (master / 'empty').mkdir()
        (nested / 'photo10.png').write_bytes(b'ten')
        (nested / 'photo2.png').write_bytes(b'two')
        (nested / 'credentials.txt').write_bytes(b'excluded')
        outside = self.root / 'outside.png'
        outside.write_bytes(b'outside')
        try:
            (nested / 'escape.png').symlink_to(outside)
        except OSError:
            pass
        media.configure_master(self.data, self.owner, master)
        view = self.wait_for(lambda result: len(result['items']) == 2)
        self.assertEqual(view['folders'], ['empty', 'events', 'events/winter'])
        self.assertEqual([row['name'] for row in view['items']], ['photo2.png', 'photo10.png'])
        self.assertEqual(view['master'], {'name': 'collection', 'state': 'ready'})
        linked = view['items'][0]
        (nested / 'photo10.png').rename(nested / 'photo8.png')
        renamed = self.wait_for(lambda result: [row['name'] for row in result['items']] == ['photo2.png', 'photo8.png'])
        if (nested / 'photo8.png').stat().st_ino:
            self.assertEqual(renamed['items'][1]['id'], view['items'][1]['id'])
        self.assertIsNone(self.store.original(self.other, linked['id']))
        self.store.manage(self.owner, {'action': 'remove', 'id': linked['id']})
        self.assertEqual((nested / 'photo2.png').read_bytes(), b'two')
        (nested / 'photo11.png').write_bytes(b'eleven')
        self.wait_for(lambda result: [row['name'] for row in result['items']] == ['photo8.png', 'photo11.png'])
        (nested / 'photo8.png').unlink()
        self.wait_for(lambda result: [row['name'] for row in result['items']] == ['photo11.png'])
        master.rename(self.root / 'detached')
        self.wait_for(lambda result: result['master']['state'] == 'offline' and not result['items'])
        media.configure_master(self.data, self.owner, None)
        self.wait_for(lambda result: result['master'] is None)
        self.assertTrue((self.root / 'detached' / 'events' / 'winter' / 'photo2.png').is_file())

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg tools unavailable')
    def test_background_artwork_duration_and_cache_invalidation(self):
        self.store.close()
        self.store = media.Store(self.data, interval=.1)
        self.addCleanup(self.store.close)
        master = self.root / 'artwork'
        master.mkdir()
        source = master / 'short.mp4'

        def clip(seconds):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            'testsrc2=size=160x90:rate=25', '-t', str(seconds), '-c:v', 'mpeg4', str(source)],
                           check=True, timeout=20)

        clip(.4)
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(source), '-frames:v', '1', str(master / 'photo.png')],
                       check=True, timeout=20)
        media.configure_master(self.data, self.owner, master)
        first = self.wait_for(lambda result: len(result['items']) == 2 and all(row['thumbnail'] for row in result['items']))
        row = next(row for row in first['items'] if row['kind'] == 'video')
        preview = self.store.thumbnail(self.owner, row['id'])
        self.assertAlmostEqual(row['duration'], .4)
        self.assertTrue(preview.read_bytes().startswith(b'\xff\xd8\xff'))
        self.assertIsNone(self.store.thumbnail(self.other, row['id']))
        clip(.8)
        second = self.wait_for(lambda result: any(row['duration'] == .8 and row['thumbnail'] for row in result['items']))
        entry = next(candidate for candidate in second['items'] if candidate['id'] == row['id'])
        self.assertNotEqual(entry['thumbnail'], row['thumbnail'])
        self.assertIsNone(self.store.thumbnail(self.owner, row['id'], row['thumbnail'].split('?v=')[1]))
        cached = self.store.thumbnail(self.owner, row['id'])
        self.store.close()
        self.store = media.Store(self.data, interval=.1)
        self.addCleanup(self.store.close)
        self.wait_for(lambda result: any(row['duration'] == .8 for row in result['items']))
        self.assertEqual(self.store.thumbnail(self.owner, row['id']), cached)


if __name__ == '__main__':
    unittest.main()
