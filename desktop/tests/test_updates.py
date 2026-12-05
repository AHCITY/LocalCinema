import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updates


def release(version='2.10.0', *, draft=False, prerelease=False, digest='a' * 64):
    name = f'LocalCinema-Setup-v{version}-x64.exe'
    return {'tag_name': f'v{version}', 'draft': draft, 'prerelease': prerelease, 'assets': [
        {'name': name, 'state': 'uploaded', 'browser_download_url': f'{updates.RELEASES}/download/v{version}/{name}',
         'size': 3, 'digest': 'sha256:' + digest},
    ]}


class UpdateTests(unittest.TestCase):
    def test_only_stable_newer_exact_platform_assets(self):
        rows = [release('2.10.0'), release('2.9.9'), release('9.0.0', draft=True),
                release('10.0.0', prerelease=True), release('12.0.0', digest='bad'),
                release('1.0.0'), {'draft':False, 'prerelease':False, 'tag_name':'v5.0.0','assets':None}]
        self.assertEqual(updates.choose_release(rows, 'Windows', 'AMD64')['version'], '2.10.0')
        self.assertIsNone(updates.choose_release(rows, 'Windows', 'arm64'))
        self.assertIsNone(updates.choose_release(rows, 'Linux', 'AMD64'))
        rows[0]['assets'][0]['browser_download_url'] = 'https://example.invalid/file.exe'
        self.assertEqual(updates.choose_release(rows, 'Windows', 'AMD64')['version'], '2.9.9')

    def test_check_fails_closed_without_a_publisher_key(self):
        with tempfile.TemporaryDirectory() as root:
            updater = updates.Updates(root, root)
            updater.available = updates.choose_release([release()], 'Windows', 'AMD64')
            self.assertFalse(updater.state()['canDownload'])
            with self.assertRaisesRegex(ValueError, 'official release'):
                updater.download()

    def test_corruption_and_wrong_publisher_are_rejected(self):
        with tempfile.TemporaryDirectory() as root, patch('updates.platform.system', return_value='Windows'), patch('updates.subprocess.run') as run:
            path = Path(root) / 'setup.exe'
            path.write_bytes(b'abc')
            offer = updates.choose_release([release()], 'Windows', 'AMD64')
            with self.assertRaisesRegex(OSError, 'checksum'):
                updates.verify_installer(path, offer, 'c' * 64)
            run.assert_not_called()
            offer['sha256'] = hashlib.sha256(b'abc').hexdigest()
            run.return_value = Mock(returncode=0, stdout='b' * 64)
            with self.assertRaisesRegex(OSError, 'trusted publisher'):
                updates.verify_installer(path, offer, 'c' * 64)
            run.return_value = Mock(returncode=0, stdout='C' * 64)
            updates.verify_installer(path, offer, 'c' * 64)


if __name__ == '__main__':
    unittest.main()
