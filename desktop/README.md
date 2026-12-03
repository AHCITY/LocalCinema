# Desktop apps

**LocalCinema** is the viewer. **LocalCinema Server** manages and shares media.
They have separate entry points, launchers and packages. Installing the viewer
alone does not install the Python media backend or server settings.

## Install

- **Windows 10 1809+ / Windows 11, x64:** choose the Client or Server Setup EXE.
  The combined Setup also offers App, Server or Both. Python is bundled. Setup
  checks .NET Framework 4.8+ and WebView2 and uses signed Microsoft installers
  only when missing. Internet may be needed; .NET can request elevation/restart.
- **Ubuntu 22.04 / 24.04 desktop:** extract the Ubuntu bundle and run
  `sh install.sh`. Choose App, Server or Both. `apt` handles Python, GTK3,
  WebKitGTK 4.1, GStreamer and the server's Ayatana tray integration. No global
  pip installation or bundled Chromium is required. FFmpeg is optional.

On the media computer, open **LocalCinema Server**, choose a media folder and
Start. New installations create `Library/Movies`, `TV Shows`, `Posters` and
`Thumbnails` under the app's writable data folder. Custom media stays in place.
Artwork in Posters/Thumbnails mirrors the video's relative path, for example
`Movies/Film.mp4` uses `Posters/Movies/Film.jpg`. Same-name images beside the
video also work. JPG, PNG and WebP are supported.

For an existing server, select its original folder containing `.env` and
`.media_server_data` under **Advanced library options > Profiles & saved artwork**.
Keep the media root unchanged to retain video IDs. Stop the old server first,
or connect the viewer directly to it. Installation does not migrate/delete data.

Open **LocalCinema** on a viewing computer. It discovers or remembers the LAN
server; manual IP/hostname entry is available. Use **Change server** or
**Ctrl+Shift+S** to choose another server. The viewer has no server-management API.
The existing backend remains intended for trusted home networks.

On Windows, close hides the server to its tray; **Exit** stops owned processes.
On Ubuntu, background operation requires an active StatusNotifier/AppIndicator
host. Without one, closing asks to stop the server; minimize to keep sharing.
A second server-manager launch restores its existing instance. The viewer closes
normally. No OS startup service, firewall rule or router setting is installed.

Settings and logs: `%LOCALAPPDATA%/LocalCinema` on Windows,
`~/.local/share/LocalCinema` on Ubuntu. Uninstall preserves personal data.
Use Windows Apps settings or `sudo apt remove localcinema-client localcinema-server`
to uninstall. Exit the tray app before upgrading or uninstalling it.

## Playback and optional compatibility

Direct playback preserves the source. Desktop mouse double-click toggles
fullscreen across the video surface; touch gestures and the Android APK are
unchanged. A temporary player load failure retries the primary player on the
next movie. Browser console `localCinemaPlayerStatus()` reports the selected
engine and the last twelve initialization diagnostics, without media names or keys.

**Library > Optional video compatibility** can prepare a separate MP4 copy of a
fully downloaded file after explicit confirmation. Configure FFmpeg/ffprobe in
Advanced library options if they are not on PATH. H.264/yuv420p video and AAC audio
are copied when suitable; other streams may be converted. Text subtitles and audio
tracks are mapped where possible; image subtitles/attachments are omitted. Browser
track selection remains engine-dependent. Conversion can cost time, disk space and
quality. It is never automatic or real-time. A failed direct playback offers
**Use compatible copy** only when a current, completed copy exists. Seeking and
profile progress retain the original video's ID. Changing the source invalidates
the prepared copy. No claim of universal MKV or codec support is made.

Python-server users can run `python compatibility.py --media ROOT --file FILE
--home SERVER_HOME --accept-quality-change` from the server package. Add
`--tools FFMPEG_FOLDER` if needed. Choose complete files; an unknown downloader's
preallocation cannot always be detected. See [compatibility notes](../docs/AUDIT.md).

## Build

Windows, Python 3.12:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r desktop\requirements-build.txt
.venv\Scripts\python desktop\fetch_prerequisites.py
.venv\Scripts\python desktop\build_windows.py
iscc /DBuildKind=client desktop\windows\setup.iss
iscc /DBuildKind=server desktop\windows\setup.iss
iscc desktop\windows\setup.iss
.venv\Scripts\python desktop\build_ubuntu.py
```

Install [Inno Setup 6.7.3+](https://jrsoftware.org/isdl.php) separately. Outputs:
`desktop/dist/windows/LocalCinema/LocalCinema.exe`,
`desktop/dist/windows/LocalCinema.Server/LocalCinema.Server.exe` and the three
Setup EXEs in `desktop/dist/windows/`. Keep each EXE with its `_internal` folder;
use Setup when distributing. Ubuntu outputs are in `desktop/dist/ubuntu/`.

Ubuntu development: install the dependencies in `build_ubuntu.py`, create a venv
with `--system-site-packages`, install `pywebview==6.2.1`, then run
`python desktop/client.py` or `python desktop/main.py`. Source-only DEBs can be
assembled on Windows; this alone is not Linux runtime verification.

## Verification and runtime references

[Actual results and remaining limits](../docs/AUDIT.md).
Run `python -m unittest discover -s desktop/tests -v`; native checks are
`desktop/tests/smoke_webview.py`, `server_native_smoke.py` (Windows) and
`client_smoke.py` (requires the isolated QA server).

- [pywebview installation](https://pywebview.flowrl.com/guide/installation)
- [WebView2 distribution](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)
- [Native fullscreen event](https://learn.microsoft.com/en-us/dotnet/api/microsoft.web.webview2.core.corewebview2.containsfullscreenelementchanged)
- [Video.js gestures](https://videojs.org/docs/framework/html/reference/components/gesture)
- [Ayatana indicators](https://github.com/AyatanaIndicators/libayatana-appindicator)
- [FFmpeg options](https://ffmpeg.org/ffmpeg.html)

Official repair installers: [WebView2](https://go.microsoft.com/fwlink/p/?LinkId=2124703),
[.NET Framework 4.8](https://go.microsoft.com/fwlink/?LinkId=2085155).
Required VC runtime DLLs are included; no extra VC/DirectX installer is needed.
LocalCinema binaries are unsigned and may trigger SmartScreen. Missing-prerequisite
installation and playback on every clean Windows image are not certified.
