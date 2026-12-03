import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import server


class Thumbnails(unittest.TestCase):
    def test_background_cache_is_stable_and_invalidates_on_file_change(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);media=root/'media';media.mkdir();source=media/'Movie.mp4';source.write_bytes(b'first')
            def extract(command, **kwargs):
                Path(command[-1]).write_bytes(b'\xff\xd8\xfffixture')
                return SimpleNamespace(returncode=0)
            with patch.object(server,'THUMB_DIR',root/'thumbnails'),patch.object(server.subprocess,'run',side_effect=extract) as run:
                lib=server.Library(media);lib.ffmpeg='fixture-ffmpeg'
                first=lib.scan()[0];key=first['id'];lib.thumbnail_jobs[key][1].result(timeout=3)
                for _ in range(3):
                    with patch.object(server.os, 'walk', side_effect=AssertionError('Unexpected directory scan')):
                        item=lib.refresh_artwork()[0]
                    self.assertTrue(item['hasArtwork']);self.assertTrue(item['hasPreview']);self.assertFalse(item['thumbnailPending']);self.assertEqual(item['id'],key)
                self.assertEqual(run.call_count,1)
                source.write_bytes(b'updated video content')
                lib.scan();lib.thumbnail_jobs[key][1].result(timeout=3)
                self.assertEqual(run.call_count,2)
                self.assertTrue(lib.scan()[0]['hasPreview'])
                lib.thumbnail_worker.shutdown(wait=True)

    def test_manual_artwork_mirrors_relative_media_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);movie=root/'Movies'/'A.mp4';movie.parent.mkdir();movie.write_bytes(b'fixture')
            poster=root/'Posters'/'Movies'/'A.jpg';poster.parent.mkdir(parents=True);poster.write_bytes(b'poster')
            preview=root/'Thumbnails'/'Movies'/'A.png';preview.parent.mkdir(parents=True);preview.write_bytes(b'preview')
            lib=server.Library(root);lib.ffmpeg=None
            item=lib.scan()[0]
            self.assertEqual(server.artwork_file(root,item),poster)
            self.assertEqual(server.preview_file(item,root),preview)
            self.assertTrue(item['hasArtwork']);self.assertTrue(item['hasPreview'])
            self.assertIsNone(server.manual_artwork(root,{'path':'../../outside.mp4'},'Posters'))


if __name__=='__main__':unittest.main()
