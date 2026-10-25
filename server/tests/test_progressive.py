"""Synthetic files and fake verified-piece provider; no real torrents or user media."""
import http.client
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import server
from downloads import Availability, Downloads, piece_ranges, logical_name, bencode, bdecode
from progressive_mp4 import inspect

class Provider:
    def __init__(self):self.entries={};self.logged=False
    def snapshot(self):return dict(self.entries)

class Pieces(unittest.TestCase):
    def test_offsets_and_holes(self):
        self.assertEqual(piece_ranges(3,15,8,[2,0,2]),((0,5),(13,15)))
        self.assertEqual(piece_ranges(3,15,8,[2,2,2]),((0,15),))
        self.assertEqual(piece_ranges(3,15,8,[1,2,0]),((5,13),))
    def test_bencode_and_stable_names(self):
        value={b'info':{b'piece length':16,b'files':[{b'length':17},{b'length':5}]}}
        self.assertEqual(bdecode(bencode(value)),value)
        self.assertEqual(logical_name('film.mp4.!qB'),'film.mp4')
        self.assertEqual(logical_name('film.mp4'),'film.mp4')
    def test_unverified_preallocation_and_fdm(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'film.mp4'
            with p.open('wb') as f:f.seek(1024*1024);f.write(b'\0')
            manager=Downloads(roots=[folder])
            self.assertFalse(manager.public(p)['ready'])
            self.assertEqual(manager.get(p).verified,0)
            q=p.with_name('film.mp4.fdmdownload');p.rename(q)
            self.assertFalse(Downloads().public(q)['ready'])
    def test_qbittorrent_export_offsets_and_checking_states(self):
        import hashlib, os
        from downloads import QBit
        with tempfile.TemporaryDirectory() as folder:
            info={b'name':b'collection',b'piece length':8,b'pieces':b'x'*60,b'files':[{b'length':3,b'path':[b'a.txt']},{b'length':15,b'path':[b'film.mp4']}]}
            key=hashlib.sha1(bencode(info)).hexdigest()
            torrent={'hash':key,'save_path':folder,'state':'downloading'}
            qb=QBit('http://127.0.0.1:8080')
            calls=[]
            def request(endpoint,params=None,raw=False):
                calls.append(endpoint)
                return {'torrents/info':[torrent],'torrents/files':[{'index':1,'name':'collection/film.mp4','size':15,'piece_range':[0,2]}],'torrents/export':bencode({b'info':info}),'torrents/pieceStates':[2,0,2]}[endpoint]
            qb.request=request
            path=os.path.normcase(str(Path(folder)/'collection/film.mp4'))
            self.assertEqual(qb.snapshot()[path].ranges,((0,5),(13,15)))
            torrent['state']='checkingDL'
            self.assertEqual(qb.snapshot()[path].verified,0)
            self.assertTrue(all(x in ('torrents/info','torrents/files','torrents/export','torrents/pieceStates') for x in calls))
            qb.metadata.clear();torrent['state']='downloading';torrent['hash']='f'*40
            self.assertEqual(qb.snapshot()[path].verified,0)

    def test_provider_failure_closes_known_file(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'film.mp4';p.write_bytes(b'x'*100)
            provider=Provider();provider.entries[str(p)]=Availability(100,((0,100),),complete=True)
            # Windows canonical paths use normcase.
            import os
            provider.entries={os.path.normcase(k):v for k,v in provider.entries.items()}
            manager=Downloads(provider,ttl=0);self.assertTrue(manager.get(p).complete)
            provider.snapshot=lambda:(_ for _ in ()).throw(OSError('offline'))
            self.assertFalse(manager.get(p).complete)

@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed for synthetic container checks')
class GrowingHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.file=cls.root/'sample.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine=frequency=220:sample_rate=44100','-t','12','-c:v','libx264','-preset','ultrafast','-g','12','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(cls.file)],check=True)
        cls.data=cls.file.read_bytes();cls.size=len(cls.data)
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);cls.http.library=server.Library(cls.root);cls.http.library.ffmpeg=None
        cls.provider=Provider();cls.manager=Downloads(cls.provider,roots=[cls.root],ttl=.05);cls.http.library.downloads=cls.manager
        cls.http.profile_data={'profiles':[{'id':'1'*32,'name':'Test','progress':{},'recent':{},'settings':{}}]}
        cls.http.profile_lock=threading.RLock();cls.http.session_lock=threading.RLock();cls.http.sessions={};cls.http.login_attempts={}
        cls.original_session=server.Handler.session_profile
        server.Handler.session_profile=lambda self:self.profile_data['profiles'][0]
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join();server.Handler.session_profile=cls.original_session;cls.tmp.cleanup()
    def setUp(self):
        self.file.write_bytes(self.data);self.set_ranges(((0,self.size),),True);self.http.library.scan();self.key=next(iter(self.http.library.items))
    def set_ranges(self,ranges,complete=False):
        import os
        self.provider.entries={os.path.normcase(str(self.file)):Availability(self.size,ranges,'downloading',complete)};self.manager.next=0
    def get(self,start,end,read=True):
        c=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=6)
        c.request('GET','/media/'+self.key,headers={'Range':f'bytes={start}-{end}'})
        r=c.getresponse();body=r.read() if read else b'';result=(r.status,dict(r.getheaders()),body);c.close();return result
    def test_complete_range(self):
        status,headers,body=self.get(25,1023);self.assertEqual(status,206);self.assertEqual(body,self.data[25:1024]);self.assertEqual(headers['Content-Length'],'999')
    def test_growing_pause_resume_multiple_clients(self):
        split=self.size//2;self.set_ranges(((0,split),));self.file.write_bytes(self.data[:split]+b'\0'*(self.size-split))
        seconds=inspect(self.file,self.manager.get(self.file));self.assertGreater(seconds,2);self.assertLess(seconds,12)
        def advance():
            time.sleep(.7)
            with self.file.open('r+b') as f:f.seek(split);f.write(self.data[split:]);f.flush()
            self.set_ranges(((0,self.size),),True)
        writer=threading.Thread(target=advance);writer.start()
        with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:self.get(0,self.size-1),range(3)))
        writer.join()
        for status,headers,body in results:self.assertEqual(status,206);self.assertEqual(body,self.data)
        self.assertTrue(self.manager.public(self.file)['complete'])
    def test_seek_beyond_download_is_retryable_not_416(self):
        self.set_ranges(((0,self.size//2),));status,headers,body=self.get(self.size-50,self.size-1)
        self.assertEqual(status,503);self.assertEqual(headers['Retry-After'],'3')
        self.assertEqual(self.get(self.size+1,self.size+9)[0],416)
    def test_missing_metadata_and_unsupported_container(self):
        self.set_ranges(((self.size//2,self.size),));self.assertFalse(self.manager.public(self.file)['ready'])
        self.assertEqual(self.get(0,1024)[0],503)
        self.set_ranges(((0,self.size//2),));mkv=self.root/'other.mkv';mkv.write_bytes(self.data)
        with self.assertRaises(ValueError):inspect(mkv,self.manager.get(self.file))
        mkv.unlink()
    def test_holes_are_not_sent(self):
        split=self.size//2;self.set_ranges(((0,split),(self.size-100,self.size)))
        self.assertFalse(self.manager.get(self.file).covers(split,split+1))
        self.assertEqual(self.get(0,1023)[2],self.data[:1024])
        self.assertEqual(self.get(split,split+10)[0],503)
    def test_temporary_rename_keeps_id(self):
        target=self.file.with_name('sample.mp4.!qB');self.file.rename(target)
        try:
            self.http.library.scan();self.assertIn(self.key,self.http.library.items)
        finally:target.rename(self.file)
        self.http.library.scan();self.assertIn(self.key,self.http.library.items)

if __name__=='__main__':unittest.main()
