import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from compatibility import plan,commit,compatible_file
from downloads import Availability

class Compatibility(unittest.TestCase):
    def test_incomplete_and_outside_files_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);movie=root/'movie.mkv';movie.write_bytes(b'test');library=root/'library';library.mkdir()
            with self.assertRaisesRegex(ValueError,'inside'):plan(library,movie,root/'data')
            with patch('downloads.Downloads.get',return_value=Availability(4)):
                with self.assertRaisesRegex(ValueError,'Finish downloading'):plan(root,movie,root/'data')
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg test tools unavailable')
    def test_real_remux_preserves_audio_text_subtitles_and_invalidates_stale_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);movie=root/'test.mkv';sub=root/'text.srt'
            sub.write_text('1\n00:00:00,000 --> 00:00:01,000\nLocalCinema\n')
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=5','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-i',str(sub),'-t','2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-c:s','srt',str(movie)],check=True,capture_output=True)
            job=plan(root,movie,root/'data');self.assertTrue(job['copiedVideo'])
            subprocess.run(job['args'],check=True,capture_output=True);commit(job)
            target=compatible_file(root/'data',job['item']);self.assertIsNotNone(target)
            result=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(target)]))
            self.assertEqual([s['codec_name'] for s in result['streams']],['h264','aac','mov_text'])
            movie.write_bytes(movie.read_bytes()+b'changed')
            item={**job['item'],'size':movie.stat().st_size,'modified':movie.stat().st_mtime}
            self.assertIsNone(compatible_file(root/'data',item))

if __name__=='__main__':unittest.main()
