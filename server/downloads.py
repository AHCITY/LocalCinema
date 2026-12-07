"""Read-only, opt-in download availability. File size is never a piece map."""
from __future__ import annotations
import hashlib
import http.cookiejar
import ipaddress
import json
import os
import socket
import struct
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

TEMP_SUFFIXES = ('.!qb', '.part', '.partial', '.fdmdownload', '.crdownload', '.download')

def logical_name(name):
    for suffix in TEMP_SUFFIXES:
        if name.lower().endswith(suffix):
            return name[:-len(suffix)]
    return name

def bdecode(data):
    """Bounded parser for exported v1/hybrid torrent metadata, never executes data."""
    pos = 0
    def read(depth=0):
        nonlocal pos
        if depth > 32 or pos >= len(data): raise ValueError('Invalid torrent')
        lead = data[pos:pos+1]
        if lead == b'i':
            end=data.index(b'e',pos);value=int(data[pos+1:end]);pos=end+1;return value
        if lead in (b'l',b'd'):
            pos+=1;value=[] if lead==b'l' else {}
            while data[pos:pos+1]!=b'e':
                item=read(depth+1)
                if lead==b'l':value.append(item)
                else:value[item]=read(depth+1)
            pos+=1;return value
        end=data.index(b':',pos);size=int(data[pos:end]);pos=end+1
        if size<0 or pos+size>len(data):raise ValueError('Invalid torrent')
        value=data[pos:pos+size];pos+=size;return value
    value=read()
    if pos!=len(data):raise ValueError('Trailing torrent data')
    return value

def bencode(value):
    if isinstance(value,int):return b'i'+str(value).encode()+b'e'
    if isinstance(value,bytes):return str(len(value)).encode()+b':'+value
    if isinstance(value,list):return b'l'+b''.join(map(bencode,value))+b'e'
    return b'd'+b''.join(bencode(k)+bencode(value[k]) for k in sorted(value))+b'e'

@dataclass(frozen=True)
class Availability:
    total: int
    ranges: tuple = ()  # half-open, verified, local file offsets
    state: str = 'unknown'
    complete: bool = False
    reason: str = 'Video not ready: download availability is unverified.'

    def available_end(self, start):
        for a,b in self.ranges:
            if a<=start<b:return b
        return start

    def covers(self,a,b):
        return 0<=a<=b<=self.total and (a==b or self.available_end(a)>=b)

    @property
    def verified(self):return sum(b-a for a,b in self.ranges)

def piece_ranges(offset, size, piece_size, states):
    if min(offset,size)<0 or piece_size<=0:raise ValueError('Invalid offsets')
    ranges=[]
    for index in range(offset//piece_size,(offset+size+piece_size-1)//piece_size):
        if index>=len(states) or states[index]!=2:continue
        a=max(0,index*piece_size-offset);b=min(size,(index+1)*piece_size-offset)
        if ranges and ranges[-1][1]==a:ranges[-1]=(ranges[-1][0],b)
        else:ranges.append((a,b))
    return tuple(ranges)

class QBit:
    """Only info/files/pieceStates/export GETs and optional authentication POST."""
    def __init__(self,url,user='',password=''):
        u=urllib.parse.urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.query:raise ValueError('Use a local qBittorrent WebUI URL')
        addresses=socket.getaddrinfo(u.hostname,u.port or 8080,type=socket.SOCK_STREAM)
        if not all(ipaddress.ip_address(a[4][0]).is_private or ipaddress.ip_address(a[4][0]).is_loopback for a in addresses):raise ValueError('WebUI must be local')
        self.url=url.rstrip('/');self.user=user;self.password=password
        self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.metadata={};self.logged=False;self.catalog={};self.catalog_until=0;self.root=None

    def request(self,endpoint,params=None,raw=False):
        url=self.url+'/api/v2/'+endpoint
        if params:url+='?'+urllib.parse.urlencode(params)
        req=urllib.request.Request(url,headers={'Referer':self.url+'/'})
        with self.opener.open(req,timeout=4) as response:data=response.read(16*1024*1024+1)
        if len(data)>16*1024*1024:raise ValueError('WebUI response too large')
        return data if raw else json.loads(data)

    def snapshot(self):
        if self.user and not self.logged:
            data=urllib.parse.urlencode({'username':self.user,'password':self.password}).encode()
            req=urllib.request.Request(self.url+'/api/v2/auth/login',data,{'Referer':self.url+'/'})
            with self.opener.open(req,timeout=4) as response:
                if response.read(32)!=b'Ok.':raise ValueError('WebUI login failed')
            self.logged=True
        output={}
        torrents=self.request('torrents/info')
        for torrent in torrents[:200]:
            key=torrent['hash'];state=torrent.get('state','unknown')
            content=Path(torrent.get('content_path') or torrent['save_path']).resolve()
            roots = getattr(self, 'library_roots', ()) or ((self.root,) if self.root else ())
            if roots and not any(content.is_relative_to(root) or root.is_relative_to(content) for root in roots):continue
            if time.monotonic()>self.catalog_until:self.catalog.clear();self.catalog_until=time.monotonic()+30
            if key not in self.catalog:self.catalog[key]=self.request('torrents/files',{'hash':key})
            rows=self.catalog[key]
            states=None;info=None
            active=any(not row.get('is_seed',False) for row in rows)
            if active:
                try:
                    if key not in self.metadata:
                        info=bdecode(self.request('torrents/export',{'hash':key},True))[b'info']
                        if b'pieces' not in info or hashlib.sha1(bencode(info)).hexdigest()!=(torrent.get('infohash_v1') or key):raise ValueError('Only verified v1/hybrid offsets supported')
                        self.metadata[key]=info
                    info=self.metadata[key];states=self.request('torrents/pieceStates',{'hash':key})
                except (ValueError,KeyError,OSError,IndexError,TypeError):pass
            offsets=[];offset=0
            if info:
                for f in info.get(b'files',[{b'length':info.get(b'length',0)}]):
                    offsets.append((offset,int(f[b'length'])));offset+=int(f[b'length'])
            for row in rows:
                base=Path(torrent.get('download_path') or torrent['save_path']) if active else Path(torrent['save_path'])
                path=(base/row['name']).resolve()
                if not path.is_relative_to(base.resolve()):continue
                size=int(row['size']);complete=bool(row.get('is_seed'))
                ranges=();reason='Waiting for verified download data.'
                checking=state.startswith(('checking','error','missing','meta','allocating','moving'))
                if complete and not checking:ranges=((0,size),)
                elif info and states and not checking:
                    index=int(row['index']);piece=int(info[b'piece length'])
                    if 0<=index<len(offsets):
                        start,length=offsets[index]
                        expected=[start//piece,(start+size-1)//piece]
                        if length==size and list(row.get('piece_range',[]))==expected:
                            ranges=piece_ranges(start,size,piece,states)
                complete=bool(size and ranges==((0,size),) and not checking)
                value=Availability(size,ranges,state,complete,reason)
                output[os.path.normcase(str(path))]=value
                output[os.path.normcase(str(path)+'.!qB')]=value
        if len(self.metadata)>200:self.metadata.clear()
        return output

class Downloads:
    def __init__(self,provider=None,roots=(),ttl=3):
        self.provider=provider;self.roots=[Path(x).resolve() for x in roots if x]
        self.ttl=ttl;self.next=0;self.lock=threading.Lock();self.entries={};self.known=set();self.failed=False
        self.slots=threading.BoundedSemaphore(4)
        self.experimental=True

    @classmethod
    def environment(cls):
        url=os.getenv('QBITTORRENT_URL','')
        provider=QBit(url,os.getenv('QBITTORRENT_USER',''),os.getenv('QBITTORRENT_PASSWORD','')) if url else None
        manager=cls(provider,os.getenv('DOWNLOAD_DIRS','').split(os.pathsep))
        manager.experimental=os.getenv('EXPERIMENTAL_PROGRESSIVE','1')=='1'
        return manager

    def refresh(self):
        if not self.provider or time.monotonic()<self.next:return
        with self.lock:
            if time.monotonic()<self.next:return
            self.next=time.monotonic()+self.ttl
            try:
                self.entries=self.provider.snapshot();self.known.update(self.entries);self.failed=False
            except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError):
                self.entries={};self.failed=True
                self.provider.logged=False

    def get(self,path):
        self.refresh();path=Path(path).resolve();key=os.path.normcase(str(path))
        if key in self.entries:return self.entries[key]
        try:stat=path.stat()
        except OSError:return Availability(0,reason='Video file is unavailable.')
        managed=any(path.is_relative_to(root) for root in self.roots)
        sparse=bool(getattr(stat,'st_file_attributes',0)&0x200) or (hasattr(stat,'st_blocks') and stat.st_blocks*512<stat.st_size)
        temporary=logical_name(path.name)!=path.name
        if managed or sparse or temporary or key in self.known:
            return Availability(stat.st_size,reason='Video not ready: connect a supported downloader or wait for a verified complete file.')
        return None  # ordinary complete-library file, outside explicitly managed download paths

    def public(self,path):
        from progressive_mp4 import inspect
        value=self.get(path)
        if value is None:return {'complete':True,'ready':True}
        result={'complete':value.complete,'ready':value.complete,'state':value.state,'totalBytes':value.total}
        if value.ranges:
            result.update(progress=round(value.verified/max(1,value.total)*100,1),verifiedBytes=value.verified)
        if value.complete:return result
        if not self.experimental:
            result.update(ready=False,message='Download in progress. Playback is available after completion.')
            return result
        result.update(message=value.reason)
        if value.ranges:
            try:
                seconds=inspect(Path(path),value)
                result.update(playableSeconds=seconds,ready=seconds>=2,
                    message='Waiting for more video data.' if seconds<2 else 'Downloading')
            except (ValueError,OSError,OverflowError,IndexError,TypeError,struct.error):
                result['message']='Video not ready: compatible MP4 metadata and continuous data are required.'
        return result
