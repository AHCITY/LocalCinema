# Contributing

Keep the server dependency-free and the Android client compatible with API 21 first. Prefer focused changes and include relevant regression checks. Do not commit media, profiles, API credentials, signing keys, SDKs or build intermediates. Preserve third-party notices.

Run Python tests from `server/`. Build Android with the documented SDK toolchain. Use synthetic fixtures and explicitly selected emulators; never deploy to another person's device without permission. Report the Android API level, codec/container and reproducible steps when filing playback issues. Contributions to original code are under the project's MIT license.
