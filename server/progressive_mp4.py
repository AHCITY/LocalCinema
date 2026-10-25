"""Bounded classic MP4 sample-table reader; reads only downloader-verified bytes.

We deliberately reject fragmented/encrypted/unfamiliar layouts for partial playback.
No probing or decoding of holes, no duration estimated from byte percentages.
"""
import struct
from functools import lru_cache

def u32(data,offset=0):return struct.unpack_from('>I',data,offset)[0]

def boxes(data,start=0,end=None):
    end=len(data) if end is None else end
    while start<end:
        if start+8>end:raise ValueError('Truncated box')
        size=u32(data,start);kind=data[start+4:start+8];head=8
        if size==1:
            if start+16>end:raise ValueError('Truncated large box')
            size=struct.unpack_from('>Q',data,start+8)[0];head=16
        if size==0:size=end-start
        if size<head or start+size>end:raise ValueError('Invalid box length')
        yield kind,data[start+head:start+size]
        start+=size

def child(data,name):
    return next((value for key,value in boxes(data) if key==name),None)

def table(data,width):
    if data is None or len(data)<8:raise ValueError('Missing table')
    count=u32(data,4)
    if count>500000 or 8+count*width!=len(data):raise ValueError('Unsupported table size')
    return [struct.unpack_from('>'+('I'*(width//4)),data,8+i*width) for i in range(count)]

@lru_cache(maxsize=4)
def parse(moov):
    if child(moov,b'mvex') is not None:raise ValueError('Fragmented MP4 not supported while incomplete')
    tracks=[]
    for kind,trak in boxes(moov):
        if kind!=b'trak':continue
        mdia=child(trak,b'mdia');hdlr=child(mdia,b'hdlr')
        if hdlr is None or hdlr[8:12] not in (b'vide',b'soun'):continue
        mdhd=child(mdia,b'mdhd');timescale=u32(mdhd,20 if mdhd[0]==1 else 12)
        if not timescale:raise ValueError('Invalid timescale')
        edts=child(trak,b'edts')
        if edts:
            elst=child(edts,b'elst')
            # Ordinary single-track trim up to a second is covered by the safety margin.
            if elst is None or elst[0]!=0 or u32(elst,4)!=1 or len(elst)!=20:raise ValueError('Complex edit list')
            trim=struct.unpack_from('>i',elst,12)[0]
            if trim<0 or trim>timescale:raise ValueError('Unsupported edit offset')
        stbl=child(child(mdia,b'minf'),b'stbl');description=child(stbl,b'stsd')
        if description is None or u32(description,4)!=1 or description[12:16] not in (b'avc1',b'mp4a'):raise ValueError('Partial playback requires H.264/AAC MP4')
        sizes=child(stbl,b'stsz')
        if sizes is None or len(sizes)<12:raise ValueError('No sample sizes')
        fixed,count=u32(sizes,4),u32(sizes,8)
        if count>1000000 or (not fixed and len(sizes)!=12+count*4):raise ValueError('Too many samples')
        timing=table(child(stbl,b'stts'),8);mapping=table(child(stbl,b'stsc'),12)
        if not mapping or mapping[0][0]!=1 or sum(n for n,d in timing)!=count:raise ValueError('Invalid sample map')
        if any(n<=0 or d<=0 for n,d in timing):raise ValueError('Invalid sample duration')
        offsets=child(stbl,b'stco');wide=False
        if offsets is None:offsets=child(stbl,b'co64');wide=True
        if offsets is None or len(offsets)<8:raise ValueError('No chunk offsets')
        chunks=u32(offsets,4);width=8 if wide else 4
        if chunks>50000 or len(offsets)!=8+chunks*width:raise ValueError('Too many chunks')
        result=[];sample=0;map_at=0;time_at=0;left=timing[0][0];ticks=0
        for chunk in range(1,chunks+1):
            while map_at+1<len(mapping) and mapping[map_at+1][0]<=chunk:map_at+=1
            n=mapping[map_at][1]
            if n<=0 or sample+n>count:raise ValueError('Invalid chunk')
            offset=struct.unpack_from('>Q' if wide else '>I',offsets,8+(chunk-1)*width)[0]
            size=fixed*n if fixed else sum(u32(sizes,12+i*4) for i in range(sample,sample+n))
            samples=n
            while samples:
                take=min(left,samples);ticks+=take*timing[time_at][1];left-=take;samples-=take
                if left==0 and time_at+1<len(timing):time_at+=1;left=timing[time_at][0]
            sample+=n;result.append((offset,offset+size,ticks/timescale))
        if sample!=count:raise ValueError('Incomplete sample table')
        tracks.append(result)
    if not tracks:raise ValueError('No playable tracks')
    return tracks

def inspect(path,availability):
    if path.suffix.lower() not in ('.mp4','.m4v','.mov','.!qb','.part'):raise ValueError('Unsupported container')
    with path.open('rb') as f:
        at=0;moov=None
        for _ in range(32):
            if not availability.covers(at,at+16):raise ValueError('Header not downloaded')
            f.seek(at);head=f.read(16)
            if len(head)<16:raise ValueError('Missing header')
            size=u32(head);kind=head[4:8];header=8
            if size==1:size=struct.unpack_from('>Q',head,8)[0];header=16
            if size<header or at+size>availability.total:raise ValueError('Invalid box')
            if kind in (b'mdat',b'moof'):raise ValueError('Metadata must precede media for Android streaming')
            if kind==b'moov':
                if size>8*1024*1024 or not availability.covers(at,at+size):raise ValueError('Metadata not ready')
                f.seek(at+header);moov=f.read(size-header);break
            at+=size
        if moov is None:raise ValueError('No moov')
    limits=[]
    for chunks in parse(moov):
        end=0
        for start,stop,seconds in chunks:
            if not availability.covers(start,stop):break
            end=seconds
        limits.append(end)
    return round(max(0,min(limits)-1),3)
