"""Download unmodified Microsoft prerequisites and verify Authenticode on Windows."""
import json
from pathlib import Path
import subprocess
import urllib.request

root = Path(__file__).resolve().parent / 'build/prerequisites'
root.mkdir(parents=True, exist_ok=True)
urls = {
    'MicrosoftEdgeWebview2Setup.exe': 'https://go.microsoft.com/fwlink/p/?LinkId=2124703',
    'NDP48-Web.exe': 'https://go.microsoft.com/fwlink/?LinkId=2085155',
}
for name, url in urls.items():
    target = root / name
    urllib.request.urlretrieve(url, target)
    # Path passed as data using an environment variable, never shell interpolation.
    import os
    env = {**os.environ, 'LC_VERIFY_FILE': str(target)}
    command = '$s=Get-AuthenticodeSignature -LiteralPath $env:LC_VERIFY_FILE; if ($s.Status -ne "Valid" -or $s.SignerCertificate.Subject -notlike "*Microsoft Corporation*") { exit 1 }'
    subprocess.run(['powershell.exe', '-NoProfile', '-Command', command], env=env, check=True)
    print(name, target.stat().st_size, 'Microsoft signature verified')
(root / 'sources.json').write_text(json.dumps(urls, indent=2))
