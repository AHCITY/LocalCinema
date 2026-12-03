"""Inspect built artifacts and exercise the frozen backend; no physical devices."""
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Manager,verify_server
from PyInstaller.archive.readers import CArchiveReader
root=Path(__file__).resolve().parents[2];out=root/'desktop/dist/windows'
client=out/'LocalCinema/LocalCinema.exe';server=out/'LocalCinema.Server/LocalCinema.Server.exe'
archive=CArchiveReader(str(client)).open_embedded_archive('PYZ.pyz')
for name in ('core','server','tray','tray_linux','compatibility','downloads','progressive','lan_discovery'):
    assert name not in archive.toc,name
assert not (client.parent/'_internal/server').exists()
assert not (client.parent/'_internal/ui/index.html').exists()
for folder,names in [(client.parent,['client.html','client.js','style.css']),(server.parent,['index.html','server.js','style.css'])]:
    for name in names:
        assert (folder/'_internal/ui'/name).read_bytes()==(root/'desktop/ui'/name).read_bytes(),name
assert (server.parent/'_internal/server/app.js').read_bytes()==(root/'server/app.js').read_bytes()
results=['Client archive excludes backend/admin modules and assets','Both bundles contain byte-identical current UI assets']
with tempfile.TemporaryDirectory() as folder:
    home=Path(folder)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    manager=Manager(home,command=[str(server)])
    manager.save({'media':str(root/'server/.qa/media'),'port':port})
    try:
        manager.start();url='http://127.0.0.1:'+str(port)
        for _ in range(100):
            try:verify_server(url);break
            except (OSError,ValueError):time.sleep(.15)
        else:raise AssertionError((home/'server.log').read_text())
        results.append('Frozen server starts independently with bundled Python/backend')
        from http.cookiejar import CookieJar
        opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        request=urllib.request.Request(url+'/api/profile/setup',data=json.dumps({'name':'Package QA','pin':'1234','avatar':'fox'}).encode(),headers={'Content-Type':'application/json'})
        with opener.open(request) as r:assert r.status==200
        with opener.open(url+'/api/library') as r:catalog=json.load(r)['videos']
        key=next(i['id'] for i in catalog if i['name']=='Classic')
        request=urllib.request.Request(url+'/media/'+key,headers={'Range':'bytes=100-199'})
        with opener.open(request) as r:assert r.status==206;assert len(r.read())==100
        with opener.open(url+'/vendor/videojs/v10/video.js') as r:assert r.status==200
        results.append('Frozen backend serves profiles, catalog, local player assets and HTTP 206 seeking')
    finally:manager.close()
    assert not manager.running
    results.append('Frozen backend exits through its owned stop signal')
print(json.dumps({'passed':results},indent=2))
