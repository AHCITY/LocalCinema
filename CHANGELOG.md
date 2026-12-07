# Changes

## 1.5.5

- Pan zoomed photos with a pointer or a TV remote. The viewer keeps the image frame fixed, hides the background scrollbar, and handles Close during its opening animation.
- Refined viewer Settings, Android TV controls and the Windows tray menu. Personal Media displays 144 items per desktop batch with lazy thumbnails.
- Add and remove Main Library folders across drives. Personal Media supports linked folders for an individual profile or All profiles, including future profiles.
- Strengthened PIN throttling, first-run setup concurrency and desktop native bridge origin checks. Improved server settings, diagnostics and folder status handling.

## 1.5.4

- Added wheel, button and remote-key zoom, panning and a fullscreen photo viewer with a toolbar that stays out of the way.
- Gallery previews preserve their aspect ratio. The server caches display-sized copies of large photos and supplies the original for deep browser zoom or download.
- Added viewer settings for playback presentation and reduced-effects preferences. Windows Server setup can install FFmpeg through WinGet and use it automatically.
- Windows, Ubuntu and Android clients can detect a server that starts while their discovery screen is open. Media downloads use bounded streaming buffers.
- A single signed Android package serves phones and TV with the existing application identity and an updated target SDK.

## 1.5.3

- Warm the visible Personal Media thumbnails first and start loading the selected original as soon as the viewer opens.

- Personal Media uses bounded thumbnail images and updates visible cards without rebuilding the gallery. Thumbnails fit their cards without cropping.
- PhotoSwipe fits the full photo inside the viewer. Adjacent slides use small previews, and held arrow keys accelerate through the gallery.
- When FFmpeg cannot produce a video preview, LocalCinema can use the Windows Shell thumbnail provider or Linux thumbnail cache and compatible installed thumbnailers.

## 1.5.2

- Restored the original Video.js error dialog with Retry and Back to library.
- Added a full-window PhotoSwipe viewer with fullscreen and adjacent-photo loading.
- Personal Media reuses matching artwork and reads supported photos without FFmpeg. Video previews prefer embedded artwork when FFmpeg is available.
- Desktop update checks retry on request, and the viewer shows update availability in the library. Direct installation requires repository access and a trusted Windows publisher certificate.
- Android TV has a compact exit prompt, Advanced Effects, four-digit PIN auto-submit and a larger debug pointer with edge scrolling.

## 1.5.1

- Personal Media supports flattened browsing and separate photo and video filters. The context menu opens beside the selected card.
- The server indexes linked folders in batches and streams from the original locations. The desktop viewer links to the server's folder manager and labels remote folder imports as copies.
- The browser keeps imports running during in-app navigation, refreshes visible library data in the background and uses one recoverable playback error. Mobile playback has a timed rotation hint and an orientation control where supported.
- LocalCinema Server saves ordinary settings automatically. Server renaming still asks for confirmation.
- Restored the earlier red launcher artwork. The cinema-ticket design remains under `desktop/assets/cinema-ticket`.
- Android and Android TV support signed update feeds, verified APK reuse and the Android confirmation interface. Deployment needs a trusted update channel. See [Android release distribution](docs/android-update-channel.md).

## 1.5.0

- Personal Media has an in-page gallery with folder navigation, search, import progress, context actions, duplicate detection, thumbnails and duration badges. The original files are preserved during import.
- Personal videos use the Main Library player. Personal Media saves playback position and offers optional five-second autoplay within the current folder. The photo viewer has previous and next controls.
- Use LocalCinema Server to link a folder on the host without copying it. The browser and Android can import folders from the viewing device where the file picker supports it.
- Added named server discovery, server-side media ordering and a diagnostic viewer. Server shutdown leaves the separate desktop viewer running.
- Windows uses a single App + Server, App only or Server only installer. The new cinema-ticket icon ships with Windows, Android, Android TV, Linux and the web.
- Desktop update checks use GitHub Releases. For the current private repository and unsigned installer, downloads and installation require going through the official release page. In-app installation requires a signed installer and a pinned publisher certificate.

## 1.4.1 — 2026-12-03

- Fixed manual connection and discovery in the Windows viewer. The packaged viewer now checks local HTTP servers without starting TLS and includes the runtime's certificate data for HTTPS.
- Added a same-computer discovery probe, let manual connections proceed while discovery runs, and kept a working connection open when the preference file cannot be written.
- Android uses direct LAN connections and checks the server readiness response. The APK keeps the original minimum Android version and signing certificate.
- Refreshed the Windows tray menu and the red launcher artwork across Windows, Ubuntu, Android, Android TV and the web.

## 1.4.0 — 2026-12-03

- Added Personal Media to the website, desktop viewer and Android TV. It keeps uploaded photos and videos separate from movies and series and uses the same PIN profile across devices.
- Uploads show progress, cancellation and per-file results. The server streams uploads to disk and publishes each original only after it has finished writing.
- Added browser photo and video previews, native TV previews, and an option to save original files from the website. Playback and photo decoding follow the formats supported by each device.
- Fixed a desktop startup path where the backend could wait on a library scan or network diagnostics. The owned backend now reports readiness directly, so a failed manager HTTP probe can no longer stop a running server. Startup failures surface with a link to local diagnostics.

## 1.3.0 — 2026-12-02 (local UI update)

- TV now shows more of the home library below the featured title and restores focus when returning from details or playback.
- TV playback controls have explicit D-pad focus paths, a clearer timeline and dedicated remote shortcuts when controls are hidden.
- The web and desktop library retains its dark red theme, adds film and series filters and opens large catalogs in batches of 72.
- Artwork completion updates images in place and reads completed thumbnail jobs from the server catalog. Manual rescans still check the media folders.
- The desktop connection screen shows the last server, discovery results and connection errors together.

## 1.3.0 — 2026-10-27 (desktop preview)

- Added Windows desktop client and server manager using shared WebView2 UI.
- Added Ubuntu desktop packages using GTK/WebKit and the same Python backend.
- Added App/Server/Both installation choices, runtime detection and signed Microsoft prerequisite installers.
- Added LAN discovery, remembered server identities and manual connection fallback.
- Added folder, port, TMDB and thumbnail-tool settings; graceful shutdown affects only an owned server process.
- Native host follows HTML player fullscreen without recreating playback.
- Separate client/server executables and installers; viewer bundles exclude backend/admin code.
- Simplified server pages, editable live TMDB keys with validation, default folders and manual artwork paths.
- Windows native tray/single instance; Ubuntu Ayatana tray when supported, with a safe non-tray close fallback.
- Fixed stale internal setup ports, persistent player fallback and resume reset while recovering the primary player.
- Desktop surface double-click fullscreen preserves touch gestures and existing player controls.
- Optional, explicitly confirmed compatibility copies via user-installed FFmpeg; completed copies share existing range delivery and history IDs.
- Existing website, APK, profile data and streaming architecture retained.
- README shortened; detailed build and compatibility notes moved to desktop documentation.

## 1.2.0 — 2026-10-25 (testing release)



- Full-width 16:9 native featured artwork; All Movies replaces the duplicate recent homepage row.

- Dark native settings dialogs; startup artwork loads before first draw instead of initiating requests during drawing.

- Circular timeline thumb and throttled progressive remote seeking.

- Aspect-aware Auto fit, with a 6% crop budget; manual modes retained.

- Broader custom keyboard punctuation and IME suppression.

- Read-only verified-piece download integration and bounded streaming tests. Experimental playback is enabled by default by request; native partial startup remains unverified.

- Organized server/Android source, MIT author attribution, separate server/APK packages and third-party notices.



Known limits: physical TV playback is not certified by emulator tests; native decoding depends on firmware. FDM/unknown incomplete files without a block map cannot be safely streamed. Android partial-file startup needs further work.

