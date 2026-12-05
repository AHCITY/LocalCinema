# Android release distribution

The update feature is inactive when either setting in `android/app/src/main/res/values/update_channel.xml` is empty. The private GitHub Releases API requires credentials, and a release publisher must provide an HTTPS distribution endpoint the intended devices can access. Leave these settings empty until that endpoint and its signing key are available.

## Publisher configuration

Set `update_manifest_url` to the HTTPS manifest URL. Set `update_public_key` to the Base64-encoded X.509 DER public key for an RSA signing key you control. Keep the private metadata key and the Android APK signing keystore in the release environment.

The endpoint returns a JSON object containing two strings, `payload` and `signature`. Encode the exact UTF-8 payload bytes as Base64 and sign those same bytes using RSA with SHA-256 (PKCS#1 v1.5). Encode the signature as Base64. The payload object has these fields.

| Field | Value |
| --- | --- |
| `package` | `tv.localcinema` |
| `versionCode` | Positive integer greater than the installed build's code |
| `versionName` | The APK's three-part version string |
| `minSdk` | APK minimum Android API level |
| `bytes` | Exact signed APK byte count |
| `sha256` | Lowercase hex digest of the signed APK |
| `url` | HTTPS URL on the manifest's host |
| `notes` | Short release notes as plain text |

Serve the APK at the specified URL without redirects. Publish the APK first, verify its digest, then replace the manifest. The APK must retain the installed application's signing certificate and package identifier. GitHub account credentials belong only in the publisher's environment.

## Installation and reminders

The home activity checks at startup and at six-hour intervals while active. It pauses scheduled checks during playback. Later dismisses the reminder for the current process. A verified APK remains available for reuse while that release remains current.

Android 5.0 through 6.0 use a package installation session to show Android's confirmation. Newer Android versions use Android's installer with a temporary grant to read the APK. Android 8.0 and newer may require approval for LocalCinema to request installation. When the firmware blocks the action, use its supported installation method.

See the official [Android package installer](https://developer.android.com/reference/android/content/pm/PackageInstaller), [Android app signing](https://developer.android.com/studio/publish/app-signing) and [GitHub Releases API](https://docs.github.com/en/rest/releases) documentation.
