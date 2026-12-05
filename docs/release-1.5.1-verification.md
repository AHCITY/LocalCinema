# LocalCinema 1.5.1 verification

| Environment | Result |
| --- | --- |
| Windows native manager | Server startup and shutdown, diagnostics, tray, ordering across restarts, live TMDB settings and independent viewer verified. |
| Frozen Windows applications | Verified expected runtime files, backend startup, catalog and profile endpoints, player assets and HTTP byte-range streaming. |
| Personal Media backend | Indexed 800 sparse fixture files totaling 10.9 GB of logical size in 2.47 seconds. Results appeared in batches of 128. No upload copies were written. Unlinking preserved originals. |
| Edge on loopback | Verified in-place navigation, streamed uploads, thumbnails, duplicate detection, nested folders, browsing modes, type filters, context rename, photo navigation, seeking, autoplay and 390 px layout. Verified the timed portrait hint, uninterrupted playback across viewport rotation, a single error dialog and recovery with Retry. |
| Android 5.0 x86 emulator | Upgraded the existing 1.5.0 installation using the same signing certificate. Verified picker, streaming upload, original filename and length, native playback, autoplay and D-pad cancellation. |
| Physical Amlogic SMART_TV, Android 5.1.1 | Installed version 1.5.1 via standard ADB and verified launch, active player and no LocalCinema fatal errors in the startup log. The TV reported 475 MiB of usable RAM. |
| Ubuntu | Built and inspected the bundle and its three packages. A Linux desktop session was unavailable. |
| Malware scanning | Microsoft Defender reported no threats for the Windows installer, APK, Ubuntu bundle and web ZIP. VirusTotal was skipped at the user's direction for 1.5.1. The historical [1.5.0 report](release-1.5.0-verification.md) remains available. |

The Android APK grew from 145,361 to 186,238 bytes. It keeps the same package and signing certificate and increments the version code from 7 to 8. Physical TV behavior depends on its firmware. Android 16, pre-Windows 10 desktop operation and Linux desktop integration were outside the verified environments.

The private repository still needs an authorized HTTPS update channel and a trusted metadata key before Android devices can discover releases. The full live update lifecycle remains unverified. See [Android release distribution](android-update-channel.md).
