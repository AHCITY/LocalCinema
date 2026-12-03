# LocalCinema audit

## Original build and GitHub history

The December 2, 2026 backup contains the original Git checkout, the unpublished desktop preview source, the existing installers, the Android APKs and the launchers. The workspace stores the archive under `.localcinema-backup`. GitHub `main` and `v1.2.0` both pointed to `93aa5a3` at the time of review. The local desktop preview sat on top of that commit as working-tree changes. [GitHub commit](https://github.com/AHCITY/LocalCinema/commit/93aa5a35f5f19aa19d0309c7108c85649b8efd6d)

## Android TV

The featured artwork used most of a TV screen. Returning to a Continue Watching card could lose its focus when the shelf was rebuilt. Some player keys also behaved differently on the press and release that first revealed the controls.

The shorter featured banner leaves room for the library. Primary actions keep the original red and remote focus has a bright white outline. The player defines a direction between the title, timeline and button row. It consumes both halves of a remote reveal key and keeps the controls visible during touch exploration. Artwork views consult the catalog only when its version changes. The app still uses native Java Views and MediaPlayer, with Android 5.0 as the primary runtime target. [TV focus](https://developer.android.com/design/ui/tv/guides/styles/focus-system) · [TV playback controls](https://developer.android.com/training/tv/playback/controls)

## Web and desktop viewer

The library used to build every card on the first render and query the grid separately for each poster. An artwork refresh reconstructed cards and could move keyboard focus. The revised library keeps the original dark red styling, starts at 72 cards, appends more on demand and applies artwork updates to existing cards. Search and filters apply to the whole catalog. The browser uses a native profile dialog, keyboard-operable artwork selection and focus restoration after playback. The desktop viewer uses the same library and playback UI. [Browser layout costs](https://web.dev/articles/avoid-large-complex-layouts-and-layout-thrashing) · [Modal focus guidance](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/)

## Desktop server and LAN backend

The desktop viewer now shows its last connection, network discovery and manual entry on one screen. The server manager exposes the active page and running state to assistive technology and keeps its existing folder, connection and diagnostics actions.

The Python server keeps a catalog snapshot for thumbnail polling. Server startup and explicit rescans walk the media folders. Streams use HTTP byte ranges and compatible copies remain opt-in. PIN sessions scope profiles and playback progress on a trusted LAN. The application uses plain LAN HTTP.

## Verification

- The Android 5.0 emulator passed 67 core checks for profiles, resume, remote transport and decoder cleanup. The final UI suite passed 24 checks covering D-pad focus, auto-hide, single-press pause, settings and artwork. The signed APK is 95,430 bytes, the same size as the original testing APK.
- The server passed all 23 Python tests with FFmpeg available, including ranges, compatible copies, thumbnail refresh and isolated profiles.
- The browser showed a 163-title catalog with 72 cards at first and 144 after Show more. Search, focus return, primary player playback, native fallback and legacy fullscreen checks passed.
- The Windows viewer and manager passed their native smoke tests. The frozen server served the library and byte ranges, and the viewer package contained no backend modules.
- The standalone web ZIP passed integrity and source-content checks. The Ubuntu bundle contained its installer and all three expected Debian package payloads.

## Remaining checks

- Confirm playback, remote behavior and long sessions on the intended TV firmware during a future physical-device session.
- Run the desktop builds on Ubuntu 22.04 and 24.04 using the repository's GTK/WebKitGTK workflow.
- Native startup while a video is still downloading remains an existing limitation. Backend verified-piece tests use synthetic fixtures. [Progressive playback notes](PROGRESSIVE.md)
