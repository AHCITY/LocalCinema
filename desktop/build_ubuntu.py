"""Build architecture-independent Ubuntu DEBs from reviewed Python source.

Run with the same build environment as build_windows.py. Runtime GTK/WebKit comes
from Ubuntu's package manager, not a Windows binary or a bundled browser.
"""
import gzip
import importlib.metadata as metadata
import io
from pathlib import Path, PurePosixPath
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = '1.5.5'
OUT = HERE / 'dist/ubuntu'
OUT.mkdir(parents=True, exist_ok=True)


def archive(files, *, include_directories=False):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz', format=tarfile.PAX_FORMAT) as tar:
        if include_directories:
            directories = {str(parent) for name in files for parent in PurePosixPath(name).parents if str(parent) != '.'}
            for name in sorted(directories):
                entry = tarfile.TarInfo(name)
                entry.type = tarfile.DIRTYPE
                entry.mode = 0o755
                tar.addfile(entry)
        for name, (content, executable) in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = 0o755 if executable else 0o644
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = 'root'
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def deb(name, depends, description, files, recommends=''):
    size = sum(len(value[0]) for value in files.values()) // 1024 + 1
    control = f'Package: {name}\nVersion: {VERSION}\nSection: video\nPriority: optional\nArchitecture: all\nMaintainer: AHCITY <AHCITY@users.noreply.github.com>\nInstalled-Size: {size}\nDepends: {depends}\n'
    if recommends:
        control += f'Suggests: {recommends}\n'
    control += f'Homepage: https://github.com/AHCITY/LocalCinema\nDescription: {description}\n'
    members = [('debian-binary', b'2.0\n'), ('control.tar.gz', archive({'control': (control.encode(), False)})),
               ('data.tar.gz', archive(files, include_directories=True))]
    target = OUT / f'{name}_{VERSION}_all.deb'
    with target.open('wb') as file:
        file.write(b'!<arch>\n')
        for member, content in members:
            header = f'{member + "/":<16}{0:<12}{0:<6}{0:<6}{"100644":<8}{len(content):<10}`\n'
            file.write(header.encode('ascii'))
            file.write(content)
            if len(content) % 2:
                file.write(b'\n')
    print(target.name, target.stat().st_size)


common = {}
def add(path, name):
    common[name] = (path.read_bytes(), False)

for filename in ('connection.py', 'native.py', 'errors.py', 'updates.py'):
    add(HERE / filename, 'usr/share/localcinema/desktop/' + filename)
add(HERE / 'ui/style.css', 'usr/share/localcinema/desktop/ui/style.css')
add(HERE / 'assets/icon.png', 'usr/share/localcinema/desktop/ui/icon.png')
# Only pure-Python runtime files: no .NET assemblies, native DLLs or Android JARs.
for package in ['pywebview', 'bottle', 'proxy_tools', 'typing_extensions']:
    dist = metadata.distribution(package)
    for relative in dist.files or []:
        parts = Path(relative).parts
        source = Path(dist.locate_file(relative))
        if not source.is_file() or '..' in parts or '__pycache__' in parts:
            continue
        if 'license' in source.name.lower() or 'copying' in source.name.lower() or 'notice' in source.name.lower():
            add(source, f'usr/share/doc/localcinema-common/licenses/{package}-{source.name}')
        elif not any('.dist-info' in p for p in parts) and source.suffix in ('.py', '.js', '.css', '.html'):
            add(source, 'usr/share/localcinema/vendor/' + Path(relative).as_posix())
add(ROOT / 'LICENSE', 'usr/share/doc/localcinema-common/copyright')
add(ROOT / 'THIRD_PARTY_NOTICES.md', 'usr/share/doc/localcinema-common/THIRD_PARTY_NOTICES.md')
icon = HERE / 'assets/icon.png'
add(icon, 'usr/share/icons/hicolor/256x256/apps/localcinema.png')
deb('localcinema-common', 'python3 (>= 3.10)', 'LocalCinema shared desktop runtime', common)
gui = f'localcinema-common (= {VERSION}), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, gstreamer1.0-plugins-good, gstreamer1.0-libav'
for name, title in [('client', 'LocalCinema'), ('server', 'LocalCinema Server')]:
    command = 'localcinema' if name == 'client' else 'localcinema-server'
    entrypoint = 'client.py' if name == 'client' else 'main.py'
    launcher = '#!/bin/sh\nexport PYTHONPATH="/usr/share/localcinema/vendor${PYTHONPATH:+:$PYTHONPATH}"\nexec /usr/bin/python3 /usr/share/localcinema/desktop/' + entrypoint + ' "$@"\n'
    entry = f'[Desktop Entry]\nType=Application\nName={title}\nComment={"Watch your home media library" if name == "client" else "Manage your home media server"}\nExec={command}\nIcon=localcinema\nTerminal=false\nCategories=AudioVideo;Video;\nStartupNotify=true\n'
    files = {
        'usr/bin/' + command: (launcher.encode(), True),
        'usr/share/applications/' + command + '.desktop': (entry.encode(), False),
    }
    for filename in (['client.py'] if name == 'client' else ['main.py','core.py','tray_linux.py']):
        files['usr/share/localcinema/desktop/' + filename] = ((HERE / filename).read_bytes(), False)
    for filename in (['client.html','client.js','update-ui.js','viewer-tools.js'] if name == 'client' else ['index.html','server.js']):
        files['usr/share/localcinema/desktop/ui/' + filename] = ((HERE / 'ui' / filename).read_bytes(), False)
    if name == 'server':
        for path in (ROOT / 'server').rglob('*'):
            rel = path.relative_to(ROOT / 'server')
            if not path.is_file() or any(p.startswith('.') or p in ('tests', '__pycache__') for p in rel.parts):
                continue
            if len(rel.parts) == 1 and path.name != 'brand.png' and path.suffix not in ('.py', '.html', '.css', '.js'):
                continue
            files['usr/share/localcinema/server/' + rel.as_posix()] = (path.read_bytes(), False)
    deb('localcinema-' + name, gui + (', gir1.2-ayatanaappindicator3-0.1' if name=='server' else ''), title + ' desktop application', files, recommends='ffmpeg' if name == 'server' else '')
install = '''#!/bin/sh
set -eu
cd "$(dirname "$0")"
printf '\nLocalCinema 1.5.5 — Ubuntu 22.04 / 24.04\n1) App (watch movies)\n2) Server manager\n3) Both\nChoose [1-3]: '
read -r choice
case "$choice" in
  1) packages='./localcinema-client_1.5.5_all.deb' ;;
  2) packages='./localcinema-server_1.5.5_all.deb' ;;
  3) packages='./localcinema-client_1.5.5_all.deb ./localcinema-server_1.5.5_all.deb' ;;
  *) printf 'No changes made. Choose 1, 2 or 3 next time.\n'; exit 1 ;;
esac
# Word splitting intentionally expands these fixed package names; no user text.
sudo apt install ./localcinema-common_1.5.5_all.deb $packages
printf '\nOpen LocalCinema or LocalCinema Server from Applications.\n'
'''
readme = '''LocalCinema for Ubuntu 22.04 / 24.04

Extract this archive, open its folder in Terminal and run: sh install.sh
Choose App, Server manager, or Both. apt installs the required GTK/WebKit/GStreamer
packages from your configured Ubuntu repositories (internet and sudo required).
No Python pip installation, Google services, or bundled Chromium is required.
For manual installation: sudo apt install ./localcinema-common_*.deb ./localcinema-client_*.deb ./localcinema-server_*.deb

Open the app from Applications. The client discovers or remembers your LAN server.
The server manager lets you choose media and profiles/artwork folders, then Start.
Existing data: select the original folder containing .media_server_data and .env.
Keep media root unchanged to preserve existing video identifiers. Stop a server
before changing folders. Closing the manager stops only the server it started.

Runtime support depends on installed codecs. MP4 H.264/AAC is recommended. No
transcoding, network/firewall changes, or OS startup services are enabled.
See the release verification notes for tested Ubuntu environments and limitations. These packages contain portable Python source, not an EXE.
'''
bundle = {file.name: (file.read_bytes(), False) for file in OUT.glob(f'*_{VERSION}_all.deb')}
bundle['install.sh'] = (install.encode(), True)
bundle['README.txt'] = (readme.encode(), False)
(OUT / f'LocalCinema-Ubuntu-v{VERSION}.tar.gz').write_bytes(archive(bundle))
