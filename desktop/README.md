# Desktop apps

**LocalCinema** is the viewer. **LocalCinema Server** manages and shares media.
They have separate entry points, launchers and packages. Installing the viewer
alone does not install the Python media backend or server settings.

## Install

- **Windows 10 1809+ / Windows 11, x64:** open the LocalCinema Setup EXE and
  select App + Server, App only or Server only. Python is bundled. Setup
  checks .NET Framework 4.8+ and WebView2 and uses signed Microsoft installers
  only when missing. Server setup can also install FFmpeg silently through
  WinGet when it is available. Internet may be needed and .NET can request
  elevation or a restart.
- **Ubuntu 22.04 / 24.04 desktop:** extract the Ubuntu bundle and run
  `sh install.sh`. Choose App, Server or Both. `apt` handles Python, GTK3,
  WebKitGTK 4.1, GStreamer and the server's Ayatana tray integration. No global
  pip installation or bundled Chromium is required. FFmpeg is optional.
- **macOS and other Linux distributions:** the standalone Python server runs
  from the web-server ZIP with Python 3.10 or later. Open the printed address
  in a browser to view the library. The packaged desktop apps target Windows
  and Ubuntu. macOS hosting requires a separate runtime check before release.

The Windows viewer and server manager use Microsoft's shared WebView2 Evergreen
Runtime. It receives Chromium security updates through Microsoft Edge Update,
and Setup checks for it before installation. Ubuntu's GTK shell uses WebKitGTK
from the distribution. The standalone server needs Python and no desktop web
engine, so changing the viewer's rendering engine does not change where the
backend can run. [WebView2 distribution](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) · [pywebview installation](https://pywebview.flowrl.com/guide/installation)

On the media computer, open **LocalCinema Server**, choose a media folder and
Start. New installations create `Library/Movies`, `TV Shows`, `Posters` and
`Thumbnails` under the app's writable data folder. Custom media stays in place.
Artwork in Posters/Thumbnails mirrors the video's relative path, for example
`Movies/Film.mp4` uses `Posters/Movies/Film.jpg`. Same-name images beside the
video also work. JPG, PNG and WebP are supported.

Under **Library**, stop sharing to add or remove additional movie and TV
folders. Under **Manage media**, link Personal Media folders to one viewing
profile or choose **All profiles** to share the linked originals with every
profile, including profiles created later. Uploaded files keep their profile.

For an existing server, select its original folder containing `.env` and
`.media_server_data` under **Advanced library options > Profiles & saved artwork**.
Keep the media root unchanged to retain video IDs. Stop the old server first,
or connect the viewer directly to it. Installation does not migrate/delete data.
The combined Windows installer preserves its selected components on upgrade.
It detects legacy App-only and Server-only installations and uses them to
choose the default selection. Legacy standalone programs remain registered
for rollback. Uninstall their individual entries separately if you no longer
need them. To change an existing combined install to fewer components, exit
and uninstall the program first, then run Setup with the desired selection.

Open **LocalCinema** on a viewing computer. It discovers or remembers the LAN
server; manual IP/hostname entry is available. Use **Change server** or
**Ctrl+Shift+S** to choose another server. The viewer has no server-management API.
The existing backend remains intended for trusted home networks.

On Windows, close hides the server to its tray; **Exit** stops owned processes.
On Ubuntu, background operation requires an active StatusNotifier/AppIndicator
host. Without one, closing asks to stop the server; minimize to keep sharing.
A second server-manager launch restores its existing instance. The viewer
continues running independently. **Settings > Startup** can start sharing at
sign-in through a per-user startup entry. No firewall rule or router setting is installed.

Settings and logs: `%LOCALAPPDATA%/LocalCinema` on Windows,
`~/.local/share/LocalCinema` on Ubuntu. Uninstall preserves personal data.
Use Windows Apps settings or `sudo apt remove localcinema-client localcinema-server`
to uninstall. Exit the tray app before upgrading or uninstalling it.

## Playback and optional compatibility

**Personal Media** uses the same web player and the same profile session as
the Main Library. Import copies originals into the active profile. In LocalCinema
Server, link a folder against the relevant profile to index its files in place.
Removing the link leaves the folder and files on disk. LocalCinema detects
FFmpeg and FFprobe automatically. Use Advanced library options to select a
custom tools folder, if needed.

## Desktop updates

The viewer and server check for stable releases on GitHub and keep working if
the check fails. This repository is private and the app ships without an
embedded GitHub token. Use **Open releases** and sign in with an account that
already has access. Linux uses its distribution package installer.

Builds can enable verified Windows installer downloads by bundling
`desktop/build/update-publisher.sha256` with the SHA-256 digest of the
publisher's Authenticode certificate. The publisher must sign installers before
upload. The viewer validates the GitHub asset size and SHA-256 hash and checks
the pinned certificate and Windows' Authenticode trust before launch. The same
check runs again immediately before installation. Keep the certificate private
key outside the repository and build output.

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
For a private repository, administrators can provide a read-only GitHub Contents token through the `LOCALCINEMA_RELEASE_TOKEN` environment variable. Direct Windows installation also requires the existing publisher certificate pin and a valid Authenticode signature. Otherwise the updater offers the official sign-in and manual download page.
