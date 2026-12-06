"""Stage the TV APK and standalone web server. Include only named runtime files."""

import argparse
import hashlib
from pathlib import Path
import shutil
import zipfile


ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.5.4'
SERVER_FILES = (
    '.env.example', 'app.css', 'app.js', 'bootstrap.js', 'brand.png', 'compatibility.py',
    'downloads.py', 'index.html', 'lan_discovery.py', 'legacy.html', 'legacy.js',
    'personal.html', 'personal.css', 'personal.js', 'personal-library.js', 'personal_media.py', 'system_thumbnails.py',
    'player.css', 'progressive_mp4.py', 'server.py', 'start.bat',
)


def package(output):
    output.mkdir(parents=True, exist_ok=True)
    server = ROOT / 'server'
    files = [(server / name, name) for name in SERVER_FILES]
    for folder in ('avatars', 'vendor/videojs/v10', 'vendor/photoswipe'):
        files.extend((file, file.relative_to(server).as_posix())
                     for file in sorted((server / folder).rglob('*')) if file.is_file())
    for name in ('LICENSE', 'dist/video-js.min.css', 'dist/video.core.min.js'):
        path = server / 'vendor/videojs' / name
        if path.is_file():
            files.append((path, path.relative_to(server).as_posix()))
    files.extend((ROOT / name, name) for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'))

    archive_path = output / f'LocalCinema-Web-Server-v{VERSION}.zip'
    with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for source, name in files:
            archive.write(source, 'LocalCinema-Web-Server/' + name)
        archive.writestr('LocalCinema-Web-Server/README.txt',
                         'LocalCinema Web Server\n\n'
                         'Python 3.10 or newer is required. Open a terminal in this folder and run:\n'
                         '  python server.py --media "path to your media folder"\n\n'
                         'On Windows you can also run start.bat. Open the address printed by the '
                         'server in your browser. On another device on the same home network, '
                         'use the printed LAN address.\n\n'
                         'For an existing library, keep the same media root and set the '
                         'LOCALCINEMA_HOME environment variable to the existing folder containing '
                         '.media_server_data and .env to retain profiles and watch history.\n')
    with zipfile.ZipFile(archive_path) as archive:
        invalid = archive.testzip()
        if invalid is not None:
            raise ValueError(f'Corrupt ZIP entry: {invalid}')

    apk = output / f'LocalCinema-Android-v{VERSION}.apk'
    shutil.copy2(ROOT / 'android/dist/LocalCinema-Android-release.apk', apk)
    for path in (archive_path, apk):
        print(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'release')
    package(parser.parse_args().output.resolve())
