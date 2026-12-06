# LocalCinema for Android and Android TV

Install the same `LocalCinema-Android-v<version>.apk` on phones and Android TV devices. The APK uses framework Java Views and MediaPlayer/SurfaceView with no runtime library dependencies or native libraries. It declares minSdk 14, targets API 35, and keeps Android 5.0/API 21 as the primary legacy test target. Playback formats depend on the device decoder.

Android 15 requires sideloaded apps to target at least API 24. LocalCinema targets API 35 and keeps the existing `tv.localcinema` package and signing certificate for in-place upgrades. Android's installer and device policies still govern installation. [Android 15 installation rules](https://developer.android.com/about/versions/15/behavior-changes-all#minimum-target-api-level) · [Android app signing](https://developer.android.com/studio/publish/app-signing)

## Build

Install Python 3.10+, JDK 17, Android SDK Platform 35 and Build Tools 35 from official sources:

```powershell
python build.py --jdk C:\Path\To\jdk-17 --sdk C:\Path\To\Android\Sdk
```

The script runs aapt2, javac, D8, zipalign and apksigner, includes v1 signing for old Android, and writes `dist/LocalCinema-TV-debug.apk`. An existing private `debug.keystore` is reused; otherwise one is created locally. Never commit signing keys. `JAVA_HOME`, `ANDROID_HOME` and `LOCALCINEMA_TOOLS` can supply tool paths.

```powershell
python build.py --release --existing-signing-key --jdk C:\Path\To\jdk-17 --sdk C:\Path\To\Android\Sdk
```

This produces the non-debuggable `dist/LocalCinema-Android-release.apk`. Restore the original private `debug.keystore` used for shipped APKs before building an upgrade. The build checks its certificate against previously distributed LocalCinema APKs. A folder or certificate label containing “Debug” does not make the release APK debuggable.

For a separate distribution, `--release` accepts `LC_KEYSTORE`, `LC_KEY_ALIAS`, `LC_STORE_PASSWORD` and `LC_KEY_PASSWORD` from a private build environment. With no signing configuration it produces an unsigned APK. The optional Gradle project uses AGP 8.7.3/JDK 17.

## Navigation and playback

The launcher always asks for a profile. Returning from a movie retains that profile and browsing context. Search, profile editing and server entry use the built-in D-pad keyboard. Settings contains profile management, library refresh, preferences and connection controls.

While controls are hidden, OK toggles play and pause, Up or Down reveals the controls, and Left or Right seeks ten seconds. Hold Left or Right to seek faster. With the controls visible, Up from the button row focuses the timeline, where Left or Right starts at one second. Down returns to Play. Explicit skip buttons seek ten seconds. Back exits the player and restores browsing focus. Older decoders may seek to an earlier keyframe.

Auto fills near-matching aspect ratios with at most 6% total cropping on an axis and uses Fit for other ratios. Crop preserves proportions. Stretch permits distortion. Encoded black bars cannot be detected reliably or removed automatically.

Track selection requires supported platform APIs and containers. Timed text support depends on the framework decoder. External trailers require a suitable installed application and internet. The native UI uses landscape orientation, including on phones. The web client also supports portrait mode.

## Storage and synchronization

Profiles, history and preferences remain in the Python backend. An owner-scoped app-private outbox retries unsent updates. Artwork is downsampled and cached within bounded limits. Credentials and personal data are never included in the APK.

## Testing

See [verification](../docs/VERIFICATION.md). Test APKs must run only on an explicitly selected emulator and the isolated QA server. Do not use unqualified ADB install commands or install instrumentation on a physical TV.

## Credits

Twemoji 14.0.2 profile PNG graphics: Twitter and contributors, CC BY 4.0, https://github.com/twitter/twemoji/tree/v14.0.2 . The original license is retained in `docs/LICENSE-GRAPHICS`. LocalCinema icon/banner are original brand artwork. See [architecture](docs/ARCHITECTURE.md).
