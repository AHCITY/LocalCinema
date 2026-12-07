# LocalCinema

Your home media library on Windows, Ubuntu, Android TV and the web. The Python
server streams original files across your LAN; every client shares the same
profiles, artwork and playback progress.

![LocalCinema on Android TV](docs/assets/android-ui-home.png)

## Builds

The [v1.5.5 release](https://github.com/AHCITY/LocalCinema/releases/tag/v1.5.5)
contains the consolidated Windows installer, the Ubuntu installer bundle, the Android and Android TV APK
and the standalone web server ZIP. On the development PC the same files are in
**LocalCinema Setup** at the top of the workspace.

GitHub's [v1.2.0 testing tag](https://github.com/AHCITY/LocalCinema/tree/v1.2.0) marks the previous build.
The repository is private and requires access. See the [1.5.1 verification report](docs/release-1.5.1-verification.md) and the [1.5.0 verification report](docs/release-1.5.0-verification.md).

| Scanned release | Windows installer | Android TV APK |
| --- | --- | --- |
| 1.5.0 | [VirusTotal, 0/69 detections](https://www.virustotal.com/gui/file/cd0a81ec15eeb6887fe4494070b4383e1a941d27354446842589f3da8f32f7ab) | [VirusTotal, 0/66 detections](https://www.virustotal.com/gui/file/c017054a0c46c8621924d37730d1857272fb9183d6978100f012642908cad0a0) |

## Get started

**On the media computer:** install **LocalCinema Server**, choose your media
folder, then Start. On Windows, it can keep running in the system tray. Use Exit to stop sharing.
For existing profiles, select the original folder containing `.env` and
`.media_server_data` as the profiles/artwork folder; keep the media root unchanged.

**On another computer:** install **LocalCinema App**. It discovers your LAN
server, remembers the connection, and also accepts a manual address. Windows
Setup offers App, Server or Both; Ubuntu's `sh install.sh` offers the same choices.

**On a phone or browser:** open the LAN URL shown by the server.
**On Android TV:** sideload the APK, open it and choose your server and profile.
Android 5.0 is the primary target; actual playback depends on the TV's firmware.

Windows Setup includes signed Microsoft prerequisite installers and skips
runtimes already installed. Missing runtimes need internet; .NET setup may need
administrator approval/restart. LocalCinema itself is unsigned. Ubuntu uses
system GTK/WebKit/GStreamer packages. See [desktop installation and builds](desktop/README.md).

## Features

- Responsive dark library with movies/series, search, featured titles and details.
- Cached thumbnails, optional TMDB posters, descriptions, cast and trailer links.
- PIN profiles, isolated preferences, Continue Watching and shared resume progress.
- Personal Media for photos and clips you upload from a browser, desktop viewer or Android device. Open the same profile on the TV to see the files.
- Browser/desktop Video.js controls with recoverable fallback; native Android playback.
- Separate desktop viewer/server apps, remembered LAN connections and background server operation.
- Optional, explicit FFmpeg compatibility copies; direct playback stays the default.
- Fit, Crop, Stretch and aspect-aware Auto; original-quality HTTP range streaming.
- TV remote navigation, accelerated seeking and a custom TV keyboard.

**Watch while downloading is experimental and enabled by default.** Trustworthy
verified-piece information is required; unknown/FDM incomplete files are blocked
until safe. Native Android partial-file startup remains unresolved.
[Supported scenarios and limitations](docs/PROGRESSIVE.md).

## Personal Media

Choose **Personal Media** on the website, desktop viewer or Android TV. Sign in
with the same PIN profile on each device. Use **Upload** or **Upload files** to
send photos or clips to the computer running LocalCinema Server. There is a
20 GB limit per file. The server keeps the original in the configured profiles
and artwork folder under `.media_server_data/personal-media`.

Upload accepts original file formats. Playback and photo previews depend on the
browser or TV's decoders. Use **Save original** on the website when a device
cannot open a file. If an Android TV has no file picker, upload from a phone or
computer and choose **Refresh** on the TV.

## Python server alternative

Requires Python 3.10+; no third-party Python packages. Extract the server ZIP,
copy `.env.example` to `.env` if needed, then run `start.bat` on Windows or:

```sh
python3 server.py --media /path/to/media
```

FFmpeg is optional for generated thumbnails. MP4 H.264/AAC is a practical playback
baseline; unsupported codecs are not silently transcoded. Use a trusted home
network without port forwarding. Reserve the PC's IP through your router for
stable bookmarks; firewall/router settings remain user-managed.

## Development and compatibility

[Desktop source/builds](desktop/README.md) · [Android source/builds](android/README.md)
· [Current audit and verification](docs/AUDIT.md) · [Other verification](docs/VERIFICATION.md)
· [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

`server/` contains the backend and website, `desktop/` the Windows/Ubuntu apps,
`android/` the TV app, and `docs/` supporting documentation. Personal media,
profiles, credentials and build intermediates are excluded from Git.

## License

Original code: [MIT](LICENSE), copyright 2026 AHCITY.
[Third-party notices](THIRD_PARTY_NOTICES.md) remain separate. This product uses
the TMDB API but is not endorsed or certified by TMDB. Movie artwork belongs to
its respective rights holders; the TV screenshot is an actual API21 emulator
capture with cached artwork and synthetic test media.
