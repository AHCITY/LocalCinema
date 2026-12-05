# Third-party notices

LocalCinema's MIT license applies only to original project code.

- Video.js 8 and 10: Video.js contributors, Apache License 2.0. Bundled original notices are retained under `server/vendor/videojs/`. The full Apache license is in `docs/licenses/Apache-2.0.txt`. LocalCinema supplies its own integration and styling.
- Web profile graphics: Twemoji 17.0.3, Twitter and contributors, CC BY 4.0. Original SVGs, license and attribution are under `server/avatars/`.
- Android profile graphics: Twemoji 14.0.2 PNGs, Twitter and contributors, CC BY 4.0. License: `android/docs/LICENSE-GRAPHICS`; source: https://github.com/twitter/twemoji/tree/v14.0.2 .
- PhotoSwipe 5.4.4: Dmitry Semenov, MIT. The original license is bundled under `server/vendor/photoswipe/LICENSE`.
- Android debug cursor: Lucide Icons and Contributors, ISC. The license is bundled in the APK at `assets/LICENSE-LUCIDE.txt`.
- TMDB metadata/artwork is fetched only when configured and remains subject to TMDB and rights-holder terms. This product uses the TMDB API but is not endorsed or certified by TMDB.

No FFmpeg, JDK, Android SDK, emulator, signing key or personal movie is redistributed in the source/server package. Documentation captures use synthetic QA material.

## Desktop distribution

- pywebview 6.2.1: Roman Sirokov and contributors, BSD 3-Clause.
- Python 3.12 runtime: Python Software Foundation license, including its bundled component notices.
- pythonnet 3.2.1 and clr-loader 0.3.1: MIT; cffi/pycparser: MIT.
- Bottle 0.13.4 and proxy_tools 0.1.0: MIT; typing_extensions 4.16.0: PSF license.
- PyInstaller 6.22.3: GPL with its distribution exception for generated applications.
- Microsoft WebView2 SDK 1.0.3856.49 assemblies/loader arrive through pywebview and retain their BSD/third-party notices under `docs/licenses/WebView2-*`. Microsoft .NET and WebView2 runtime installers are unmodified, signed Microsoft redistributables under Microsoft's terms, not LocalCinema's MIT license.
- Windows release binaries include dependency license texts in `licenses/`; Ubuntu packages retain their bundled Python dependency notices under `/usr/share/doc/localcinema-common/licenses/`.
- GTK, WebKitGTK, GStreamer and FFmpeg are installed separately through the OS or their official distribution channels; they are not relicensed or bundled into LocalCinema's source license.

Inno Setup compiles the Windows installer; it is not a runtime dependency. No additional proprietary movie artwork is shipped in desktop installers.
