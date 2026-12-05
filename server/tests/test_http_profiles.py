"""HTTP regressions using only isolated temporary data and synthetic media."""
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import quote
import server


class HTTPProfiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        root = Path(cls.temp.name)
        media = root / 'media'
        media.mkdir()
        (media / 'sample.mp4').write_bytes(bytes(range(256))*8)
        cls.patches = [patch.object(server, 'DATA_DIR', root), patch.object(server, 'PROFILES_FILE', root/'profiles.json'), patch.object(server, 'PREFS_FILE', root/'legacy.json')]
        for p in cls.patches: p.start()
        cls.http = server.ThreadingHTTPServer(('127.0.0.1',0), server.Handler)
        cls.http.library = server.Library(media)
        cls.http.library.ffmpeg = None
        cls.http.library.scan()
        cls.media_id = next(iter(cls.http.library.items))
        cls.http.profile_data = {'profiles':[]}
        cls.http.profile_lock = threading.RLock()
        cls.http.session_lock = threading.RLock()
        cls.http.sessions = {}
        cls.http.login_attempts = {}
        cls.thread = threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown(); cls.http.server_close(); cls.thread.join()
        for p in reversed(cls.patches): p.stop()
        cls.temp.cleanup()

    def request(self,path,body=None,cookie=None,owner=None,extra=None,method=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=5)
        headers={'Content-Type':'application/json',**(extra or {})}
        if cookie: headers['Cookie']=cookie
        if owner: headers['X-Profile-ID']=owner
        conn.request(method or ('POST' if body is not None else 'GET'),path,json.dumps(body) if body is not None else None,headers)
        response=conn.getresponse(); raw=response.read(); status=response.status; h=dict(response.getheaders()); conn.close()
        return status,h,json.loads(raw) if raw and 'application/json' in h.get('Content-Type','') else raw

    def test_sessions_reload_stale_writes_and_byte_ranges(self):
        users=[]
        for i in range(3):
            status,headers,data=self.request('/api/profile/setup' if not i else '/api/profile/create',{'name':f'Test {i}','pin':'1234','avatar':['fox','panda','cat'][i]},cookie=users[-1][1] if users else None)
            self.assertEqual(status,200)
            owner=data['id']; cookie=headers['Set-Cookie'].split(';')[0];users.append((owner,cookie))
            status,_,_=self.request('/api/preferences',{'progressItem':{'id':self.media_id,'seconds':[17,43,81][i],'duration':[120,180,240][i]},'currentId':self.media_id,'settings':{'volume':[.2,.5,.8][i],'fitMode':['fit','crop','stretch'][i]}},cookie,owner)
            self.assertEqual(status,200)
        for _ in range(3):
            for i,(owner,cookie) in enumerate(users):
                status,_,data=self.request('/api/preferences',cookie=cookie,owner=owner)
                self.assertEqual(status,200)
                self.assertEqual(data['profileId'],owner)
                self.assertEqual(data['durations'],{self.media_id:[120,180,240][i]})
                self.assertEqual(data['progress'],{self.media_id:[17,43,81][i]})
                self.assertEqual(data['settings'],{'volume':[.2,.5,.8][i],'fitMode':['fit','crop','stretch'][i]})
        # Cookie switched in another tab: old tab's pending write must be rejected.
        status,_,_=self.request('/api/preferences',{'settings':{'volume':0}},users[1][1],users[0][0])
        self.assertEqual(status,409)
        self.assertEqual(self.request('/api/preferences',cookie=users[1][1],owner=users[0][0])[0],409)
        self.assertEqual(self.request('/api/preferences',{'settings':{'volume':0}},users[0][1])[0],409)
        self.assertEqual(self.request('/api/preferences', {'settings':{'volume':0}}, users[0][1], users[0][0],
                                      extra={'Origin':'http://127.0.0.1:1'})[0], 403)
        self.assertEqual(self.request('/api/preferences')[0],401)
        # Persistence through process-like reload, without sharing mutable dictionaries.
        self.http.profile_data=server.normalize_profile_store(json.loads(server.PROFILES_FILE.read_text()))
        for i,(owner,cookie) in enumerate(users):
            data=self.request('/api/preferences',cookie=cookie,owner=owner)[2]
            self.assertEqual(data['settings']['volume'],[.2,.5,.8][i])
            self.assertEqual(data['durations'],{self.media_id:[120,180,240][i]})
            self.assertEqual(data['progress'][self.media_id],[17,43,81][i])
        owner,cookie=users[0]
        status,h,body=self.request('/media/'+self.media_id,cookie=cookie,extra={'Range':'bytes=64-127'})
        self.assertEqual(status,206);self.assertEqual(h['Content-Range'],'bytes 64-127/2048');self.assertEqual(body,bytes(range(64,128)))
        self.assertEqual(self.request('/media/'+self.media_id,cookie=cookie,extra={'Range':'bytes=3000-'})[0],416)
        path='/media/'+self.media_id
        for value, expected in [('bytes=-128',bytes(range(128,256))),('bytes=2000-',(bytes(range(256))*8)[2000:]),('bytes=2000-9999',(bytes(range(256))*8)[2000:])]:
            code,headers,raw=self.request(path,cookie=cookie,extra={'Range':value})
            self.assertEqual(code,206);self.assertEqual(raw,expected)
            self.assertEqual(int(headers['Content-Length']),len(raw))
        for value in ['bytes=2048-','bytes=3-1','bytes=-0']:
            code,headers,raw=self.request(path,cookie=cookie,extra={'Range':value})
            self.assertEqual(code,416);self.assertEqual(headers['Content-Range'],'bytes */2048');self.assertEqual(raw,b'')
        for value in ['nonsense','bytes=0-1,4-5','items=0-4','bytes=-']:
            self.assertEqual(self.request(path,cookie=cookie,extra={'Range':value})[0],200)
        code,headers,raw=self.request(path,cookie=cookie,method='HEAD',extra={'Range':'bytes=0-2'})
        self.assertEqual(code,200);self.assertEqual(raw,b'');self.assertEqual(headers['Content-Length'],'2048')
        self.assertEqual(self.request(path,cookie=cookie,extra={'Range':'bytes=0-2','If-Range':headers['ETag']})[0],206)
        self.assertEqual(self.request(path,cookie=cookie,extra={'Range':'bytes=0-2','If-Range':'"old"'})[0],200)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda i:self.request(path,cookie=cookie,extra={'Range':f'bytes={i*16}-{i*16+15}'}),range(16)))
        for i,(code,headers,raw) in enumerate(results):
            self.assertEqual(code,206);self.assertEqual(raw,bytes(range(i*16,i*16+16)))
        # Opt-in copies share the same protected range delivery and logical history ID.
        self.assertEqual(self.request('/api/compatibility/'+self.media_id)[0],401)
        item=self.http.library.get(self.media_id)
        folder=server.DATA_DIR/'compatible';folder.mkdir()
        payload=b'compatible-fixture'*32
        (folder/(self.media_id+'.mp4')).write_bytes(payload)
        (folder/(self.media_id+'.json')).write_text(json.dumps({'signature':server.file_signature(item),'bytes':len(payload)}))
        self.assertTrue(self.request('/api/compatibility/'+self.media_id,cookie=cookie)[2]['ready'])
        code,headers,raw=self.request(path+'?compatible=1',cookie=cookie,extra={'Range':'bytes=3-17'})
        self.assertEqual(code,206);self.assertEqual(raw,payload[3:18]);self.assertEqual(headers['Content-Type'],'video/mp4')
        self.assertEqual(self.request(path+'?compatible=1',cookie=cookie,extra={'Range':'bytes=99999-'})[0],416)
        self.assertEqual(self.request(path,method='HEAD')[0],401)
        self.request('/api/preferences',{'progressItem':{'id':self.media_id,'seconds':0}},cookie,owner)
        self.assertEqual(self.request('/api/preferences',cookie=cookie,owner=owner)[2]['progress'],{})

        name = 'Family clip ñ.mp4'
        route = '/api/personal?name=' + quote(name)
        payload = bytes(range(256)) * 2048

        def upload(active_cookie, profile_id, data=payload, url=route):
            conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
            headers = {'X-Profile-ID': profile_id, 'Content-Type': 'video/mp4'}
            if active_cookie:
                headers['Cookie'] = active_cookie
            conn.request('POST', url, data, headers)
            response = conn.getresponse()
            value = json.loads(response.read())
            conn.close()
            return response.status, value

        self.assertEqual(upload(None, owner)[0], 401)
        self.assertEqual(upload(users[1][1], owner)[0], 409)
        self.assertEqual(upload(cookie, owner, b'')[0], 400)
        with self.assertRaisesRegex(server.personal_media.UploadError, 'ended early'):
            server.personal_media.receive(server.DATA_DIR, owner, io.BytesIO(b'short'), 300, name, 'video/mp4')
        self.assertEqual(self.request('/api/personal', cookie=cookie)[2]['items'], [])
        with ThreadPoolExecutor(max_workers=2) as pool:
            copies = list(pool.map(lambda _: upload(cookie, owner), range(2)))
        self.assertEqual(sorted(code for code, _ in copies), [200, 201])
        first = next(entry for code, entry in copies if code == 201)
        second = next(entry for code, entry in copies if code == 200)
        self.assertEqual(first['id'], second['id'])
        self.assertTrue(second['duplicate'])
        self.assertEqual(first['name'], name)
        path = '/personal-file/' + first['id']
        self.assertEqual(self.request(path, cookie=users[1][1])[0], 404)
        self.assertEqual(self.request(path, cookie=cookie, owner=users[1][0])[0], 404)
        code, headers, content = self.request(path, cookie=cookie, extra={'Range': 'bytes=10-19'})
        self.assertEqual((code, headers['Content-Type'], content), (206, 'video/mp4', payload[10:20]))
        code, headers, content = self.request(path+'?download=1', cookie=cookie)
        self.assertEqual((code, content), (200, payload))
        self.assertIn(quote(name), headers['Content-Disposition'])
        action = {'action': 'rename', 'id': first['id'], 'title': 'Family holiday'}
        self.assertEqual(self.request('/api/personal/manage', action, cookie=cookie)[0], 409)
        self.assertEqual(self.request('/api/personal/manage', action, cookie=users[1][1], owner=users[1][0])[0], 404)
        self.assertEqual(self.request('/api/personal/manage', action, cookie=cookie, owner=owner)[0], 200)
        self.assertEqual(self.request('/api/personal', cookie=cookie)[2]['items'][0]['title'], 'Family holiday')
        _, vector = upload(cookie, owner, b'<svg>fixture</svg>', '/api/personal?name=vector.svg')
        self.assertFalse(vector['preview'])
        self.assertEqual(self.request('/personal-file/'+vector['id'], cookie=cookie)[1]['Content-Type'], 'application/octet-stream')
        self.assertEqual(len(self.request('/api/library', cookie=cookie)[2]['videos']), 1)


if __name__=='__main__': unittest.main()
