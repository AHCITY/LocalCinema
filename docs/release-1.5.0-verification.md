# LocalCinema 1.5.0 verification

Development and validation used synthetic media, isolated profiles and test install locations. The physical TV was outside this update's test scope.

| Environment | Verified |
| --- | --- |
| Windows development PC, native WinForms and WebView2 | First-launch naming, diagnostics, server start and shutdown, tray lifecycle, independent viewer process and visual ordering controls. |
| Windows development PC, isolated installer identity | App + Server, App only and Server only install and uninstall. Repair restored a missing viewer binary. An upgrade from 1.4.1 preserved App-only selection and data outside the installation. |
| Frozen Windows executables and extracted web ZIP | Bundled server startup, profile and catalog endpoints, shared player assets, HTTP byte ranges and owned-process shutdown. |
| Microsoft Edge, loopback through Playwright | Bulk import, exact duplicates, nested folder upload, thumbnail refresh, rename, photo navigation, same-page navigation, video duration, seek, autoplay and cancellation, and 390px layout. |
| Android 5.0 x86 emulator at 1280×720 | APK installation, picker import, original-size retention, filename preservation after rename, native playback duration, five-second autoplay, D-pad cancellation and folder boundaries. |
| Ubuntu package artifacts | Built and inspected the archive and its three Debian packages. Desktop integration was not run in a Linux session. |

The bundled Windows runtime targets Windows 10 1809 or newer and Windows 11. Windows 7, 8 and 8.1 lack a current supported WebView2 runtime. Ubuntu 22.04 and 24.04 are the packaged Linux targets. Kali, Arch, KDE Plasma and GNOME were not verified in this run. Android uses an API 14 minimum and API 28 target, with the Android 5.0 emulator exercised here. Android 16 and physical Android TV hardware were not verified in this run. [Microsoft WebView2 requirements](https://learn.microsoft.com/en-us/microsoft-edge/webview2/)

## Performance

On the same Windows PC and loopback fixture in Edge, seven timed runs per build gave these medians. The fixture was pre-warmed and external requests were blocked. These results describe a small catalog on the test PC.

| Measurement | 1.4.1 | 1.5.0 |
| --- | ---: | ---: |
| From Main Library navigation to first playable card | 178.9 ms | 189.6 ms |
| Personal Media navigation to first card | 130.8 ms | 87.7 ms |
| Mean frame interval during the scroll probe | 17.8 ms | 18.0 ms |

The idle loopback server process used 25.4 MiB before and 26.1 MiB after. Neither process accrued measurable CPU time during a seven-second idle sample. These are working-set measurements for the Python fixture processes and exclude the browser.

A separate synthetic folder with 1,000 items indexed in 0.279 seconds on this PC with media processing disabled. Warm catalog preparation averaged 21.06 ms across 50 requests. FFmpeg and FFprobe are optional on the server and are not distributed with the app. Thumbnail extraction uses one worker and caps media-tool runtime and output size. Full CPU and memory measurements on a low-memory physical device are outstanding.

## Security and update scope

- Tested cross-profile media access and writes, cross-origin mutation rejection, byte ranges, concurrent duplicate imports, malformed uploads, interrupted imports and linked-source retention.
- Server folder and sequence administration uses an owner-only desktop command channel. LAN clients use profile-scoped endpoints and cannot submit a path on the host. Built-in HTTP and LAN discovery are intended for a trusted network.
- Windows prerequisites passed Authenticode validation with Microsoft as the signer. The APK keeps LocalCinema's previous signing certificate and Android-compatible v1 signature. OSV returned no advisories for the exact queried versions of the nine packaged or build-time Python packages and both Video.js packages. This was a dependency database check.
- Microsoft Defender completed targeted scans of all four staged release files on December 5, 2026 and reported no threats. VirusTotal reported 0/69 detections for the exact Windows Setup executable and 0/66 for the exact Android APK on the same date. [Windows installer report](https://www.virustotal.com/gui/file/cd0a81ec15eeb6887fe4494070b4383e1a941d27354446842589f3da8f32f7ab) · [Android APK report](https://www.virustotal.com/gui/file/c017054a0c46c8621924d37730d1857272fb9183d6978100f012642908cad0a0)
- Stable-release selection and wrong-publisher and corrupt-installer rejection were tested. The private GitHub repository returned HTTP 404 to an unauthenticated release check. A production end-to-end auto-install requires a reachable release feed and a signed Windows package with a pinned publisher certificate. This build offers the official release page for manual updates.
