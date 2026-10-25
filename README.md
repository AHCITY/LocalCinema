# LocalCinema

A lightweight home-network media server, browser interface, and native Android TV client. Your computer serves original media files directly; the website and TV app share profiles, metadata and playback progress.

![Android TV interface](docs/assets/android-ui-home.png)

*Actual API21 emulator capture with cached TMDB artwork. Movie artwork belongs to its respective rights holders; test playback uses synthetic clips.*

## Downloads

- [Windows/Python server ZIP](https://github.com/AHCITY/LocalCinema/releases/download/v1.2.0/LocalCinema-Server-v1.2.0.zip)
- [Android TV testing APK](https://github.com/AHCITY/LocalCinema/releases/download/v1.2.0/LocalCinema-TV-v1.2.0-debug.apk)
- [SHA-256 checksums](https://github.com/AHCITY/LocalCinema/releases/download/v1.2.0/SHA256SUMS.txt)

These downloads require repository access while the repository is private. The APK is a signed **debug/testing build**, not a Play Store release. Preserve the signing key privately to produce compatible updates.

## Features

- Recursive local media library, cached frame thumbnails, custom posters and optional TMDB metadata.
- Dark responsive website with locally bundled Video.js 10, Video.js 8 and native browser fallback.
- Native Java Android TV app: no WebView player, Google Play Services, runtime framework dependencies or bundled software decoders.
- PIN-protected profiles, isolated preferences, Continue Watching and shared resume positions.
- Featured title, All Movies, Movies/Series filters, search, genres, sorting, details, cast and external trailer links when metadata exists.
- D-pad navigation, custom TV keyboard, first-launch profile selection and dark settings menus.
- Native fullscreen, hardware-supported playback, volume, track selection where supported, Fit/Crop/Stretch and aspect-aware Auto.
- HTTP byte-range delivery with bounded memory; no automatic transcoding or quality reduction.
- Remembered server address and lightweight LAN discovery.

**Watch while downloading is experimental, enabled by default.** Verified-piece backend tests pass, but Android partial-file startup failed an emulator check. This release does not promise reliable progressive playback. FDM/unknown downloaders without trustworthy availability information are blocked until complete. See [download support](docs/PROGRESSIVE.md).

## Run the server

Requires **Python 3.10+** (tested with 3.12). No third-party Python packages are required. Install FFmpeg separately and put `ffmpeg`/`ffprobe` on PATH for generated thumbnails and media probing. Without FFmpeg, supplied artwork still works.

1. Extract the server ZIP into its own folder, or clone this repository and open `server/`.
2. Copy `.env.example` to `.env` and optionally set `MEDIA_DIR` to your existing media folder. Otherwise the server scans its own folder recursively.
3. Add your own TMDB API key/token if wanted; keep `.env` private.
4. On Windows, double-click `start.bat`. Alternatively:

```sh
cd server
python server.py --media /path/to/media
```

Open `http://localhost:8000` on the computer, or the **LAN URL printed by the server** on another device. Create the first profile and PIN through the website. Keep the computer awake and the server running.

Profiles, metadata, server identity and cached artwork live in `.media_server_data/`. Back up this folder and `.env` before moving/upgrading. `LOCALCINEMA_HOME` can retain an existing data/config directory when source code is stored elsewhere. Keep `MEDIA_DIR` stable to preserve relative-path media identifiers.

Use a trusted home network. HTTP is not encrypted; profile PINs are household separation, not internet-grade access control. Do not port-forward this server. Firewall/private-network access and router settings are user-managed.

## Android TV

Transfer the APK by USB or another trusted method and install it using the device's existing package installer. Open LocalCinema, let it discover the PC, or enter the server URL manually. Choose a profile and enter its PIN.

- Android 5.0/API 21 is the primary test target; minimum declared SDK is 14, target SDK 28.
- API 14/19/23 have not all received runtime testing. Vendor firmware and codecs differ.
- No ABI-specific libraries: the APK uses the device's framework decoder.
- Standard and TV launchers are supported; touchscreen/Leanback are not required.
- The application is a landscape TV interface, not a phone-optimized Android UI. Use the responsive website on phones.

D-pad/OK navigates, Back exits the current screen, and media keys control playback. Left/Right on the timeline starts at one second and accelerates while held; the dedicated skip buttons remain ten seconds. Native old-Android seeking is keyframe-based and may not be frame-exact.

See [Android build and usage](android/README.md), [verification](docs/VERIFICATION.md) and [release notes](CHANGELOG.md).

## Troubleshooting

- **Cannot connect:** check the PC server, shared network and printed LAN address. Guest Wi-Fi may isolate clients. Discovery uses UDP 8001; playback normally uses TCP 8000. Manual entry remains available.
- **PC IP changes:** reserve the PC's address through your router's DHCP reservation feature. A local hostname is another option if your router resolves it. Binding `0.0.0.0` does not assign a permanent IP.
- **Missing thumbnails:** install FFmpeg, rescan and allow the bounded background thumbnail jobs to finish. Existing poster metadata is optional.
- **Unsupported file:** try MP4 with H.264 video/AAC audio. Server optimization cannot add a missing hardware codec. MP4 metadata placement also affects native HTTP startup.
- **Update rejected:** Android updates require the same package/signing key. Do not uninstall a working app merely to bypass a signing mismatch without backing up any needed local settings.

## Development

```sh
cd server
python -m unittest discover -s tests -v
```

Some tests require FFmpeg. Android instrumentation runs only against an isolated synthetic QA server and an explicitly selected emulator. See [testing](docs/VERIFICATION.md).

```text
server/    Python backend, website, local player assets and tests
android/   Native Java application, build scripts and instrumentation
 docs/     Architecture, compatibility, screenshots and download notes
```

Personal media, configuration, profiles, caches, signing keys and unrelated games are excluded. Release binaries are distributed as release assets, not committed to source history.

## License and credits

Original LocalCinema code is [MIT](LICENSE), copyright 2026 AHCITY. Third-party code and graphics retain their own licenses; see [notices](THIRD_PARTY_NOTICES.md). MIT requires preservation of its copyright/license notice, not exclusive attribution or prevention of forks.

This product uses the TMDB API but is not endorsed or certified by TMDB. Movie artwork remains subject to its owners' rights. Documentation screenshots use synthetic QA media and test profiles.
