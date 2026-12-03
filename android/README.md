# LocalCinema Android TV

Native Java Views + MediaPlayer/SurfaceView, minSdk 14, targetSdk 28, compileSdk 35. No runtime library dependencies or Google Play Services. Android 5.0/API 21 is the primary emulator target. API declarations do not prove compatibility with every vendor firmware.

## Build

Install Python 3.10+, JDK 17, Android SDK Platform 35 and Build Tools 35 from official sources:

```powershell
python build.py --jdk C:\Path\To\jdk-17 --sdk C:\Path\To\Android\Sdk
```

The script runs aapt2, javac, D8, zipalign and apksigner, includes v1 signing for old Android, and writes `dist/LocalCinema-TV-debug.apk`. An existing private `debug.keystore` is reused; otherwise one is created locally. Never commit signing keys. `JAVA_HOME`, `ANDROID_HOME` and `LOCALCINEMA_TOOLS` can supply tool paths.

```powershell
python build.py --release --jdk C:\Path\To\jdk-17 --sdk C:\Path\To\Android\Sdk
```

Without signing configuration this produces an **unsigned, non-installable** release APK. Set `LC_KEYSTORE`, `LC_KEY_ALIAS`, `LC_STORE_PASSWORD`, `LC_KEY_PASSWORD` in your private build environment to sign it. A different signing key cannot update an existing installation. The optional Gradle project uses AGP 8.7.3/JDK 17; the manual SDK build is the verified path.

## Navigation and playback

The launcher always asks for a profile. Returning from a movie retains that profile and browsing context. Search, profile editing and server entry use the built-in D-pad keyboard. Settings contains profile management, library refresh, preferences and connection controls.

While controls are hidden, OK toggles play and pause, Up or Down reveals the controls, and Left or Right seeks ten seconds. Hold Left or Right to seek faster. With the controls visible, Up from the button row focuses the timeline, where Left or Right starts at one second. Down returns to Play. Explicit skip buttons seek ten seconds. Back exits the player and restores browsing focus. Older decoders may seek to an earlier keyframe.

Auto fills near-matching aspect ratios with at most 6% total cropping on an axis and uses Fit for other ratios. Crop preserves proportions. Stretch permits distortion. Encoded black bars cannot be detected reliably or removed automatically.

Track selection requires supported platform APIs/containers; timed text support is limited to the framework decoder. External trailers require a suitable installed application and internet. Unsupported codecs are not transcoded. The app is landscape/TV-oriented; phones should use the website.

## Storage and synchronization

Profiles, history and preferences remain in the Python backend. An owner-scoped app-private outbox retries unsent updates. Artwork is downsampled and cached within bounded limits. Credentials and personal data are never included in the APK.

## Testing

See [verification](../docs/VERIFICATION.md). Test APKs must run only on an explicitly selected emulator and the isolated QA server. Do not use unqualified ADB install commands or install instrumentation on a physical TV.

## Credits

Twemoji 14.0.2 profile PNG graphics: Twitter and contributors, CC BY 4.0, https://github.com/twitter/twemoji/tree/v14.0.2 . The original license is retained in `docs/LICENSE-GRAPHICS`. LocalCinema icon/banner are original brand artwork. See [architecture](docs/ARCHITECTURE.md).
