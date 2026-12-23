"""Local planning and QC. No external dispatch, inference or payment."""
import argparse, json, hashlib, subprocess, math, sys
from pathlib import Path
from decimal import Decimal
from fractions import Fraction

def digest(p):
    with open(p,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def number(v):
    x=Decimal(str(v))
    if not x.is_finite() or x<0: raise ValueError('invalid amount')
    return x

def plan(p):
    d=json.loads(p.read_text())
    cost=number(d.get('fixed_usd',0))
    ids=set()
    rows=[]
    total=0
    if not d['shots']: raise ValueError('empty cut')
    for s in d['shots']:
        if s['id'] in ids: raise ValueError('duplicate shot')
        ids.add(s['id'])
        for field in ('id','action','camera','check','route','in','out'):
            if not s[field].strip(): raise ValueError(field)
        length=number(s['seconds'])
        if not length: raise ValueError('zero shot')
        total+=length
        if s['route']=='local':
            if 'billing' in s: raise ValueError('local shot with remote charges')
            amount=Decimal(0)
        else:
            b=s['billing']
            n=b['max_attempts']
            if type(n)!=int or n<1: raise ValueError('attempts')
            dur=number(b['output_s'])
            rate=number(b['credits_s'])
            if dur<length or not rate: raise ValueError('invalid duration or price')
            amount=n*max(number(b['minimum']),dur*rate+number(b['ref_s'])*number(b['ref_credits_s']))*number(b['usd_credit'])
            if not amount: raise ValueError('missing quote')
        cost+=amount
        rows.append({**s,'start_s':str(total-length),'end_s':str(total),'ceiling_usd':str(amount)})
    over=cost>number(d['cap_usd'])
    print(json.dumps(dict(project=d['project'],version=d['version'],brief_sha256=digest(p),
        seconds=str(total),planned_max_usd=str(cost),over_cap=over,dispatch=False,shots=rows,
        stage='planning_only',batch=False,review='scripts/preview.py',
        Muse='手机静音首看，记录主角、转折和首次看不清的时间码。',
        Ant='核同版动作、空间、光源、比例及剪接，给出时间码和最低成本修复。'),
        ensure_ascii=False,indent=2))
    return 2 if over else 0

def qc(p,args):
    import cv2,numpy as np
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p)]))
    streams=meta['streams']
    v=next(x for x in streams if x['codec_type']=='video')
    audio=any(x['codec_type']=='audio' for x in streams)
    fps=Fraction(v['avg_frame_rate'])
    cap=cv2.VideoCapture(str(p))
    previous=None
    count=0
    flags=[]
    selected=set(round(i*(args.frames-1)/5) for i in range(6))
    thumbs=[]
    while True:
        ok,f=cap.read()
        if not ok: break
        if count in selected:
            thumbs.append(cv2.resize(f,(480,round(480*f.shape[0]/f.shape[1])),interpolation=cv2.INTER_AREA))
        gray=cv2.cvtColor(cv2.resize(f,(192,108),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        if gray.max()<10: flags.append([count,'black'])
        if previous is not None:
            delta=cv2.absdiff(gray,previous).mean()
            if delta<.08 or delta>48: flags.append([count,'hold' if delta<.08 else 'cut/flash'])
        previous=gray
        count+=1
    cap.release()
    if args.sheet and len(thumbs)==6:
        sheet=np.vstack([np.hstack(thumbs[i:i+2]) for i in (0,2,4)])
        with open(args.sheet,'xb') as f: f.write(cv2.imencode('.jpg',sheet)[1].tobytes())
    ok=count==args.frames and fps==Fraction(args.fps) and (audio or not args.audio) and not (getattr(args,'silent',False) and audio)
    print(json.dumps(dict(sha256=digest(p),frames=count,fps=str(fps),size=[v['width'],v['height']],
        audio=audio,format_match=ok,review_zero_based_frames=flags,art_review='pending'),indent=2))
    return 0 if ok else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('plan').add_argument('file',type=Path)
    q=sub.add_parser('qc')
    q.add_argument('file',type=Path)
    q.add_argument('--fps',required=True)
    q.add_argument('--frames',required=True,type=int)
    sound=q.add_mutually_exclusive_group()
    sound.add_argument('--audio',action='store_true')
    sound.add_argument('--silent',action='store_true',help='Require zero audio streams')
    q.add_argument('--sheet')
    a=parser.parse_args()
    sys.exit(plan(a.file) if a.cmd=='plan' else qc(a.file,a))
