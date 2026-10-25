# Verification — v1.2.0

- Python 3.12: **20 tests passed**, including profiles, discovery/startup, thumbnail cache, ranges and synthetic partial files.
- Android API21 emulator: **67 core checks passed** (three-profile isolation, resume, volume, fullscreen modes, remote input and cleanup).
- Native UI: **17 checks passed**, including cold thumbnails, profile locking, banner proportions, settings and timeline control.
- Geometry: **500 cases passed**, plus Auto threshold and held-key acceleration/deduplication checks.
- Signed debug APK builds and installs; v1/v2/v3 signatures verified. API16 track/scaling references are guarded. API14/19/23 runtime behavior is not certified.
- Legacy website lifecycle checks passed: standard/prefixed/native/absent/rejected fullscreen paths, source/time retention and exit cleanup. Both JavaScript files pass syntax checks.
- Chromium QA login, library and options menu were exercised. Full mobile/fullscreen/browser-progressive regression coverage remains incomplete.
- Partial backend: verified holes, growing files, paused/resumed writer, three concurrent clients, 206/416/503, missing metadata, temporary rename and qBittorrent offset mapping passed.
- **Partial native startup FAILED** its bounded API21 emulator check. Browser/client recovery is not certified. The owner reports success on their setup; experimental playback remains enabled by request.
- Physical TV: v1.2 installation succeeded with explicit permission. No new playback test or TV setting change was performed during installation.

Real qBittorrent/FDM configurations were not connected. Backend tests use fake verified-piece providers and synthetic FFmpeg clips. Long playback, unsupported codecs and vendor-specific behavior need real-device testing.

## Reproduce

From server/: `python -m unittest discover -s tests -v`. Some tests require FFmpeg.

`python tests/run_ui_server.py` starts localhost:8766 with synthetic media and three PIN1234 test profiles. Build instrumentation using android/tools/build_tests.py, explicitly select an emulator, and run SmokeTests with `-e server http://10.0.2.2:8766`. Never install instrumentation on a physical TV.

PartialTests uses the optional localhost:8767 fixture (`LC_QA_PORT=8767`, `LC_QA_PARTIAL=1`) and retains the currently failing regression case.

Screenshots under docs/assets are real emulator captures of QA profiles. The featured screenshot uses cached TMDB artwork at the owner’s request; playback fixtures are synthetic. A later showcase capture reached the banner successfully but then encountered the known incomplete-file preparation failure. They do not imply phone APK support; use the responsive website on phones.
