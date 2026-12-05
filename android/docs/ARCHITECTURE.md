# Native client architecture and research

## Decision

Use Java, framework Android Views, MediaPlayer and SurfaceView. The existing Python HTTP server remains the source of library metadata, profiles and playback state. Existing browser players and pages are untouched.

| Option | Decision |
|---|---|
| Native Views + native playback | Selected: old-platform APIs, no runtime library dependencies, direct D-pad focus and fullscreen control |
| Simplified WebView wrapper | Rejected for playback: old vendor WebViews can retain the browser limitations this app is meant to avoid |
| Modern Media3 / Compose client | Not selected: current versions target newer Android; unnecessary dependencies for single-file LAN playback |
| Legacy ExoPlayer 2.19.1 | Its source declares minSdk 16, but the project is deprecated. It would not cover API 14 and adds an unmaintained dependency. Keep as a future measured alternative if native playback fails on real files |

No source was copied from streaming-client repositories. Android samples and Jellyfin were consulted for architecture and focus patterns. Jellyfin's current Android TV dependency manifest requires API 23, so adopting it directly would miss the primary device. Assets reuse the project's existing CC BY 4.0 Twemoji collection, bundled as small PNGs.

## Discovery

Android NSD is available from API 16, but vendor implementations and multicast filtering vary. Adding a full mDNS stack to both endpoints is unnecessary for this small server. The app first verifies the remembered URL using `/api/health`. If it fails, it sends three small `LOCALCINEMA_DISCOVER_V1 <nonce>` UDP probes to local broadcast addresses on port 8001 and validates unicast replies with an HTTP health request. No subnet scan is performed by the app. Discovery runs only during connection/reconnection; foreground offline retries back off to 60 seconds.

The responder accepts a fixed protocol, private/loopback clients only, a bounded packet size, a nonce and per-address rate limiting. No library titles, profiles or credentials appear in discovery responses. The stable `server-id` lives with the existing server data and survives moving the project folder. A stored cookie is restored only after the same server identity is verified. Multiple discovered servers require selection. Broadcast isolation/firewalls can still prevent discovery: use manual entry plus a router DHCP reservation in that case. No automatic firewall/router changes.

## Profile and media contracts

- `/api/profiles`, `/api/profile/login|setup|create|logout` retain their existing contracts.
- Every authenticated call captures an immutable server URL/identity, cookie and profile owner.
- Personal writes include `X-Profile-ID`. Profile switches increment a generation counter and clear in-memory personal state. Late callbacks are ignored.
- `/api/preferences` remains the shared progress/recent/durations/settings store. Playback saves every 12 seconds and on pause/exit/completion; completion clears resume exactly like the website.
- A small app-private outbox coalesces unsent changes by **server identity + profile ID + video ID**. It is flushed only with that owner's session. It is not an independent history database.
- MediaPlayer reads `/media/<id>` with the profile cookie and uses the existing byte-range stream. No transcoding, media proxy, CDN, analytics or video preview tasks are added.
- Metadata matching and poster uploads are explicit user actions. TMDB credentials remain on the PC.

## Native UI scope

Home feature panel, Movies, Series, Continue Watching, Recently Watched, search by title/genre/folder, genre filtering, sorting/rating ranking, detail synopsis/cast/director/certification, external trailer/IMDb links, PIN profiles/create/avatar selection, rescan, metadata matching, custom poster selection/reset and playback preferences are connected to existing APIs. The backend has no episode database, user favorites or account administration API; those features are not invented. Trailer links require a compatible installed external app and internet. Custom poster picking requires an Android document/file picker.

## Player behavior

One SurfaceView and one MediaPlayer per playback Activity. Engine operations run on a dedicated HandlerThread. Fullscreen is an Activity window state, not a browser request. Preparing, seeking, pausing, completion, audio focus and cleanup follow MediaPlayer's documented state machine. No player is recreated merely to change picture mode. Surface loss/backgrounding releases the decoder and saves position; returning reopens at that position. Auto and Fit preserve the entire picture; Crop sizes the centered SurfaceView with the larger viewport/source scale and lets the fullscreen window clip excess pixels; Stretch uses viewport dimensions and explicitly allows distortion. This avoids old renderers that ignore MediaPlayer's native crop flag. Letterboxing in Fit is correct when aspect ratios differ, and encoded black borders remain part of the source image.

Audio and timed-text selection are exposed when the framework reports compatible tracks. Image subtitles, ASS styling, DRM, arbitrary container support and undocumented vendor media extensions are not promised. No quality changes are made silently.

## Personal Media

The native gallery requests the signed-in profile's catalog, preserving folder paths and saved ordering. The existing bounded image cache loads versioned server-generated thumbnails, with a separate cache key for each profile. The photo viewer decodes one sampled image at a time. Personal videos use the same native MediaPlayer as movies. The queue captures the visible video order in the current folder. Leaving playback, changing profiles or navigating the Up next controls clears the countdown. The server stores the profile's autoplay preference and personal video position.

Import Media lets a client upload selected files. Select Folder grants read access to one Android document tree on API 21 or newer. The client retains permission when the provider permits it and uses it for explicit reimports. It streams copies to the server and retains the folder hierarchy. To index originals already stored on the server, add the folder through LocalCinema Server. Android devices without a folder picker can use individual imports or import the folder from a browser. [Android Storage Access Framework](https://developer.android.com/training/data-storage/shared/documents-files)

For emulator QA, set `LC_QA_ANDROID_PERSONAL=1` and `LC_QA_INSTANCE=android-personal` when launching `server/tests/run_ui_server.py` with FFmpeg on PATH. Install the app and the instrumentation APK only on the emulator. Add `-e playback true` to run playback and autoplay alongside the default picker and import coverage.

```sh
adb -s emulator-5556 shell am instrument -w -e playback true -e server http://10.0.2.2:8766 tv.localcinema.tests/tv.localcinema.tests.PersonalTests
```

## Sources consulted

- [Android TV setup and launcher declarations](https://developer.android.com/training/tv/get-started/create)
- [TV navigation and focus principles](https://developer.android.com/training/tv/get-started/navigation)
- [MediaPlayer state machine, track selection and scaling](https://developer.android.com/reference/android/media/MediaPlayer)
- [SurfaceView lifecycle](https://developer.android.com/reference/android/view/SurfaceView)
- [Immersive fullscreen](https://developer.android.com/develop/ui/views/layout/immersive)
- [Android media format support](https://developer.android.com/media/platform/supported-formats)
- [NsdManager / API 16](https://developer.android.com/reference/android/net/nsd/NsdManager)
- [Official Android TV samples](https://github.com/android/tv-samples)
- [ExoPlayer deprecation](https://github.com/google/ExoPlayer) and [2.19.1 minimum SDK](https://github.com/google/ExoPlayer/blob/r2.19.1/constants.gradle)
- [Media3 device requirements](https://developer.android.com/media/media3/exoplayer/supported-devices)
- [Jellyfin Android TV dependency/API requirements](https://github.com/jellyfin/jellyfin-androidtv/blob/master/gradle/libs.versions.toml)
- [HTTP Range requests](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests)


## Version 1.1 UI and launch behavior

New Activity creation clears the unlocked profile before server connection. A singleTask launcher Activity handles fresh launcher intents by clearing personal UI state and showing the PIN-protected picker. Normal Back from playback retains the browsing Activity and active profile. Playback history stays in the shared server and is not erased by relocking. Featured art uses a full-width matching 16:9 frame; icon buttons are local Canvas drawings without an icon framework. A dedicated numeric PIN dialog avoids opening avatar/profile editing during sign-in.
