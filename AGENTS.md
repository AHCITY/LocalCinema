# LocalCinema maintenance

- Build on the existing app and preserve the established red theme and UI unless the user requests a specific change. Keep the web, desktop and native Android clients lightweight and support Android 5.0 and TV remotes.
- Keep Main Library and Personal Media separate. Preserve originals, profiles and playback history. Reuse existing artwork and bounded caches. Verify stock playback, server startup, manual connection and discovery when touching shared code.
- Test with isolated media and ports. Before physical TV deployment, tell the user and confirm the intended ADB device. Install only the verified LocalCinema APK. Preserve app data and leave firmware and system settings alone.
- Keep the GitHub repository private. Keep credentials and signing keys out of source and distributed builds. Preserve the Android package ID and signing identity across upgrades. Use Android's standard installation confirmation for in-app updates.
- Keep original release backups and older installers. Stage Windows, Ubuntu, Android and web packages under `D:\Media_Server\LocalCinema Setup\<version>`, separate from source and build files. Include checksums and changelog notes. Publish when requested, keep historical scan reports, and distinguish package checks from physical hardware tests.
