"""Prepare local, silent, untitled first-view screenings from a locked MP4."""
from argparse import ArgumentParser
import base64
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess as sp
from direct import digest


def read(*args):
    return sp.check_output(args, text=True)


def inspect(path):
    meta = json.loads(read('ffprobe','-v','error','-show_streams','-show_format',
                           '-show_chapters','-of','json',str(path)))
    streams = meta['streams']
    v, = [stream for stream in streams if stream['codec_type']=='video']
    if v['disposition'].get('attached_pic'):
        raise ValueError('cover art')
    # Compare every decoded frame and every presentation time independently.
    times = read('ffprobe','-v','error','-select_streams','v:0','-show_frames',
                 '-show_entries','frame=pts','-of','json',str(path))
    ticks = Fraction(v['time_base'])
    pts = [ticks*int(f['pts']) for f in json.loads(times)['frames']]
    hashes = read('ffmpeg','-v','error','-xerror','-i',str(path),'-map','0:v:0',
                  '-fps_mode','passthrough','-f','framehash','-hash','sha256','-')
    frames = [row.split(',')[-1].strip() for row in hashes.splitlines() if not row.startswith('#')]
    if not frames or len(frames)!=len(pts):
        raise ValueError('incomplete decode')
    def hash_list(seq):
        return hashlib.sha256('\n'.join(map(str,seq)).encode()).hexdigest()
    tags = {**meta['format'].get('tags',{}), **{f'video.{k}':val for k,val in v.get('tags',{}).items()}}
    neutral = all(key in ('major_brand','minor_version','compatible_brands','encoder',
                         'video.language','video.vendor_id','video.encoder','video.handler_name')
                  for key in tags) and tags.get('video.handler_name','VideoHandler')=='VideoHandler'
    return dict(sha256=digest(path),streams=[a['codec_type'] for a in streams],
                frames=len(frames),pixels_sha256=hash_list(frames),pts_sha256=hash_list(pts),
                fps=str(Fraction(v['avg_frame_rate'])),duration=str(int(v['duration_ts'])*ticks),
                size=[v['width'],v['height']],chapters=len(meta['chapters']),neutral_tags=neutral)


def compare(src,candidate):
    return dict(silent_video_only=candidate['streams']==['video'],
                neutral_metadata=not candidate['chapters'] and candidate['neutral_tags'],
                same_pixels=all(src[k]==candidate[k] for k in ('size','frames','pixels_sha256')),
                original_speed=all(src[k]==candidate[k] for k in ('pts_sha256','duration','fps')))


def main():
    p=ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('--sha256',required=True)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--out',type=Path)
    g.add_argument('--check',type=Path)
    a=p.parse_args()
    if digest(a.source)!=a.sha256:
        p.error('source differs from locked hash')
    src=inspect(a.source)
    if a.out:
        a.out.mkdir(exist_ok=False)
        target=a.out/'K07.mp4'
        sp.run(['ffmpeg','-v','error','-n','-i',str(a.source),'-map','0:v:0','-c:v','copy',
                '-an','-sn','-dn','-map_metadata','-1','-map_metadata:s:v','-1','-map_chapters','-1',
                '-metadata:s:v:0','handler_name=VideoHandler','-movflags','+faststart',str(target)],check=True)
    else:
        target=a.check
    copy=inspect(target)
    checks=compare(src,copy)
    result=dict(source=src,copy=copy,checks=checks,technical_pass=all(checks.values()),
                story='pending',performance='pending',sound='pending')
    if digest(a.source)!=a.sha256 or src['sha256']!=a.sha256:
        raise ValueError('source changed')
    print(json.dumps(result,indent=2))
    if not result['technical_pass']:
        return 1
    if a.out:
        template=(Path(__file__).resolve().parents[1]/'assets'/'screen.html').read_text()
        raw=target.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=copy['sha256']:
            raise ValueError('copy changed')
        html=template.replace('@@HASH@@',copy['sha256']).replace('@@DATA@@',base64.b64encode(raw).decode())
        with (a.out/'K07.html').open('x') as f:
            f.write(html)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
