"""Opt-in, offline compatibility copies. Never used by normal direct streaming."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


def signature(item):
    return f"{item['size']}:{item['modified']:.6f}"


def compatible_file(data_dir,item):
    folder=Path(data_dir)/'compatible'
    path=folder/(item['id']+'.mp4')
    try:
        info=json.loads((folder/(item['id']+'.json')).read_text(encoding='utf-8'))
        if info.get('signature')==signature(item) and path.is_file() and path.stat().st_size==info.get('bytes'):
            return path
    except (OSError,ValueError,TypeError):pass
    return None


def plan(root,filename,data_dir,tools='', *, namespaced=False):
    root=Path(root).resolve();source=Path(filename).resolve(strict=True)
    try:relative=source.relative_to(root).as_posix()
    except ValueError:raise ValueError('Choose a video inside your media folder.') from None
    if source.suffix.lower() not in {'.mp4','.m4v','.mkv','.webm','.mov','.avi','.wmv','.mpg','.mpeg','.ogv','.3gp','.ts'}:
        raise ValueError('Choose a complete video file, not a temporary download.')
    from downloads import Downloads
    availability=Downloads().get(source)
    if availability is not None and not availability.complete:
        raise ValueError('Finish downloading this video before preparing a copy.')
    search=str(tools)+os.pathsep+os.environ.get('PATH','')
    ffmpeg=shutil.which('ffmpeg',path=search);ffprobe=shutil.which('ffprobe',path=search)
    if not ffmpeg or not ffprobe:raise ValueError('Install FFmpeg and ffprobe, or choose their folder in Advanced library options.')
    try:
        probe=subprocess.run([ffprobe,'-v','error','-protocol_whitelist','file','-show_streams','-of','json',str(source)],capture_output=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError('Could not inspect this file. Check that it is fully downloaded and FFprobe is available.') from None
    try:streams=json.loads(probe.stdout).get('streams',[])
    except (ValueError,AttributeError):raise ValueError('Could not read this video. Check that the file is complete.') from None
    videos=[v for v in streams if v.get('codec_type')=='video' and not v.get('disposition',{}).get('attached_pic')]
    if probe.returncode or not videos:raise ValueError('No usable video stream was found.')
    video=videos[0];audio=[a for a in streams if a.get('codec_type')=='audio']
    subtitles=[a for a in streams if a.get('codec_type')=='subtitle' and a.get('codec_name') in ('subrip','srt','ass','ssa','webvtt','mov_text','text')]
    key=hashlib.sha256((f'{root}\0{relative}' if namespaced else relative).encode('utf-8')).hexdigest()
    folder=Path(data_dir)/'compatible';folder.mkdir(parents=True,exist_ok=True)
    temp=folder/(key+'.working.mp4');target=folder/(key+'.mp4')
    if temp.exists():raise ValueError('A working copy already exists. Remove that unfinished copy after confirming no preparation is running.')
    args=[ffmpeg,'-nostdin','-v','error','-n','-protocol_whitelist','file','-i',str(source),'-map',f"0:{video['index']}"]
    for stream in audio+subtitles:args+=['-map',f"0:{stream['index']}"]
    copy_video=video.get('codec_name')=='h264' and video.get('pix_fmt')=='yuv420p'
    args+=['-c:v','copy'] if copy_video else ['-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-threads','2']
    args+=['-c:a','copy'] if all(a.get('codec_name')=='aac' for a in audio) else ['-c:a','aac','-b:a','192k']
    if subtitles:args+=['-c:s','mov_text']
    args+=['-map_metadata','0','-movflags','+faststart',str(temp)]
    stat=source.stat()
    item={'id':key,'size':stat.st_size,'modified':stat.st_mtime}
    return {'args':args,'temp':temp,'target':target,'source':source,'item':item,'copiedVideo':copy_video}


def commit(job):
    source=job['source'].stat();item=job['item']
    if signature({'size':source.st_size,'modified':source.st_mtime})!=signature(item):
        raise ValueError('The source changed during preparation. The unfinished copy was not published.')
    info={'signature':signature(item),'bytes':job['temp'].stat().st_size,'copiedVideo':job['copiedVideo']}
    metadata=job['target'].with_suffix('.json');pending=metadata.with_suffix('.tmp')
    pending.write_text(json.dumps(info),encoding='utf-8')
    os.replace(job['temp'],job['target']);os.replace(pending,metadata)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Prepare an optional H.264/AAC MP4 copy. Original media is preserved.')
    parser.add_argument('--media',required=True);parser.add_argument('--file',required=True);parser.add_argument('--home',required=True)
    parser.add_argument('--tools',default='');parser.add_argument('--accept-quality-change',action='store_true',required=True)
    options=parser.parse_args();job=None
    try:
        job=plan(options.media,options.file,Path(options.home)/'.media_server_data',options.tools)
        result=subprocess.run(job['args'])
        if result.returncode:raise ValueError('FFmpeg could not prepare this video.')
        commit(job);print('Compatible copy ready:',job['target'])
    finally:
        if job:job['temp'].unlink(missing_ok=True)
