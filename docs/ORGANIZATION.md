# Organization

Development source lives in `Projects/LocalCinema`. Inside the repository, `server/` contains the backend and website, `android/` contains the TV app, `desktop/` contains the desktop apps and `docs/` holds project documentation. The platform `build/` and `dist/` folders contain build intermediates and outputs.

Use the workspace's `LocalCinema Setup` folder for installable builds, including the standalone web server ZIP. Rollback archives are in `.localcinema-backup`. The workspace root launcher still opens the organized Python source. `LOCALCINEMA_HOME` points to an existing settings and profile directory, and `MEDIA_DIR` points to the media root that determines library IDs. Personal media, profiles, caches and signing keys stay outside Git.
