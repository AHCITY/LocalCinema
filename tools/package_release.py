"""Package only Git-tracked public source; never include runtime state or signing keys."""
from pathlib import Path
import hashlib, subprocess, shutil, zipfile
root=Path(__file__).resolve().parents[1]
out=root/'release';out.mkdir(exist_ok=True)
files=subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
zip_path=out/'LocalCinema-Server-v1.2.0.zip'
with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as archive:
 for name in files:
  if not name:continue
  if name.startswith(('server/','docs/licenses/')) or name in ('README.md','LICENSE','THIRD_PARTY_NOTICES.md','CHANGELOG.md','docs/PROGRESSIVE.md','docs/VERIFICATION.md'):
   archive.write(root/name,'LocalCinema-Server/'+name)
apk=out/'LocalCinema-TV-v1.2.0-debug.apk'
shutil.copy2(root/'android/dist/LocalCinema-TV-debug.apk',apk)
(out/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in [zip_path,apk]),encoding='utf-8')
for p in [zip_path,apk]:print(p.name,p.stat().st_size)
