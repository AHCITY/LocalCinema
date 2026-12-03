"""Run inside the Windows build venv. Produces an onedir application; no private data."""
from pathlib import Path
import shutil
import subprocess
import sys
import importlib.metadata as metadata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEST = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE / 'dist/windows'
assets = HERE / 'assets'
assets.mkdir(exist_ok=True)
source = ROOT / 'android/app/src/main/res/drawable-nodpi/icon.png'
shutil.copyfile(source, assets / 'icon.png')
# ICO with a PNG payload; supported by Windows Vista and newer.
import struct
png = source.read_bytes()
width, height = struct.unpack('>II', png[16:24])
(assets / 'icon.ico').write_bytes(struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', width if width < 256 else 0, height if height < 256 else 0, 0, 0, 1, 32, len(png), 22) + png)
def build(kind):
    client = kind == 'client'
    name = 'LocalCinema' if client else 'LocalCinema.Server'
    version = HERE / 'build' / (name + '-version.txt')
    version.parent.mkdir(exist_ok=True)
    version.write_text((HERE / 'windows/version.txt').read_text().replace("'LocalCinema'", repr('LocalCinema' if client else 'LocalCinema Server')).replace("'LocalCinema.exe'", repr(name + '.exe')), encoding='utf-8')
    args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed', '--name', name,
            '--paths', str(HERE), '--icon', str(assets / 'icon.ico'),
            '--distpath', str(DEST), '--workpath', str(HERE / ('build/windows-' + kind)), '--specpath', str(HERE / 'build'),
            '--version-file', str(version), '--hidden-import', 'webview.platforms.edgechromium', '--hidden-import', 'webview.platforms.winforms']
    for filename in (['client.html','client.js','style.css'] if client else ['index.html','server.js','style.css']):
        args += ['--add-data', f'{HERE / "ui" / filename};ui']
    for unused in ['PyQt5','PyQt6','PySide2','PySide6','gi','webview.platforms.android','webview.platforms.cocoa','webview.platforms.gtk','webview.platforms.qt']:
        args += ['--exclude-module', unused]
    if client:
        for module in ['core','server','tray','downloads','progressive','lan_discovery','compatibility']:
            args += ['--exclude-module', module]
    else:
        args += ['--paths', str(ROOT / 'server'), '--hidden-import', 'server', '--hidden-import', 'compatibility']
        for item in (ROOT / 'server').iterdir():
            if item.suffix in ('.html', '.css', '.js') or item.name in ('vendor', 'avatars'):
                args += ['--add-data', f'{item};server/{item.name}' if item.is_dir() else f'{item};server']
    subprocess.run([*args, str(HERE / ('client.py' if client else 'main.py'))], check=True)
    output = DEST / name
    shutil.copyfile(ROOT / 'LICENSE', output / 'LICENSE.txt')
    shutil.copyfile(ROOT / 'THIRD_PARTY_NOTICES.md', output / 'THIRD_PARTY_NOTICES.md')
    licenses = output / 'licenses'
    licenses.mkdir(exist_ok=True)
    for name in ['pywebview', 'pythonnet', 'clr_loader', 'cffi', 'bottle', 'proxy_tools', 'typing_extensions', 'pycparser', 'pyinstaller', 'setuptools']:
        dist = metadata.distribution(name)
        for file in dist.files or []:
            if 'license' in file.name.lower() or 'copying' in file.name.lower() or 'notice' in file.name.lower():
                path = Path(dist.locate_file(file))
                if path.is_file():
                    shutil.copyfile(path, licenses / (name + '-' + path.name))
    # Python runtime redistribution notices.
    for file in [Path(sys.base_prefix) / 'LICENSE.txt', ROOT / 'docs/licenses/Apache-2.0.txt']:
        if file.exists():
            shutil.copyfile(file, licenses / ('Python-LICENSE.txt' if 'Python' in str(file.parent) else file.name))
    for file in (ROOT / 'docs/licenses').glob('WebView2-*'):
        shutil.copyfile(file, licenses / file.name)
    print('Built:', output)

for kind in ("client", "server"):
    build(kind)
