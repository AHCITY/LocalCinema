from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import shutil
import socket
import ipaddress
import subprocess
from concurrent.futures import ThreadPoolExecutor
import mimetypes
import os
import re
import secrets
import http.cookies
import threading
import time
import urllib.parse
import uuid
import hmac
import urllib.request
import urllib.error
import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as BaseThreadingHTTPServer
from pathlib import Path
from lan_discovery import DiscoveryResponder, health as discovery_health
from downloads import Downloads, logical_name
from compatibility import compatible_file
import personal_media

APP_DIR = Path(__file__).resolve().parent
HOME_DIR = Path(os.environ.get('LOCALCINEMA_HOME', str(APP_DIR))).resolve()
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".mpg", ".mpeg", ".ogv", ".3gp", ".ts"}
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
DATA_DIR = HOME_DIR / ".media_server_data"
THUMB_DIR = DATA_DIR / "thumbnails"
CUSTOM_POSTER_DIR = DATA_DIR / "custom_posters"
TMDB_ART_DIR = DATA_DIR / "tmdb_artwork"
TMDB_BACKDROP_DIR = DATA_DIR / "tmdb_backdrops"
PREFS_FILE = DATA_DIR / "preferences.json"
PROFILES_FILE = DATA_DIR / "profiles.json"
METADATA_FILE = DATA_DIR / "metadata.json"
MAX_THUMB_SIZE = 8 * 1024 * 1024
MAX_PROFILES = 12
PROFILE_AVATARS = {"fox", "panda", "cat", "owl", "tiger", "frog", "bear", "rabbit"}
DEFAULT_PROFILE_SETTINGS = {"volume": 1.0, "fitMode": "auto"}


def apply_profile_preferences(profile, value, valid_media_ids=None):
    """Merge one profile-scoped preferences update without replacing its other data."""
    if not isinstance(value, dict):
        raise ValueError("preferences must be an object")
    for field in ("progress", "recent", "durations"):
        if not isinstance(profile.get(field), dict):
            profile[field] = {}
    settings = profile.get("settings")
    if not isinstance(settings, dict):
        settings = dict(DEFAULT_PROFILE_SETTINGS)
        profile["settings"] = settings
    else:
        settings.setdefault("volume", 1.0)
        settings.setdefault("fitMode", "auto")

    progress_item = value.get("progressItem")
    if isinstance(progress_item, dict):
        key, seconds = progress_item.get("id"), progress_item.get("seconds")
        if isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key) and isinstance(seconds, (int, float)) and math.isfinite(seconds):
            duration = progress_item.get("duration")
            if isinstance(duration, (int, float)) and math.isfinite(duration) and 0 < duration <= 1e9:
                profile["durations"][key] = float(duration)
            if seconds <= 0:
                profile["progress"].pop(key, None)
            else:
                profile["progress"][key] = max(0, min(float(seconds), 1e9))
    elif isinstance(value.get("progress", {}), dict):
        # Compatibility for clients that still send a full progress map.
        profile["progress"].update({k: max(0, min(float(v), 1e9)) for k, v in value.get("progress", {}).items()
                                    if isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}", k) and isinstance(v, (int, float)) and math.isfinite(v)})

    incoming = value.get("settings")
    if isinstance(incoming, dict):
        volume, fit_mode = incoming.get("volume", settings.get("volume", 1.0)), incoming.get("fitMode", settings.get("fitMode", "auto"))
        if isinstance(volume, (int, float)) and 0 <= volume <= 1:
            settings["volume"] = float(volume)
        if fit_mode in ("auto", "fit", "crop", "stretch"):
            settings["fitMode"] = fit_mode

    current_id = value.get("currentId")
    if isinstance(current_id, str) and (valid_media_ids is None or current_id in valid_media_ids):
        profile["recent"][current_id] = time.time()


def normalize_profile_store(data):
    """Repair optional/legacy fields and discard malformed profile records safely."""
    if not isinstance(data, dict) or not isinstance(data.get("profiles", []), list):
        return {"profiles": []}
    clean = []
    seen = set()
    for row in data.get("profiles", []):
        if not isinstance(row, dict):
            continue
        profile_id, name = row.get("id"), row.get("name")
        salt, pin_hash = row.get("pin_salt"), row.get("pin_hash")
        if not isinstance(profile_id, str) or not re.fullmatch(r"[a-f0-9]{32}", profile_id) or not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(salt, str) or not re.fullmatch(r"[a-f0-9]{32}", salt) or not isinstance(pin_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", pin_hash):
            continue
        if profile_id in seen:
            continue
        seen.add(profile_id)
        progress = row.get("progress") if isinstance(row.get("progress"), dict) else {}
        durations = row.get("durations") if isinstance(row.get("durations"), dict) else {}
        recent = row.get("recent") if isinstance(row.get("recent"), dict) else {}
        settings = row.get("settings") if isinstance(row.get("settings"), dict) else {}
        volume = settings.get("volume", 1.0)
        fit_mode = settings.get("fitMode", "auto")
        clean.append({**row, "id": profile_id, "name": name.strip()[:24],
                      "avatar": row.get("avatar") if isinstance(row.get("avatar"), str) and row.get("avatar") in PROFILE_AVATARS else "fox",
                      "progress": {k: max(0, min(float(v), 1e9)) for k, v in progress.items()
                                   if isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}", k) and isinstance(v, (int, float)) and math.isfinite(v)},
                      "durations": {k: float(v) for k, v in durations.items() if isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}", k) and isinstance(v, (int, float)) and math.isfinite(v) and 0 < v <= 1e9},
                      "recent": {k: float(v) for k, v in recent.items()
                                 if isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}", k) and isinstance(v, (int, float)) and math.isfinite(v)},
                      "settings": {"volume": float(volume) if isinstance(volume, (int, float)) and 0 <= volume <= 1 else 1.0,
                                   "fitMode": fit_mode if fit_mode in ("auto", "fit", "crop", "stretch") else "auto"}})
    return {"profiles": clean[:MAX_PROFILES]}
PIN_ITERATIONS = 240_000
SESSION_TTL = 12 * 60 * 60
PIN_ATTEMPT_WINDOW = 15 * 60
PIN_ATTEMPT_LIMIT = 8


def load_dotenv():
    env_file = HOME_DIR / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name, value = name.strip(), value.strip()
            if value[:1] in ("'", '"') and value[-1:] == value[:1]:
                value = value[1:-1]
            if name and name not in os.environ:
                os.environ[name] = value
    except OSError:
        pass


load_dotenv()


def file_signature(item):
    return f"{item['size']}:{item['modified']:.6f}"


def metadata_title(filename):
    stem = Path(filename).stem
    year_match = re.search(r"(?:^|[\s._(\[])((?:19|20)\d{2})(?=$|[\s._)\]])", stem)
    year = year_match.group(1) if year_match else ""
    title = stem
    if year_match:
        title = title[:year_match.start()]
    title = re.sub(r"[._]+", " ", title)
    title = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -_")
    title = re.sub(r"(?i)\b(2160p|1080p|720p|480p|4k|8k|bluray|blu-ray|web[ ._-]?dl|webrip|hdtv|dvdrip|x26[45]|h26[45]|hevc|av1|aac|dts|proper|repack)\b.*$", "", title).strip(" -_")
    return title, year


def likely_movie(filename):
    lowered = filename.casefold()
    markers = ("screen recording", "screencast", "desktop", "gameplay", "capture", "tutorial", "meeting", "lecture", "webcam", "recording")
    return not any(marker in lowered for marker in markers)


TMDB_SETTINGS_LOCK = threading.RLock()


def tmdb_request(path, params=None):
    with TMDB_SETTINGS_LOCK:
        token = os.environ.get("TMDB_READ_ACCESS_TOKEN", "").strip()
        api_key = os.environ.get("TMDB_API_KEY", "").strip()
    if not token and not api_key:
        raise RuntimeError("TMDB is not configured. Add TMDB_API_KEY or TMDB_READ_ACCESS_TOKEN to the .env file, then restart LocalCinema.")
    query = dict(params or {})
    headers = {"Accept": "application/json", "User-Agent": "LocalCinema/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif api_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {api_key}"
    else:
        query["api_key"] = api_key
    url = "https://api.themoviedb.org/3" + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read(2 * 1024 * 1024 + 1).decode("utf-8"))
            if not isinstance(payload, dict):
                raise RuntimeError("TMDB returned an invalid response.")
            return payload
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RuntimeError("TMDB rejected the configured key. Check the value in .env.") from None
        if exc.code == 429:
            raise RuntimeError("TMDB rate limit reached. Wait a moment and retry.") from None
        raise RuntimeError(f"TMDB request failed (HTTP {exc.code}).") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeError):
        raise RuntimeError("TMDB is temporarily unavailable. Check the server's internet connection and retry.") from None


def download_tmdb_image(file_path, size="w500"):
    if not isinstance(file_path, str) or not re.fullmatch(r"/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp)", file_path):
        return None
    request = urllib.request.Request(f"https://image.tmdb.org/t/p/{size}{file_path}", headers={"User-Agent": "LocalCinema/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = response.read(MAX_THUMB_SIZE + 1)
            mime = response.headers.get_content_type()
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(mime)
        if not ext or len(data) > MAX_THUMB_SIZE:
            return None
        if ext == ".jpg" and not data.startswith(b"\xff\xd8\xff") or ext == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n") or ext == ".webp" and not (data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
            return None
        return ext, data
    except (OSError, urllib.error.URLError, TimeoutError):
        return None


def stable_id(relative: str) -> str:
    return hashlib.sha256(relative.encode("utf-8")).hexdigest()


class Library:
    def __init__(self, root: Path, extra_roots=()):
        self.root = root.expanduser().resolve()
        self.roots = tuple(dict.fromkeys([self.root, *extra_roots]))
        self.downloads = Downloads.environment()
        if self.downloads.provider: self.downloads.provider.library_roots = self.roots
        self.items: dict[str, dict] = {}
        self.lock = threading.RLock()
        self.thumbnail_jobs = {}
        self.thumbnail_worker = None
        self.ffmpeg = personal_media.media_tool("ffmpeg")
        self.sequence = {}
        self.scan_state = "Waiting for first scan"
        self.scan_guard = threading.Lock()
        self.next_live_scan = 0
        self.live_scan_running = False
        self.report = lambda *_: None

    def queue_thumbnail(self, item):
        """One bounded worker; never decode during an HTTP image request or scrolling."""
        if not self.ffmpeg or preview_file(item, self.item_root(item)) or not item.get('download',{}).get('complete',True):
            return False
        key, signature = item["id"], file_signature(item)
        with self.lock:
            old = self.thumbnail_jobs.get(key)
            if old and old[0] == signature:
                return not old[1].done()
            if self.thumbnail_worker is None:
                self.thumbnail_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="artwork")
            job = self.thumbnail_worker.submit(self.make_thumbnail, dict(item), signature)
            self.thumbnail_jobs[key] = (signature, job)
            return True

    def make_thumbnail(self, item, signature):
        root = self.item_root(item)
        source = (root / item["path"]).resolve()
        try:
            source.relative_to(root)
            THUMB_DIR.mkdir(parents=True, exist_ok=True)
            target = THUMB_DIR / (item["id"] + ".jpg")
            temporary = target.with_suffix(".pending.jpg")
            for seek in (3, 0):
                result = subprocess.run([self.ffmpeg, "-v", "error", "-nostdin", "-y", "-threads", "1", "-ss", str(seek), "-i", str(source), "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=640:360:force_original_aspect_ratio=decrease", "-q:v", "4", str(temporary)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if result.returncode == 0 and temporary.is_file() and temporary.stat().st_size:
                    current = source.stat()
                    if signature == file_signature({"size": current.st_size, "modified": current.st_mtime}):
                        temporary.replace(target)
                        target.with_suffix(".signature").write_text(signature, encoding="ascii")
                    return
            self.report("Warning", "Could not generate a Main Library thumbnail.")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.report("Warning", "Main Library thumbnail generation failed or timed out.")
        finally:
            if 'temporary' in locals():
                temporary.unlink(missing_ok=True)

    def scan(self) -> list[dict]:
        with self.scan_guard:
            self.scan_state = "Indexing media"
            try:
                videos = self.scan_files()
            except OSError:
                self.scan_state = "Media folder unavailable"
                self.report("Warning", "Main Library scan could not access the configured folder.")
                raise
            self.scan_state = "Up to date"
            self.next_live_scan = time.monotonic() + 45
            return videos

    def refresh_live(self):
        """Share one background filesystem scan among interested clients."""
        with self.lock:
            if not self.live_scan_running and time.monotonic() >= self.next_live_scan:
                self.live_scan_running = True
                self.next_live_scan = time.monotonic() + 45
                threading.Thread(target=self._live_scan, name="library-live", daemon=True).start()
        return self.refresh_artwork()

    def _live_scan(self):
        try:
            self.scan()
        except OSError:
            pass
        finally:
            with self.lock:
                self.live_scan_running = False

    def ordered_items(self):
        items = []
        for key, item in self.items.items():
            row = {field: value for field, value in item.items() if field != '_root'}
            if key in self.sequence:
                row['sequence'] = self.sequence[key]
            items.append(row)
        return items

    def item_root(self, item):
        return item.get('_root', self.root)

    def scan_files(self) -> list[dict]:
        found = {}
        seen = set()
        available = False
        for root in self.roots:
            if root.is_dir() and root.resolve() == root:
                available = True
                self.scan_root(root, found, seen)
        if not available:
            raise FileNotFoundError('None of the configured media folders is available.')
        with self.lock:
            self.items = found
            return self.ordered_items()

    def scan_root(self, root, found, seen):
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ('Projects','Games','android-tv','__pycache__')]
            for name in files:
                path = Path(base, name)
                if Path(logical_name(name)).suffix.lower() not in VIDEO_EXTENSIONS:
                    continue
                try:
                    resolved = path.resolve(strict=True)
                    relative = resolved.relative_to(root).as_posix()
                    stat = resolved.stat()
                except (OSError, ValueError):
                    continue
                if resolved in seen:
                    continue
                seen.add(resolved)
                logical = logical_name(relative)
                key = stable_id(logical if root == self.root else f'{root}\0{logical}')
                stem = path.with_suffix("")
                poster = next((Path(str(stem) + ext) for ext in IMAGE_TYPES if Path(str(stem) + ext).is_file()), None)
                item = {"id": key, "path": relative, "name": path.stem, "filename": name,
                        "size": stat.st_size, "modified": stat.st_mtime,
                        "poster": (f'/api/artwork/{key}' if root != self.root else "/sidecar/" + urllib.parse.quote(relative, safe="/")) if poster else None,
                        '_root': root}
                availability=self.downloads.get(resolved)
                if availability is not None:
                    item['download']=self.downloads.public(resolved)
                    item['name']=Path(logical_name(name)).stem
                cached = getattr(self, "metadata", {}).get(key, {})
                if cached.get("signature") == file_signature(item):
                    item["movie"] = cached.get("movie")
                artwork = artwork_file(root, item)
                item["hasArtwork"] = bool(artwork)
                try:
                    thumbnail_version = artwork.stat().st_mtime_ns if artwork else stat.st_mtime_ns
                except OSError:
                    thumbnail_version = stat.st_mtime_ns
                item["thumbnailVersion"] = thumbnail_version
                item["thumbnailPending"] = self.queue_thumbnail(item)
                item["hasPreview"] = bool(preview_file(item, root))
                backdrop = backdrop_file(item)
                item["hasBackdrop"] = bool(backdrop)
                try:
                    item["backdropVersion"] = backdrop.stat().st_mtime_ns if backdrop else 0
                except OSError:
                    item["backdropVersion"] = 0
                found[key] = item

    def refresh_artwork(self) -> list[dict]:
        """Publish completed thumbnail jobs from the current catalog without walking the media root."""
        with self.lock:
            for key, item in self.items.items():
                if not item.get('thumbnailPending'):
                    continue
                job = self.thumbnail_jobs.get(key)
                if job is None or not job[1].done():
                    continue
                root = self.item_root(item)
                preview = preview_file(item, root)
                artwork = artwork_file(root, item)
                updated = {**item, 'thumbnailPending': False,
                           'hasPreview': bool(preview), 'hasArtwork': bool(artwork)}
                if artwork:
                    try:
                        updated['thumbnailVersion'] = artwork.stat().st_mtime_ns
                    except OSError:
                        pass
                self.items[key] = updated
            return self.ordered_items()

    def get(self, key: str) -> dict | None:
        with self.lock:
            item = self.items.get(key)
        if not item:
            return None
        try:
            root = self.item_root(item)
            path = (root / Path(item["path"])).resolve(strict=True)
            path.relative_to(root)
            if root.resolve() != root:
                return None
            if not path.is_file():
                return None
            return {**item, "absolute": path}
        except (OSError, ValueError):
            return None


def manual_artwork(root, item, folder):
    """Optional library artwork mirrors the video's relative path, inside root."""
    for ext in IMAGE_TYPES:
        path = root / folder / Path(item['path']).with_suffix(ext)
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root.resolve())
            if resolved.is_file():
                return resolved
        except (OSError, ValueError):
            pass
    return None


def artwork_file(root: Path, item: dict) -> Path | None:
    key = item["id"]
    for folder in (CUSTOM_POSTER_DIR,):
        for ext in IMAGE_TYPES:
            path = folder / (key + ext)
            if path.is_file():
                return path
    manual = manual_artwork(root, item, 'Posters')
    if manual:
        return manual
    if item.get("movie"):
        for ext in IMAGE_TYPES:
            path = TMDB_ART_DIR / (key + ext)
            if path.is_file():
                return path
    try:
        source = (root / Path(item["path"])).resolve(strict=True)
        source.relative_to(root)
        sidecar = sidecar_artwork(root, source)
        if sidecar:
            return sidecar
    except (OSError, ValueError):
        pass
    manual = manual_artwork(root, item, 'Thumbnails')
    if manual:
        return manual
    for ext in IMAGE_TYPES:
        path = THUMB_DIR / (key + ext)
        if path.is_file():
            marker = path.with_suffix(".signature")
            try:
                if marker.is_file() and marker.read_text(encoding="ascii") != file_signature(item):
                    continue
            except (OSError, UnicodeError):
                continue
            return path
    return None


def sidecar_artwork(root, source):
    for ext in IMAGE_TYPES:
        try:
            path = source.with_suffix(ext).resolve(strict=True)
            if path.is_relative_to(root) and path != source and path.is_file():
                return path
        except OSError:
            continue
    return None


def personal_library_artwork(library, owner, source):
    for root in library.roots:
        if not source.is_relative_to(root):
            continue
        logical = logical_name(source.relative_to(root).as_posix())
        key = stable_id(logical if root == library.root else f'{root}\0{logical}')
        item = library.get(key)
        if item and item['absolute'] == source:
            art = artwork_file(root, item) or preview_file(item, root)
            if art:
                return art
    for folder in personal_media.personal_roots(DATA_DIR, owner):
        root = Path(folder['path'])
        if source.is_relative_to(root):
            return sidecar_artwork(root, source)
    return None


def backdrop_file(item: dict) -> Path | None:
    if not item.get("movie"):
        return None
    for ext in IMAGE_TYPES:
        path = TMDB_BACKDROP_DIR / (item["id"] + ext)
        if path.is_file():
            return path
    return None


def preview_file(item, root=None):
    """Landscape shelves use a backdrop or video frame, never a movie poster."""
    if root is not None:
        manual = manual_artwork(root, item, 'Thumbnails')
        if manual:
            return manual
    backdrop = backdrop_file(item)
    if backdrop:
        return backdrop
    for ext in IMAGE_TYPES:
        path = THUMB_DIR / (item["id"] + ext)
        if path.is_file():
            marker = path.with_suffix(".signature")
            try:
                if not marker.exists() or marker.read_text(encoding="ascii") == file_signature(item):
                    return path
            except (OSError, UnicodeError):
                pass
    return None


class ThreadingHTTPServer(BaseThreadingHTTPServer):
    # Windows SO_REUSEADDR can let two servers accept the same LAN endpoint.
    # Exclusive binding makes a second launcher fail instead of mixing sessions.
    allow_reuse_address = os.name != "nt"
    personal_store_lock = threading.Lock()

    def __init__(self, *args, **kwargs):
        self.transfer_lock = threading.Lock()
        self.transfers = {}
        self.login_lock = threading.Lock()
        self.login_attempts = {}
        self.next_login_cleanup = 0
        self.session_lock = threading.Lock()
        self.sessions = {}
        self.next_session_cleanup = 0
        super().__init__(*args, **kwargs)

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def get_personal_store(self):
        with self.personal_store_lock:
            store = getattr(self, 'personal_store', None)
            if store is None:
                store = self.personal_store = personal_media.Store(DATA_DIR,
                    library_artwork=lambda owner, path: personal_library_artwork(self.library, owner, path))
            return store

    def server_close(self):
        store = getattr(self, 'personal_store', None)
        if store:
            store.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalCinema/1.0"
    timeout = 30

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def log_message(self, fmt, *args):
        if len(args) > 1 and str(args[1]).isdigit():
            code = int(args[1])
            path = self.path.partition('?')[0]
            report = getattr(self.server, "report", None)
            if report and code >= 500:
                label = "Media stream" if path.startswith(('/media/', '/personal-file/')) else "Server request"
                report("Warning" if code == 503 else "Error", f"{label} returned HTTP {code}.")
            elif report and code == 200 and self.command == "POST" and path == "/api/profile/login":
                report("Info", "A client signed in to a profile.")
        if getattr(self.server, "verbose", False) or (len(args) > 1 and str(args[1]).isdigit() and int(args[1]) >= 500):
            print("[%s] %s" % (self.log_date_time_string(), fmt % args), flush=True)

    @property
    def library(self) -> Library:
        return self.server.library

    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if status==503:self.send_header('Retry-After','3')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    @property
    def profile_data(self):
        return self.server.profile_data

    def save_profiles(self):
        with self.server.profile_lock:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            temp = PROFILES_FILE.with_suffix(".tmp")
            temp.write_text(json.dumps(self.profile_data, ensure_ascii=False), encoding="utf-8")
            temp.replace(PROFILES_FILE)

    def save_metadata(self):
        with self.server.metadata_lock:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            temp = METADATA_FILE.with_suffix(".tmp")
            temp.write_text(json.dumps(self.server.metadata, ensure_ascii=False), encoding="utf-8")
            temp.replace(METADATA_FILE)

    def session_profile(self):
        token = self.session_token()
        with self.server.session_lock:
            session = self.server.sessions.get(token)
            if not session or session["expires"] < time.time():
                self.server.sessions.pop(token, None)
                return None
            return next((p for p in self.profile_data["profiles"] if p["id"] == session["profile_id"]), None)

    def session_token(self):
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except http.cookies.CookieError:
            return ''
        session = cookie.get('localcinema_session')
        return session.value if session else ''

    def set_session(self, profile_id):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.server.session_lock:
            if now >= self.server.next_session_cleanup:
                self.server.sessions = {key: session for key, session in self.server.sessions.items()
                                        if session['expires'] > now}
                self.server.next_session_cleanup = now + 60
            self.server.sessions[token] = {'profile_id': profile_id, 'expires': now + SESSION_TTL}
        self.send_header("Set-Cookie", f"localcinema_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_TTL}")

    def verify_pin(self, profile_id, pin):
        peer = self.client_address[0]
        with self.server.login_lock:
            now = time.monotonic()
            if now >= self.server.next_login_cleanup:
                self.server.login_attempts = {address: attempts for address, attempts in self.server.login_attempts.items()
                                              if attempts and now - attempts[-1] < PIN_ATTEMPT_WINDOW}
                self.server.next_login_cleanup = now + 60
            attempts = [stamp for stamp in self.server.login_attempts.get(peer, ()) if now - stamp < PIN_ATTEMPT_WINDOW]
            if len(attempts) >= PIN_ATTEMPT_LIMIT:
                return None, 429
            # Reserve an attempt before hashing so simultaneous requests share the same limit.
            attempts.append(now)
            self.server.login_attempts[peer] = attempts
        profile = next((p for p in self.profile_data['profiles'] if p['id'] == profile_id), None)
        if profile and re.fullmatch(r'[0-9]{4,12}', pin):
            digest = hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(profile['pin_salt']), PIN_ITERATIONS).hex()
            if hmac.compare_digest(digest, profile['pin_hash']):
                with self.server.login_lock:
                    # Keep attempts submitted while this PIN was being checked.
                    remaining = [stamp for stamp in self.server.login_attempts.get(peer, ()) if stamp > now]
                    if remaining:
                        self.server.login_attempts[peer] = remaining
                    else:
                        self.server.login_attempts.pop(peer, None)
                return profile, 200
        return None, 401

    def create_profile(self, name, pin):
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(name)).strip()[:24]
        pin = str(pin)
        if not name or not re.fullmatch(r"[0-9]{4,12}", pin):
            raise ValueError("Enter a name and a 4–12 digit PIN.")
        with self.server.profile_lock:
            profiles = self.profile_data["profiles"]
            if len(profiles) >= MAX_PROFILES:
                raise ValueError("This library already has the maximum of 12 profiles.")
            if any(p["name"].casefold() == name.casefold() for p in profiles):
                raise ValueError("A profile with that name already exists.")
            salt = secrets.token_bytes(16)
            avatar = str(getattr(self, "request_data", {}).get("avatar", "fox"))
            if avatar not in PROFILE_AVATARS:
                avatar = "fox"
            profile = {"id": uuid.uuid4().hex, "name": name, "avatar": avatar, "settings": dict(DEFAULT_PROFILE_SETTINGS), "pin_salt": salt.hex(), "theme": "system",
                       "pin_hash": hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PIN_ITERATIONS).hex(),
                       "progress": {}, "recent": {}}
            if not profiles and PREFS_FILE.is_file():
                try:
                    legacy = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
                    profile["progress"] = legacy.get("progress", {})
                except (OSError, ValueError):
                    pass
            profiles.append(profile)
            return profile

    def do_HEAD(self):
        # Same authentication and headers as GET, without a response body.
        self.do_GET()

    def do_GET(self):
        path = self.path.partition('?')[0]
        if (self.command != 'GET' or not path.startswith(('/media/', '/personal-file/'))
                or not hasattr(self.server, 'transfer_lock')):
            return self.get_resource()
        peer = self.client_address[0]
        with self.server.transfer_lock:
            self.server.transfers[peer] = self.server.transfers.get(peer, 0) + 1
        try:
            return self.get_resource()
        finally:
            with self.server.transfer_lock:
                self.server.transfers[peer] -= 1
                if self.server.transfers[peer] == 0:
                    del self.server.transfers[peer]

    def get_resource(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path == "/api/health":
            return self.send_json(discovery_health(getattr(self.server, "server_id", ""), self.server.server_port,
                                                   getattr(self.server, "display_name", "LocalCinema"),
                                                   getattr(self.server, "device_type", "server")))
        if path in ("/", "/index.html"):
            return self.serve_static("index.html", "text/html; charset=utf-8")
        if path == "/brand.png":
            return self.serve_file(APP_DIR / "brand.png", "image/png", cache_ttl=86400)
        if path.startswith("/avatars/"):
            avatar = Path(path.rsplit("/", 1)[-1]).stem
            if avatar in PROFILE_AVATARS and path.endswith(".svg"):
                return self.serve_file(APP_DIR / "avatars" / f"{avatar}.svg", "image/svg+xml", cache_ttl=86400)
        if path in ("/legacy.html", "/personal.html"):
            return self.serve_static(path[1:], "text/html; charset=utf-8")
        if path in ("/app.css", "/app.js", "/player.css", "/bootstrap.js", "/legacy.js", "/personal.css", "/personal.js", "/personal-library.js"):
            return self.serve_static(path[1:], "text/css; charset=utf-8" if path.endswith("css") else "text/javascript; charset=utf-8")
        if path.startswith("/vendor/"):
            vendor_root = (APP_DIR / "vendor").resolve()
            relative_path = Path(path.removeprefix("/vendor/"))
            asset = (vendor_root / relative_path).resolve()
            if asset.is_relative_to(vendor_root) and asset.is_file():
                mime = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                return self.serve_file(asset, mime, cache_ttl=86400)
        if path == "/api/profiles":
            current = self.session_profile()
            return self.send_json({"profiles": [{"id": p["id"], "name": p["name"], "avatar": p.get("avatar", "fox")} for p in self.profile_data["profiles"]],
                                   "currentId": current["id"] if current else None})
        profile = self.session_profile()
        if not profile:
            return self.send_json({"error": "Choose a profile to continue."}, 401)
        if path == '/api/personal':
            if self.headers.get('X-Profile-ID', profile['id']) != profile['id']:
                return self.send_json({'error': 'Your profile changed. Open Personal Media again.'}, 409)
            requested = urllib.parse.parse_qs(parsed.query).get('art', [''])[0][:2112]
            priority = [key for key in requested.split(',') if personal_media.IDENTIFIER.fullmatch(key)]
            return self.send_json({'profileId': profile['id'], 'profileName': profile['name'],
                                   'limit': personal_media.MAX_BYTES,
                                   **self.server.get_personal_store().view(profile['id'], priority)})
        if path.startswith('/personal-thumb/'):
            if self.headers.get('X-Profile-ID', profile['id']) != profile['id']:
                return self.empty_not_found()
            key = path.removeprefix('/personal-thumb/')
            version = urllib.parse.parse_qs(parsed.query).get('v', [None])[0]
            thumb = self.server.get_personal_store().thumbnail(profile['id'], key, version)
            return self.serve_file(thumb, IMAGE_TYPES[thumb.suffix.lower()], revalidate=True) if thumb else self.empty_not_found()
        if path.startswith('/personal-file/'):
            if self.headers.get('X-Profile-ID', profile['id']) != profile['id']:
                return self.empty_not_found()
            item = self.server.get_personal_store().original(profile['id'], path.removeprefix('/personal-file/'))
            if not item:
                return self.empty_not_found()
            entry, source = item
            query = urllib.parse.parse_qs(parsed.query)
            download = not entry['preview'] or query.get('download') == ['1']
            if not download and entry['kind']=='photo' and query.get('view') == ['1']:
                display = self.server.get_personal_store().display_photo(profile['id'], entry['id'])
                if display:
                    return self.serve_file(display, 'image/jpeg', revalidate=True)
            return self.serve_file(source, 'application/octet-stream' if download else entry['mime'],
                                   ranges=True, download_name=entry['name'] if download else None,
                                   revalidate=entry['kind']=='photo' and not download)
        if path == "/api/library":
            try:
                artwork_only = parsed.query == 'artwork=1'
                videos = (self.library.refresh_live() if parsed.query == 'live=1' else
                          self.library.refresh_artwork() if artwork_only else self.library.scan())
                return self.send_json({"videos": videos, "serverName": getattr(self.server, "display_name", "LocalCinema")})
            except OSError:
                return self.send_json({"error": "The configured media folder is unavailable."}, 500)
        if path.startswith('/api/download/'):
            item=self.library.get(path.rsplit('/',1)[-1])
            if not item:
                self.library.scan()
                item=self.library.get(path.rsplit('/',1)[-1])
            if not item:return self.send_json({'error':'Video is unavailable.'},404)
            return self.send_json(self.library.downloads.public(item['absolute']))
        if path.startswith("/api/thumbnail/"):
            key = path.rsplit("/", 1)[-1]
            if not re.fullmatch(r"[a-f0-9]{64}", key):
                return self.empty_not_found()
            item = self.library.get(key)
            if not item:
                return self.empty_not_found()
            artwork = artwork_file(self.library.item_root(item), item)
            if artwork:
                return self.serve_file(artwork, IMAGE_TYPES.get(artwork.suffix.lower(), "image/jpeg"), cache_ttl=300)
            return self.empty_not_found()
        if path.startswith("/api/artwork/"):
            key = path.rsplit("/", 1)[-1]
            item = self.library.get(key)
            artwork = artwork_file(self.library.item_root(item), item) if item else None
            if artwork:
                return self.serve_file(artwork, IMAGE_TYPES.get(artwork.suffix.lower(), "image/jpeg"), cache_ttl=3600)
            return self.empty_not_found()
        if path.startswith("/api/preview/"):
            item = self.library.get(path.rsplit("/", 1)[-1])
            preview = preview_file(item, self.library.item_root(item)) if item else None
            if preview:
                return self.serve_file(preview, IMAGE_TYPES.get(preview.suffix.lower(), "image/jpeg"), cache_ttl=3600)
            return self.empty_not_found()
        if path.startswith("/api/backdrop/"):
            key = path.rsplit("/", 1)[-1]
            item = self.library.get(key)
            if item:
                backdrop = backdrop_file(item)
                if backdrop:
                    return self.serve_file(backdrop, IMAGE_TYPES.get(backdrop.suffix.lower(), "image/jpeg"), cache_ttl=3600)
            return self.empty_not_found()
        if path == "/api/tmdb/status":
            return self.send_json({"configured": bool(os.environ.get("TMDB_READ_ACCESS_TOKEN", "").strip() or os.environ.get("TMDB_API_KEY", "").strip())})
        if path.startswith("/sidecar/"):
            relative = path[len("/sidecar/"):]
            item = next((i for i in self.library.items.values() if i["path"] == relative and
                         self.library.item_root(i) == self.library.root), None)
            if not item:
                return self.send_error(404)
            original = self.library.get(item["id"])
            if not original:
                return self.send_error(404)
            stem = original["absolute"].with_suffix("")
            for ext, mime in IMAGE_TYPES.items():
                p = Path(str(stem) + ext)
                if p.is_file():
                    try:
                        p.resolve().relative_to(self.library.root)
                        return self.serve_file(p, mime)
                    except (OSError, ValueError):
                        break
            return self.send_error(404)
        if path.startswith('/api/compatibility/'):
            item=self.library.get(path.rsplit('/',1)[-1])
            return self.send_json({'ready':bool(item and compatible_file(DATA_DIR,item))})
        if path.startswith("/media/"):
            item = self.library.get(path.rsplit("/", 1)[-1])
            if not item:
                self.library.scan()
                item = self.library.get(path.rsplit("/", 1)[-1])
            if not item:
                return self.send_error(404)
            if urllib.parse.parse_qs(parsed.query).get('compatible') == ['1']:
                copy=compatible_file(DATA_DIR,item)
                if not copy:return self.send_json({'error':'No compatible copy is ready for this video.'},404)
                return self.serve_file(copy,'video/mp4',ranges=True)
            if self.library.downloads.get(item['absolute']) is not None:
                return self.serve_download(item)
            return self.serve_file(item["absolute"], mimetypes.guess_type(item["filename"])[0] or "application/octet-stream", ranges=True)
        if path == "/api/preferences":
            if self.headers.get("X-Profile-ID") and self.headers.get("X-Profile-ID") != profile["id"]:
                return self.send_json({"error": "Profile changed. Choose your profile again."}, 409)
            settings = profile.get("settings") if isinstance(profile.get("settings"), dict) else {}
            safe_settings = {"volume": settings.get("volume", 1.0), "fitMode": settings.get("fitMode", "auto")}
            if not isinstance(safe_settings["volume"], (int, float)) or not 0 <= safe_settings["volume"] <= 1:
                safe_settings["volume"] = 1.0
            if safe_settings["fitMode"] not in ("auto", "fit", "crop", "stretch"):
                safe_settings["fitMode"] = "auto"
            return self.send_json({"profileId": profile["id"], "progress": profile.get("progress", {}), "recent": profile.get("recent", {}), "durations": profile.get("durations", {}), "settings": safe_settings})
        return self.send_error(404)

    def do_POST(self):
        origin = self.headers.get('Origin')
        if origin:
            try:
                source = urllib.parse.urlsplit(origin)
                allowed = source.scheme in ('http', 'https') and source.netloc.casefold() == self.headers.get('Host', '').casefold()
            except ValueError:
                allowed = False
            if not allowed:
                self.close_connection = True
                self.discard_rejected_body()
                return self.send_json({'error': 'Open LocalCinema at the server address to make changes.'}, 403)
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == '/api/personal':
            return self.upload_personal(parsed.query)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            return self.send_json({"error": "Invalid request length."}, 400)
        if length > MAX_THUMB_SIZE + 1024 or length < 0:
            return self.send_json({"error": "Request is too large."}, 413)
        body = self.rfile.read(length)
        if path in ("/api/profile/setup", "/api/profile/create", "/api/profile/login"):
            try:
                data = json.loads(body.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError
                self.request_data = data
                name, pin = data.get("name", ""), data.get("pin", "")
                if path == "/api/profile/login":
                    profile_id = str(data.get("id", ""))
                    profile, status = self.verify_pin(profile_id, str(pin))
                    if status == 429:
                        return self.send_json({"error": "Too many PIN attempts. Wait 15 minutes and try again."}, 429)
                    if not profile:
                        return self.send_json({"error": "That PIN did not match."}, 401)
                    requested_avatar = data.get("avatar")
                    if isinstance(requested_avatar, str) and requested_avatar in PROFILE_AVATARS:
                        with self.server.profile_lock:
                            profile["avatar"] = requested_avatar
                        self.save_profiles()
                elif path == "/api/profile/setup":
                    with self.server.profile_lock:
                        if self.profile_data["profiles"]:
                            return self.send_json({"error": "Profiles have already been set up."}, 409)
                        profile = self.create_profile(name, pin)
                        self.save_profiles()
                else:
                    if not self.session_profile():
                        return self.send_json({"error": "Sign in before adding a profile."}, 401)
                    profile = self.create_profile(name, pin)
                    self.save_profiles()
                self.send_response(200)
                self.set_session(profile["id"])
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(json.dumps({"id": profile["id"], "name": profile["name"], "avatar": profile.get("avatar", "fox")}).encode("utf-8"))
                return
            except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
                return self.send_json({"error": str(exc) if str(exc) else "Invalid profile details."}, 400)
        if path == "/api/profile/logout":
            with self.server.session_lock:
                self.server.sessions.pop(self.session_token(), None)
            self.send_response(200)
            self.send_header("Set-Cookie", "localcinema_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        profile = self.session_profile()
        if not profile:
            return self.send_json({"error": "Choose a profile to continue."}, 401)
        if path == '/api/personal/manage':
            if self.headers.get('X-Profile-ID') != profile['id']:
                return self.send_json({'error': 'Your profile changed. Open Personal Media again.'}, 409)
            try:
                result = self.server.get_personal_store().manage(profile['id'], json.loads(body))
                return self.send_json(result)
            except personal_media.UploadError as error:
                return self.send_json({'error': str(error)}, error.status)
            except (ValueError, TypeError):
                return self.send_json({'error': 'Invalid Personal Media action.'}, 400)
            except OSError:
                return self.send_json({'error': 'Unable to save this change. Check the server storage.'}, 507)
        if path in ("/api/tmdb/search", "/api/tmdb/select"):
            try:
                data = json.loads(body.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError
                key = str(data.get("id", ""))
                item = self.library.get(key)
                if not item:
                    return self.send_json({"error": "This video is no longer in the library."}, 404)
                if path == "/api/tmdb/search":
                    query = str(data.get("query", "")).strip()[:100]
                    if not query:
                        query, _ = metadata_title(item["filename"])
                    if len(query) < 2:
                        return self.send_json({"error": "Enter at least two letters to search movie titles."}, 400)
                    cache_key = query.casefold()
                    now = time.time()
                    cached = self.server.metadata.get("searches", {}).get(cache_key)
                    if cached and not data.get("refresh") and now - cached.get("time", 0) < 6 * 60 * 60:
                        return self.send_json({"results": cached.get("results", []), "cached": True})
                    params = {"query": query, "include_adult": "false", "language": "en-US"}
                    result = tmdb_request("/search/multi", params)
                    matches = []
                    for movie in result.get("results", []):
                        if len(matches) >= 8:
                            break
                        media_type = movie.get("media_type")
                        if media_type not in ("movie", "tv"):
                            continue
                        title = movie.get("title") or movie.get("name") or movie.get("original_title") or movie.get("original_name")
                        if not title:
                            continue
                        release_date = movie.get("release_date") or movie.get("first_air_date", "")
                        matches.append({"id": movie.get("id"), "title": title,
                                        "type": media_type, "year": str(release_date)[:4],
                                        "overview": str(movie.get("overview", ""))[:1200],
                                        "rating": movie.get("vote_average"),
                                        "poster": movie.get("poster_path"), "backdrop": movie.get("backdrop_path")})
                    with self.server.metadata_lock:
                        self.server.metadata.setdefault("searches", {})[cache_key] = {"time": now, "results": matches}
                    self.save_metadata()
                    return self.send_json({"results": matches, "cached": False})
                movie_id = int(data.get("movieId", 0))
                if movie_id <= 0:
                    return self.send_json({"error": "Choose a movie search result."}, 400)
                media_type = "tv" if data.get("type") == "tv" else "movie"
                details = tmdb_request(f"/{media_type}/{movie_id}", {"language": "en-US", "append_to_response": "external_ids,credits,videos,release_dates,content_ratings"})
                credits = details.get("credits", {}) if isinstance(details.get("credits"), dict) else {}
                cast = [person for person in credits.get("cast", []) if isinstance(person, dict) and person.get("name")]
                if media_type == "movie":
                    cert_rows = [row for row in details.get("release_dates", {}).get("results", []) if isinstance(row, dict)]
                    cert_for = lambda row: next((str(entry.get("certification", "")).strip() for entry in row.get("release_dates", []) if isinstance(entry, dict) and str(entry.get("certification", "")).strip()), "")
                    cert_row = next((row for region in ("US", "GB", "CA", "AU") for row in cert_rows if row.get("iso_3166_1") == region and cert_for(row)), None)
                    certification = cert_for(cert_row) if cert_row else ""
                else:
                    cert_rows = [row for row in details.get("content_ratings", {}).get("results", []) if isinstance(row, dict)]
                    cert_row = next((row for region in ("US", "GB", "CA", "AU") for row in cert_rows if row.get("iso_3166_1") == region and str(row.get("rating", "")).strip()), None)
                    certification = str(cert_row.get("rating", "")).strip() if cert_row else ""
                trailers = [entry for entry in details.get("videos", {}).get("results", []) if isinstance(entry, dict) and entry.get("site") == "YouTube" and entry.get("key") and entry.get("type") in ("Trailer", "Teaser")]
                trailer = next((entry for entry in trailers if entry.get("type") == "Trailer" and entry.get("official")), None) or next((entry for entry in trailers if entry.get("type") == "Trailer"), None) or (trailers[0] if trailers else None)
                movie = {"metadataVersion": 2, "id": movie_id, "type": media_type,
                         "title": str(details.get("title") or details.get("name") or details.get("original_title") or details.get("original_name") or "")[:200],
                         "year": str(details.get("release_date") or details.get("first_air_date", ""))[:4],
                         "overview": str(details.get("overview", ""))[:3000],
                         "rating": details.get("vote_average"), "poster": details.get("poster_path"),
                         "backdrop": details.get("backdrop_path"),
                         "genres": [str(genre.get("name", "")) for genre in details.get("genres", []) if genre.get("name")][:8],
                         "certification": certification,
                         "certificationRegion": cert_row.get("iso_3166_1") if cert_row else "",
                         "runtime": details.get("runtime") if media_type == "movie" else None,
                         "seasons": details.get("number_of_seasons") if media_type == "tv" else None,
                         "voteCount": details.get("vote_count"),
                         "tagline": str(details.get("tagline", ""))[:300],
                         "cast": [{"name": str(person.get("name", ""))[:120], "character": str(person.get("character", ""))[:120], "profile": person.get("profile_path")} for person in cast[:8]],
                         "director": next((str(person.get("name", ""))[:120] for person in credits.get("crew", []) if isinstance(person, dict) and person.get("job") == "Director" and person.get("name")), "") if media_type == "movie" else "",
                         "trailer": ({"key": str(trailer.get("key", "")), "name": str(trailer.get("name", "Trailer"))[:160]} if trailer else None),
                         "imdbId": details.get("imdb_id") or details.get("external_ids", {}).get("imdb_id"), "source": "tmdb"}
                if not movie["title"]:
                    return self.send_json({"error": "TMDB returned incomplete movie details."}, 502)
                poster_data = download_tmdb_image(movie["poster"], "w500") if movie["poster"] else None
                backdrop_data = download_tmdb_image(movie["backdrop"], "w780") if movie["backdrop"] else None
                if poster_data:
                    TMDB_ART_DIR.mkdir(parents=True, exist_ok=True)
                    for old in TMDB_ART_DIR.glob(key + ".*"):
                        old.unlink(missing_ok=True)
                    ext, raw = poster_data
                    (TMDB_ART_DIR / (key + ext)).write_bytes(raw)
                if backdrop_data:
                    TMDB_BACKDROP_DIR.mkdir(parents=True, exist_ok=True)
                    for old in TMDB_BACKDROP_DIR.glob(key + ".*"):
                        old.unlink(missing_ok=True)
                    ext, raw = backdrop_data
                    (TMDB_BACKDROP_DIR / (key + ext)).write_bytes(raw)
                entry = {"signature": file_signature(item), "movie": movie}
                with self.server.metadata_lock:
                    self.server.metadata[key] = entry
                self.save_metadata()
                return self.send_json({"ok": True, "movie": movie, "hasPoster": bool(poster_data), "hasBackdrop": bool(backdrop_data)})
            except (TypeError, AttributeError, ValueError, UnicodeError, json.JSONDecodeError):
                return self.send_json({"error": "Invalid movie lookup request."}, 400)
            except RuntimeError as exc:
                status = 503 if "not configured" in str(exc) or "unavailable" in str(exc) or "rate limit" in str(exc) else 502
                return self.send_json({"error": str(exc)}, status)
        if path.startswith("/api/thumbnail/"):
            key = path.rsplit("/", 1)[-1]
            item = self.library.get(key)
            ctype = self.headers.get("Content-Type", "").split(";")[0].lower()
            ext = next((e for e, mime in IMAGE_TYPES.items() if mime == ctype), None)
            if not item or not ext or not body:
                return self.send_json({"error": "Choose a supported JPG, PNG, or WebP image for a library video."}, 400)
            if ctype == "image/jpeg" and not body.startswith(b"\xff\xd8\xff") or ctype == "image/png" and not body.startswith(b"\x89PNG\r\n\x1a\n") or ctype == "image/webp" and not (body.startswith(b"RIFF") and body[8:12] == b"WEBP"):
                return self.send_json({"error": "The selected file is not a valid image of that type."}, 400)
            CUSTOM_POSTER_DIR.mkdir(parents=True, exist_ok=True)
            for old in CUSTOM_POSTER_DIR.glob(key + ".*"):
                old.unlink(missing_ok=True)
            (CUSTOM_POSTER_DIR / (key + ext)).write_bytes(body)
            return self.send_json({"ok": True})
        if path.startswith("/api/poster-reset/") or path.startswith("/api/thumbnail-reset/"):
            key = path.rsplit("/", 1)[-1]
            if not self.library.get(key):
                return self.send_json({"error": "Video is no longer in the library."}, 404)
            for old in CUSTOM_POSTER_DIR.glob(key + ".*"):
                old.unlink(missing_ok=True)
            return self.send_json({"ok": True})
        if path == "/api/preferences":
            if self.headers.get("X-Profile-ID") != profile["id"]:
                return self.send_json({"error": "Profile changed or client outdated. Refresh and choose your profile again."}, 409)
            try:
                value = json.loads(body.decode("utf-8"))
                with self.server.profile_lock:
                    apply_profile_preferences(profile, value, valid_media_ids=self.library.items)
                self.save_profiles()
                return self.send_json({"ok": True})
            except (ValueError, UnicodeError):
                return self.send_json({"error": "Invalid preferences."}, 400)
        return self.send_error(404)

    def serve_static(self, name, mime):
        return self.serve_file(APP_DIR / name, mime)

    def serve_download(self, item):
        """Read only verified intervals; bounded wait without fabricating EOF/range size."""
        path=item['absolute'];manager=self.library.downloads;value=manager.get(path)
        if value is None:return self.serve_file(path,mimetypes.guess_type(logical_name(path.name))[0] or 'application/octet-stream',ranges=True)
        if value.complete:
            if path.stat().st_size!=value.total:return self.send_json({'error':'Download is finishing. Please retry.'},503)
            return self.serve_file(path,mimetypes.guess_type(logical_name(path.name))[0] or 'application/octet-stream',ranges=True)
        size=value.total;start,end,status=0,size-1,200
        match=re.fullmatch(r'bytes=(\d{0,19})-(\d{0,19})',self.headers.get('Range','').strip()) if self.command!='HEAD' else None
        if match and (match[1] or match[2]):
            if match[1]:start=int(match[1]);end=int(match[2]) if match[2] else size-1
            else:start=max(0,size-int(match[2]))
            if start>=size or end<start:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.send_header('Accept-Ranges','bytes');self.end_headers();return
            end=min(end,size-1);status=206
        if not manager.public(path).get('ready'):
            return self.send_json({'error':'Video not ready for playback yet.'},503)
        if not manager.slots.acquire(blocking=False):
            return self.send_json({'error':'Several downloads are being watched. Try again shortly.'},503)
        try:
            deadline=time.monotonic()+3
            while value.available_end(start)<=start and time.monotonic()<deadline:
                time.sleep(.25);value=manager.get(path)
                if value is None:break
            if value is not None and value.available_end(start)<=start:
                return self.send_json({'error':'Waiting for more video data.'},503)
            # BufferedReader can prefetch unverified holes and later return stale zeros.
            # Only this growing-file path uses raw reads; completed files stay unchanged.
            with path.open('rb', buffering=0) as stream:
                self.send_response(status);self.send_header('Content-Type','video/mp4')
                self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
                if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.send_header('Cache-Control','no-store');self.send_header('X-LocalCinema-Downloading','1');self.end_headers()
                if self.command=='HEAD':return
                at=start;deadline=time.monotonic()+25
                while at<=end:
                    value=manager.get(path)
                    stop=min(end+1,value.available_end(at) if value else size)
                    if stop<=at:
                        if time.monotonic()>=deadline:
                            self.close_connection=True;return # incomplete body, never false successful completion
                        time.sleep(.25);continue
                    stream.seek(at);chunk=stream.read(min(128*1024,stop-at))
                    if not chunk:self.close_connection=True;return
                    self.wfile.write(chunk);at+=len(chunk);deadline=time.monotonic()+25
        except (OSError,ConnectionError):
            self.close_connection=True
        finally:manager.slots.release()

    def discard_rejected_body(self):
        raw = self.headers.get('Content-Length', '')
        if not re.fullmatch(r'[0-9]{1,7}', raw):
            return
        remaining = int(raw)
        if not 0 < remaining <= 1024 * 1024:
            return
        # A TCP reset on close can discard the error response if input is unread.
        timeout = self.connection.gettimeout()
        deadline = time.monotonic() + .25
        try:
            while remaining:
                budget = deadline - time.monotonic()
                if budget <= 0:
                    break
                self.connection.settimeout(budget)
                received = self.rfile.read1(min(65536, remaining))
                if not received:
                    break
                remaining -= len(received)
        except OSError:
            pass
        finally:
            self.connection.settimeout(timeout)

    def upload_personal(self, query):
        self.close_connection = True
        raw_length = self.headers.get('Content-Length', '')
        length = int(raw_length) if re.fullmatch(r'[0-9]{1,16}', raw_length) else None
        profile = self.session_profile()
        if not profile or self.headers.get('X-Profile-ID') != profile['id']:
            self.discard_rejected_body()
            message = 'Your profile changed. Open Personal Media again.' if profile else 'Sign in to upload to Personal Media.'
            return self.send_json({'error': message}, 409 if profile else 401)
        try:
            params = urllib.parse.parse_qs(query, max_num_fields=20)
            filename = params.get('name', [''])[0]
            folder = params.get('folder', [''])[0]
            self.connection.settimeout(60)
            item = self.server.get_personal_store().import_file(profile['id'], self.rfile, length, filename,
                                                               self.headers.get('Content-Type', ''), folder)
            return self.send_json(item, 200 if item.get('duplicate') else 201)
        except personal_media.UploadError as error:
            return self.send_json({'error': str(error)}, error.status)
        except ValueError:
            return self.send_json({'error': 'Invalid media upload parameters.'}, 400)

    def serve_file(self, path: Path, mime: str, ranges=False, cache_ttl=0, download_name=None, revalidate=False):
        headers_sent = False
        try:
            # Open before sending success headers; stat and stream the same file handle.
            with path.open("rb", buffering=0) as f:
                stat = os.fstat(f.fileno())
                size = stat.st_size
                etag = f'"{stat.st_mtime_ns:x}-{size:x}"'
                modified = self.date_time_string(stat.st_mtime)
                if revalidate and self.headers.get('If-None-Match') == etag and not self.headers.get('Range'):
                    self.send_response(304)
                    self.send_header('ETag', etag)
                    self.send_header('Cache-Control', 'private, no-cache')
                    self.send_header('Vary', 'Cookie, X-Profile-ID')
                    self.end_headers()
                    return
                start, end, status = 0, size - 1, 200
                range_header = self.headers.get("Range") if ranges and self.command != "HEAD" else None
                if_range = self.headers.get("If-Range")
                if if_range and if_range not in (etag, modified):
                    range_header = None
                if range_header:
                    # Unsupported/malformed/multipart ranges are ignored (RFC 9110).
                    match = re.fullmatch(r"bytes=(\d{0,19})-(\d{0,19})", range_header.strip())
                    if match and (match.group(1) or match.group(2)):
                        if not match.group(1):
                            start = max(0, size - int(match.group(2)))
                        else:
                            start = int(match.group(1))
                            end = int(match.group(2)) if match.group(2) else size - 1
                        if start >= size or end < start:
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{size}")
                            self.send_header("Content-Length", "0")
                            self.send_header("Accept-Ranges", "bytes")
                            self.end_headers()
                            return
                        end = min(end, size - 1)
                        status = 206
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(max(0, end - start + 1)))
                self.send_header("Last-Modified", modified)
                self.send_header("ETag", etag)
                if ranges:
                    self.send_header("Accept-Ranges", "bytes")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                if download_name is not None:
                    name = urllib.parse.quote(download_name, safe='')
                    self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + name)
                if revalidate:
                    self.send_header('Cache-Control', 'private, no-cache')
                    self.send_header('Vary', 'Cookie, X-Profile-ID')
                else:
                    self.send_header("Cache-Control", f"private, max-age={cache_ttl}" if cache_ttl else "no-store")
                self.end_headers()
                headers_sent = True
                remaining = max(0, end - start + 1)
                if self.command == "HEAD" or not remaining:
                    return
                sent = self.write_file_body(f, start, remaining)
                if sent != remaining:
                    self.close_connection = True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except OSError:
            # Never append a second HTTP response to an interrupted media body.
            self.close_connection = True
            if not headers_sent and not self.wfile.closed:
                try:
                    self.empty_not_found()
                except OSError:
                    pass

    def write_file_body(self, source, offset, length):
        timeout = self.connection.gettimeout()
        self.connection.settimeout(30)
        try:
            if hasattr(os, 'sendfile') and length >= 256 * 1024 and not self.wbufsize:
                self.wfile.flush()
                return self.connection.sendfile(source, offset=offset, count=length)
            source.seek(offset)
            buffer = memoryview(bytearray(min(length, 256 * 1024)))
            remaining = length
            while remaining:
                read = source.readinto(buffer[:remaining])
                if not read:
                    break
                self.wfile.write(buffer[:read])
                remaining -= read
            return length - remaining
        finally:
            self.connection.settimeout(timeout)

    def empty_not_found(self):
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

def lan_addresses():
    """Read active IPv4 routes only; no network/firewall configuration changes."""
    candidates = []
    if os.name == "nt":
        script = r"""$ErrorActionPreference='Stop'
$rows = @([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object { $_.OperationalStatus -eq 'Up' } | ForEach-Object {
    $adapter = $_
    $properties = $adapter.GetIPProperties()
    $gateways = @($properties.GatewayAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' -and $_.Address.ToString() -ne '0.0.0.0' })
    if ($gateways.Count -gt 0) {
        foreach ($address in $properties.UnicastAddresses) {
            if ($address.Address.AddressFamily -eq 'InterNetwork') {
                $physical = $adapter.NetworkInterfaceType -in @('Ethernet','Wireless80211') -and ($adapter.Description -notmatch 'VPN|Virtual|Tunnel|TAP|Hyper-V|WireGuard')
                [pscustomobject]@{address=$address.Address.ToString(); name=$adapter.Name; physical=[bool]$physical; metric=0}
            }
        }
    }
})
ConvertTo-Json -InputObject $rows -Compress
"""
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
            rows = json.loads(result.stdout or "[]")
            if isinstance(rows, dict):
                rows = [rows]
            for row in sorted(rows, key=lambda r: (not r.get("physical", False), r.get("metric", 9999))):
                candidates.append((row["address"], row.get("name", "adapter")))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if not candidates:
        try:
            candidates = [(row[4][0], "host adapter") for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            pass
    found = []
    for address, name in candidates:
        try:
            ip = ipaddress.ip_address(address)
            if ip.version == 4 and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified) and address not in [v[0] for v in found]:
                found.append((address, name))
        except ValueError:
            continue
    return found


def startup_banner(host, port, root):
    print("\n  LOCALCINEMA\n  ----------------------------------------", flush=True)
    print(f"  Status    Ready | Port {port}")
    local = "localhost" if host in ("0.0.0.0", "127.0.0.1", "localhost") else host
    print(f"  This PC   http://{local}:{port}")
    addresses = lan_addresses() if host == "0.0.0.0" else ([(host, "bound adapter")] if host not in ("127.0.0.1", "localhost") else [])
    for index, (address, name) in enumerate(addresses):
        print(f"  {'LAN' if index == 0 else 'Other LAN':9} http://{address}:{port}  ({name})")
    if not addresses:
        print("  LAN       No active LAN address detected; check the network connection/bind address.")
    print(f"  Media     {root}\n  Ctrl+C to stop.\n", flush=True)


def diagnostic_report():
    path = os.environ.get("LOCALCINEMA_DIAGNOSTIC_FILE")
    if not path:
        return lambda *_: None
    stream = RotatingFileHandler(path, maxBytes=131072, backupCount=1, encoding="utf-8")
    logger = logging.getLogger("localcinema.server.events")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(stream)

    def report(level, message):
        logger.info(json.dumps({"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                "level": level, "message": message}))

    return report


def admin_command(server, action, value):
    """Control the owned backend from the server manager's private process files."""
    library = server.library
    fields = value if isinstance(value, dict) else {}
    if action == "status":
        with library.lock:
            pending = sum(not job.done() for _, job in library.thumbnail_jobs.values())
            result = {"items": len(library.items), "indexing": library.scan_state, "pending": pending}
        with server.transfer_lock:
            result["streamingDevices"] = len(server.transfers)
        store = getattr(server, "personal_store", None)
        result["activeImports"] = store.active_imports if store else 0
        return result
    if action == "rescan":
        def rescan():
            server.report("Info", "Main Library scan started.")
            try:
                library.scan()
                server.report("Info", "Main Library scan finished.")
            except OSError:
                pass  # The scan records a diagnostic and status.
        if library.scan_state != "Indexing media":
            library.scan_state = "Indexing media"
            threading.Thread(target=rescan, name="library-rescan", daemon=True).start()
        return None
    if action == "profiles":
        with server.profile_lock:
            return [{key: row[key] for key in ("id", "name")} for row in server.profile_data["profiles"]]
    if action.startswith("personal-"):
        owner = fields.get("profile")
        with server.profile_lock:
            owners = [row['id'] for row in server.profile_data['profiles']]
        shared_folders = owner == 'all' and action in ('personal-info', 'personal-folder')
        valid = shared_folders or owner in owners
        if not valid:
            raise ValueError("Choose an existing profile first.")
        store = server.get_personal_store()
        if action == "personal-info":
            return {'folders': personal_media.master_folders(DATA_DIR, owner),
                    'catalog': {} if shared_folders else store.view(owner),
                    'usage': None if shared_folders else store.usage(owner)}
        if action == "personal-folder":
            personal_media.configure_master(DATA_DIR, owner, fields.get('path'), fields.get('operation', 'replace'))
            for profile in owners if shared_folders else [owner]:
                store.invalidate(profile)
            server.report("Info", "A personal collection folder was updated.")
            return None
        if action == "personal-order":
            try:
                return store.manage(owner, {"action": "order", "folder": fields.get("folder", ""),
                                            "ids": fields.get("ids")})
            except personal_media.UploadError as error:
                raise ValueError(str(error)) from None
        if action == "personal-cache":
            return store.clear_cache(owner)
        if action == "personal-thumbnail":
            return admin_thumbnail(store.thumbnail(owner, fields.get("id")))
    if action == "main-list":
        with library.lock:
            items = [{"id": row["id"], "title": (row.get("movie") or {}).get("title") or row["name"],
                      "filename": row["filename"], "sequence": row.get("sequence")}
                     for row in library.ordered_items()]
        return sorted(items, key=lambda row: (row["sequence"] if row["sequence"] is not None else float("inf"),
                                               row["title"].casefold(), row["id"]))
    if action == "main-thumbnail":
        item = library.get(fields.get("id"))
        return admin_thumbnail(artwork_file(library.item_root(item), item) if item else None)
    if action == "main-order":
        ids = fields.get("ids")
        if not isinstance(ids, list) or len(ids) > 100000 or any(not isinstance(key, str) for key in ids):
            raise ValueError("Invalid media order.")
        if len(set(ids)) != len(ids):
            raise ValueError("Media can appear only once in the sequence.")
        with library.lock:
            if any(key not in library.items for key in ids):
                raise ValueError("The library changed. Reload the list and try again.")
            temporary = DATA_DIR / "library-order.pending"
            temporary.write_text(json.dumps(ids), encoding="utf-8")
            temporary.replace(DATA_DIR / "library-order.json")
            library.sequence = {key: index for index, key in enumerate(ids)}
        server.report("Info", "Main Library order was saved.")
        return None
    raise ValueError("Unknown server action.")


def admin_thumbnail(path):
    if path and path.suffix.lower() in IMAGE_TYPES and 0 < path.stat().st_size <= 256 * 1024:
        return "data:" + IMAGE_TYPES[path.suffix.lower()] + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return None


def main(stop_event=None, on_ready=None, on_start=None):
    parser = argparse.ArgumentParser(description="Local network media library")
    parser.add_argument("--media", default=os.environ.get("MEDIA_DIR", str(HOME_DIR)), help="Media directory (default: application folder)")
    parser.add_argument('--media-folder', action='append', default=[], help='Additional movie and TV folder (repeatable)')
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"), help="Bind address")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--verbose", action="store_true", help="Log all HTTP requests for troubleshooting")
    parser.add_argument("--no-discovery", action="store_true", help="Disable the LAN UDP discovery responder")
    args = parser.parse_args()
    root = Path(args.media).expanduser().resolve()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    library = Library(root, [Path(value).expanduser().resolve() for value in args.media_folder])
    library.report = diagnostic_report()
    try:
        order = json.loads((DATA_DIR / "library-order.json").read_text(encoding="utf-8"))
        if isinstance(order, list):
            library.sequence = {key: index for index, key in enumerate(order) if isinstance(key, str)}
    except (OSError, ValueError):
        pass
    if not any(folder.is_dir() for folder in library.roots):
        raise FileNotFoundError(f'Media folder does not exist: {root}')
    try:
        profile_data = normalize_profile_store(json.loads(PROFILES_FILE.read_text(encoding="utf-8"))) if PROFILES_FILE.is_file() else {"profiles": []}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise RuntimeError("Cannot read profiles.json. The original file was preserved; restore a backup before starting.") from exc
    for profile in profile_data["profiles"]:
        if isinstance(profile, dict):
            profile.pop("theme", None)
    if PROFILES_FILE.is_file():
        try:
            # Preserve recoverable records before any later save of normalized data.
            backup = PROFILES_FILE.with_suffix(".pre-upgrade.json")
            if not backup.exists():
                shutil.copy2(PROFILES_FILE, backup)
        except OSError:
            pass
    try:
        metadata = json.loads(METADATA_FILE.read_text(encoding="utf-8")) if METADATA_FILE.is_file() else {}
        if not isinstance(metadata, dict):
            metadata = {}
    except (OSError, ValueError):
        metadata = {}
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.verbose = args.verbose
    server.report = library.report
    server.library = library
    server.metadata = metadata
    server.metadata_lock = threading.RLock()
    library.metadata = metadata
    server.profile_data = profile_data
    server.profile_lock = threading.RLock()
    server.library.metadata = server.metadata
    identity_file = DATA_DIR / "server-id"
    server_id = identity_file.read_text(encoding="ascii").strip() if identity_file.is_file() else ""
    if not re.fullmatch(r"[a-f0-9]{32}", server_id):
        server_id = uuid.uuid4().hex
        identity_file.write_text(server_id, encoding="ascii")
    server.server_id = server_id
    server.display_name = os.environ.get("LOCALCINEMA_SERVER_NAME", "LocalCinema")
    server.device_type = "computer" if on_start else "server"
    discovery = None
    if not args.no_discovery and args.host not in ('127.0.0.1', 'localhost'):
        try:
            discovery = DiscoveryResponder(args.host, server.server_port, server_id,
                                           identity=lambda: (server.display_name, server.device_type))
            discovery.start()
        except OSError:
            server.report("Warning", "LAN discovery could not bind. Manual connection remains available.")
            print("Automatic TV discovery is unavailable; saved/manual server addresses still work.", flush=True)
    threading.Thread(target=startup_banner, args=(args.host, args.port, root),
                     name='startup-banner', daemon=True).start()
    if stop_event is not None:
        def desktop_shutdown():
            stop_event.wait()
            server.shutdown()
        threading.Thread(target=desktop_shutdown, name="desktop-shutdown", daemon=True).start()
    try:
        if on_start is not None:
            on_start(server)
        if on_ready is not None:
            on_ready()
        server.report("Info", f"Server listening on port {server.server_port}.")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down LocalCinema...")
    finally:
        server.report("Info", "Server stopped.")
        if discovery:
            discovery.close()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"\nLocalCinema could not start: {exc}", flush=True)
        if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 10048:
            print("Port is already in use. Stop the other server or choose another port.", flush=True)
        raise SystemExit(1)
