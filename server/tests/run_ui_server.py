"""Isolated manual/browser QA server. Never reads production profiles or TMDB keys."""
import sys
import os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as app
import hashlib
import json
import subprocess
import threading
import shutil

default_root = (app.APP_DIR / ('.qa/partial' if os.getenv('LC_QA_PARTIAL') == '1' else '.qa')).resolve()
root = (default_root / os.getenv('LC_QA_INSTANCE', '')).resolve()
if not root.is_relative_to(default_root):
    raise ValueError('QA data must stay inside the fixture directory')
media = root / 'media'
media.mkdir(parents=True, exist_ok=True)
app.DATA_DIR = root / 'data'
app.DATA_DIR.mkdir(exist_ok=True)
for name, leaf in [('THUMB_DIR','thumbnails'), ('CUSTOM_POSTER_DIR','posters'), ('TMDB_ART_DIR','art'), ('TMDB_BACKDROP_DIR','backdrops')]:
    setattr(app, name, app.DATA_DIR / leaf)
for name, leaf in [('PROFILES_FILE','profiles.json'), ('PREFS_FILE','preferences.json'), ('METADATA_FILE','metadata.json')]:
    setattr(app, name, app.DATA_DIR / leaf)
for name, size in [('Wide','960x540'), ('Classic','640x480'), ('Portrait','360x640')]:
    path = media / (name + '.mp4')
    if not path.exists():
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc2=size={size}:rate=12','-f','lavfi','-i','sine=frequency=220:sample_rate=44100,volume=0.01','-t','120','-c:v','libx264','-preset','ultrafast','-crf','35','-g','12','-keyint_min','12','-sc_threshold','0','-pix_fmt','yuv420p','-c:a','aac','-b:a','64k','-shortest','-movflags','+faststart',str(path)], check=True)
if os.getenv('LC_QA_ANDROID_PERSONAL') == '1':
    for number, filter_name in enumerate(('smptebars', 'testsrc2', 'smptehdbars'), 1):
        path = media / f'Personal QA {number}.mp4'
        if not path.exists():
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'{filter_name}=size=320x180:rate=12',
                            '-f', 'lavfi', '-i', f'sine=frequency={220 + number}:sample_rate=44100,volume=0.01',
                            '-t', '6', '-c:a', 'aac', '-b:a', '64k', '-shortest',
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-profile:v', 'baseline', '-crf', '35',
                            '-pix_fmt', 'yuv420p', '-g', '12', '-keyint_min', '12', '-sc_threshold', '0', '-movflags', '+faststart',
                            str(path)], check=True)
profiles = []
for index, name in enumerate(['QA Amber','QA Blue','QA Coral']):
    salt = bytes([index+1])*16
    profiles.append({'id':f'{index+1:032x}', 'name':name, 'avatar':['fox','panda','cat'][index], 'pin_salt':salt.hex(), 'pin_hash':hashlib.pbkdf2_hmac('sha256',b'1234',salt,app.PIN_ITERATIONS).hex(), 'progress':{}, 'recent':{}, 'settings':{'volume':[.25,.6,.9][index], 'fitMode':['fit','crop','stretch'][index]}})
# Optional, loopback-only progressive playback fixture. Never enabled by production.
from downloads import Downloads, Availability
class QAHandler(app.Handler):
    failed_player_asset=False
    def do_GET(self):
        if os.getenv('LC_QA_FAIL_PLAYER_ONCE')=='1' and self.path.startswith('/vendor/videojs/v10/global.css') and not QAHandler.failed_player_asset:
            QAHandler.failed_player_asset=True
            return self.send_error(503,'Synthetic player asset outage')
        return super().do_GET()
    def do_POST(self):
        if os.getenv('LC_QA_PARTIAL')=='1' and self.path.startswith('/qa/partial?'):
            from urllib.parse import parse_qs,urlsplit
            percent=max(0,min(100,int(parse_qs(urlsplit(self.path).query)['percent'][0])))
            n=len(self.server.partial_data)*percent//100
            with self.server.partial_path.open('wb') as f:
                f.write(self.server.partial_data[:n]);f.truncate(len(self.server.partial_data))
            value=Availability(len(self.server.partial_data),((0,n),) if n else (), 'downloading', percent==100)
            self.server.pieces.entries={os.path.normcase(str(self.server.partial_path)):value}
            self.server.library.downloads.next=0
            self.server.library.scan()
            return self.send_json({'ok':True,'percent':percent})
        return super().do_POST()
http = app.ThreadingHTTPServer(('127.0.0.1',int(os.getenv('LC_QA_PORT','8766'))),QAHandler)
http.server_id = 'a' * 32
http.library = app.Library(media)
http.metadata = {}
http.library.metadata = {}
if os.getenv('LC_QA_PARTIAL')=='1':
    from test_progressive import Provider
    fixture=root/'fixture.mp4'
    if not fixture.exists():
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine=frequency=220:sample_rate=44100,volume=0.01','-t','12','-c:v','libx264','-preset','ultrafast','-g','12','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(fixture)],check=True)
    http.partial_data=fixture.read_bytes();http.partial_path=media/'Downloading.mp4.part'
    http.partial_path.write_bytes(b'');http.pieces=Provider()
    http.pieces.entries={os.path.normcase(str(http.partial_path)):Availability(len(http.partial_data))}
    http.library.downloads=Downloads(http.pieces,ttl=.2)
http.library.scan()
# Optional visual fixture: reuse already cached public TMDB artwork, never user
# profiles or external API calls. Synthetic videos remain the playback sources.
if '--showcase' in sys.argv:
    production = Path(os.getenv('LC_QA_ART_DIR', str(app.APP_DIR / '.media_server_data')))
    metadata_path = production / 'metadata.json'
    saved_metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.exists() else {}
    samples = [(key, row['movie']) for key, row in saved_metadata.items()
               if isinstance(row, dict) and isinstance(row.get('movie'), dict)
               and (production / 'tmdb_backdrops' / (key+'.jpg')).exists()]
    for item, (key, movie) in zip([v for v in http.library.items.values() if not v.get('download') or v['download'].get('complete')], samples):
        http.metadata[item['id']] = {'signature':app.file_signature(item), 'movie':{**movie,'metadataVersion':2}}
        for source, destination in [('tmdb_backdrops',app.TMDB_BACKDROP_DIR),('tmdb_artwork',app.TMDB_ART_DIR)]:
            original = production / source / (key+'.jpg')
            if original.exists():
                destination.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(original,destination/(item['id']+'.jpg'))
    http.library.metadata = http.metadata
    http.library.scan()
http.metadata_lock = threading.RLock()
http.profile_data = app.normalize_profile_store(json.loads(app.PROFILES_FILE.read_text())) if app.PROFILES_FILE.exists() else {'profiles':profiles}
http.profile_lock = threading.RLock()
http.session_lock = threading.RLock()
http.sessions = {}
http.login_attempts = {}
print('QA only: http://127.0.0.1:%s — profiles QA Amber/Blue/Coral, PIN 1234' % http.server_port,flush=True)
try:
    http.serve_forever()
finally:
    http.server_close()
