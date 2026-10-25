# Progressive download support (experimental)

## Release status

Enabled by default at the project owner’s request. Set `EXPERIMENTAL_PROGRESSIVE=0` to disable incomplete-file playback. Backend verification passes, including growing files, holes, pause/resume and three simultaneous readers. **The Android API 21 partial-file startup check failed**: the decoder did not become ready within the bounded test period. Browser recovery has not completed end-to-end verification. Ordinary completed-file streaming remains the supported path.

The owner reports successful playback, but that does not establish compatibility with other players/devices. Use controlled testing before relying on it. This is not reliable universal watch-while-downloading support.

## Reliable availability information

Configure the local qBittorrent WebUI URL and credentials privately in `.env`, and list incomplete-download roots in `DOWNLOAD_DIRS` (Windows semicolon-separated, POSIX colon-separated). The integration reads info/files/pieceStates/export and optionally logs in. It never changes priorities, sequential downloading, first/last-piece settings or torrent state.

For v1/hybrid torrents, exported torrent metadata is hash-checked and supplies exact file offsets, including padding. Only completed pieces are mapped into file byte ranges. Checking/moving/error states fail closed. Pure v2 offsets are not currently supported. Snapshot reads are request-driven, cached for three seconds and bounded to 200 torrents; configure a small dedicated download set.

FDM and unknown downloaders do not expose a verified block map through this implementation. Temporary names, configured download roots and detected sparse files are blocked without proof of availability. A file's logical size, progress percentage, or zeros do not prove its bytes are complete. **Unmarked files outside configured download roots are treated as ordinary completed-library files**; keep incomplete downloads in explicitly configured roots. Move verified completed FDM files into the ordinary library after the downloader finishes.

## Containers and HTTP

Experimental playback requires a classic fast-start MP4 with verified `moov` before `mdat`, compatible H.264/AAC sample entries and a continuously available sample prefix. The parser derives playable time from sample/chunk tables, not from byte percentage. Fragmented/encrypted MP4, complex edit lists and incomplete MKV are not supported. Complete files still use the original codec-dependent playback path.

Unavailable but valid offsets return retryable 503, not 416. Offsets beyond logical resource length return 416. Active partial responses wait up to 25 seconds at a gap, then close rather than sending fabricated bytes; clients must reconnect. Only four partial streams can wait concurrently. Data is read in bounded chunks using unbuffered handles: this avoids caching zeros through read-ahead before the downloader writes the real bytes. Normal completed-file streaming is unchanged.

The clients include owner-scoped status/retry logic, but the release does not certify its real-device recovery. Exact playable time appears only when parsed and verified. No automatic remux, transcoding, full-file copy or downloader changes occur.

## Sources

- [qBittorrent WebUI API](https://github.com/qbittorrent/qBittorrent/wiki/WebUI-API-%28qBittorrent-5.0%29)
- [HTTP ranges](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests)
- [Android media formats and HTTP requirements](https://developer.android.com/media/platform/supported-formats)
- [MediaPlayer state machine](https://developer.android.com/reference/android/media/MediaPlayer)
