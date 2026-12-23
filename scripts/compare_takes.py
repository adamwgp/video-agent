"""Lock one local first-frame test. Read only, never contact a provider.

Model names are labels on an experiment. They do not demonstrate who made a file.
A submitted or uncertain request occupies the one slot. Complete original returns only.
"""
import argparse
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess

from model_plan import SEED, WAN, plan, require
from preview import digest, nonempty
from screen import inspect

COMMON = dict(goal='performance', seconds=5, resolution='720p', ratio='16:9', audio='silent',
              inputs=[dict(role='first',ratio='16:9')])


def asset(root, ref):
    require(set(ref)=={'file','sha256'} and nonempty(ref['file']), 'need a file and digest')
    path=root/ref['file']
    require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
            'place the selected file inside the test directory')
    require(digest(path)==ref['sha256'], 'asset changed: '+path.name)
    return path


def check_first(path):
    from PIL import Image
    with Image.open(path) as im:
        require(im.format=='PNG' and im.mode=='RGB' and im.size==(1280,720) and not im.is_animated,
                'use one 1280x720 RGB PNG')
        im.load()
        require(not im.getexif() and not im.text and not (set(im.info)-{'srgb','gamma','chromaticity','dpi'}),
                'export without text, EXIF or application metadata')
    # Keep the portable test payload minimal, including bytes a normal image viewer might ignore.
    raw=path.read_bytes()
    pos=8
    while pos+12<=len(raw):
        size=int.from_bytes(raw[pos:pos+4],'big')
        kind=raw[pos+4:pos+8]
        require(kind in (b'IHDR',b'IDAT',b'IEND',b'sRGB',b'gAMA',b'cHRM',b'pHYs'),'unreviewed PNG payload')
        pos+=12+size
        if kind==b'IEND':break
    require(pos==len(raw) and raw[-8:-4]==b'IEND','trailing or incomplete PNG data')


def media(path):
    require(path.suffix.lower()=='.mp4', 'original MP4 required')
    with path.open('rb') as handle:
        require(handle.read(12)[4:8]==b'ftyp', 'check original media container')
    r=inspect(path)
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file,pipe',
        '-select_streams','v:0','-show_entries','stream=time_base:stream_side_data=rotation:frame=pts',
        '-of','json',str(path.resolve())]))
    stream,=info['streams']
    tick=Fraction(stream['time_base'])
    pts=[int(q['pts'])*tick for q in info['frames']]
    r['constant_times']=len(pts)==120 and all(abs(t-pts[0]-Fraction(i,24))<=tick/2 for i,t in enumerate(pts))
    r['rotated']=any(q.get('rotation') for q in stream.get('side_data_list',[]))
    r['matched_format']=(r['size']==[1280,720] and r['fps']=='24' and r['frames']==120
                         and Fraction(r['duration'])==5 and r['streams']==['video']
                         and r['constant_times'] and not r['rotated'])
    return r


def evaluate(doc,root,zero_scope=None):
    require(set(doc)=={'shot','version','target','route','settings','picture','brief','lanes'},
            'unexpected field in matched test')
    require(all(nonempty(doc[k]) for k in ('shot','version','target')), 'identify the test')
    picture=asset(root,doc['picture']);brief=asset(root,doc['brief'])
    check_first(picture)
    require(0<len(brief.read_bytes())<=8000 and brief.read_text(encoding='utf-8').strip(), 'check action text')
    require(doc['settings']==COMMON and type(doc['settings']['seconds']) is int,
            'this comparison is for the five-second silent first-image test only')
    lanes=doc['lanes']
    require(len(lanes)==2 and {k['model'] for k in lanes}=={SEED,WAN},'one of each selected model required')
    locked=dict(shot=doc['shot'],version=doc['version'],picture=doc['picture']['sha256'],
                brief=doc['brief']['sha256'],settings=COMMON)
    pair_hash=hashlib.sha256(json.dumps(locked,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if zero_scope is not None:
        auth=zero_scope
        require(auth['comparison']==pair_hash and auth['shot']==doc['shot'] and auth['version']==doc['version']
                and auth['channels']=={l['model']:l['channel'] for l in lanes}
                and auth['accepted_payload']==[doc['picture'],doc['brief']] and auth['spec']==COMMON
                and type(auth['max_submissions_each']) is int and auth['max_submissions_each']==1
                and auth['external_cap_CNY']=='0' and nonempty(auth['authorized'])
                and all(auth[k] is True for k in ('no_activation','no_recharge','no_api','no_replacement')),
                'test does not match the recorded zero-cost scope')
    results=[];ids=set();files=set();alerts=[]
    for lane in lanes:
        require(set(lane)=={'model','channel','attempts'} and nonempty(lane['channel']), 'unknown lane')
        model=lane['model']
        p=plan(dict(shot=doc['shot'],route=doc['route'],model_plan=dict(COMMON,model=model,channel=lane['channel'])))
        require(p['public_spec']=='checked_subset' and p['candidate']==model,'review the requested model or mode')
        runs=lane['attempts']
        require(isinstance(runs,list),'attempts must include any unknown results')
        lane_key=json.dumps([pair_hash,model,lane['channel']],ensure_ascii=False).encode()
        lane_hash=hashlib.sha256(lane_key).hexdigest()
        r=dict(model=model,lane_sha256=lane_hash,proposed_channel=lane['channel'],input_mode=p['mode'],production=p['route']['production_route'],
               plan_state=p['state'],submissions=len(runs),observed_fee=None,adopted_seconds=None)
        if not runs:
            alerts.append([model,'NO_RETURN'])
        if len(runs)>1:
            alerts.append([model,'ATTEMPT_LIMIT'])
        total=Decimal(0);known=True;work=0;wait=0
        for run in runs:
            required={'id','pair_sha256','lane_sha256','state','fee_cny','work_s','wait_s'}
            require(required<=set(run)<=required|{'output'},'include the full ledger')
            require(nonempty(run['id']) and run['id'] not in ids and run['pair_sha256']==pair_hash
                    and run['lane_sha256']==lane_hash,
                    'stale or duplicated receipt')
            ids.add(run['id'])
            require(all(type(run[k]) is int and run[k]>=0 for k in ('work_s','wait_s')), 'time in seconds')
            work+=run['work_s'];wait+=run['wait_s']
            if run['fee_cny'] is None:
                known=False
                alerts.append([model,'UNKNOWN_FEE'])
            else:
                require(isinstance(run['fee_cny'],str),'record CNY amounts as strings')
                fee=Decimal(run['fee_cny'])
                require(fee.is_finite() and fee>=0,'invalid fee')
                total+=fee
            if run['state']!='delivered':
                require(run['state'] in ('submitted','unknown','failed','discarded') and 'output' not in run,
                        'unknown outcome must be checked at source')
                alerts.append([model,'CHECK_PREVIOUS' if run['state'] in ('submitted','unknown') else 'NO_ACCEPTED_TAKE'])
                continue
            movie=asset(root,run['output'])
            fact=media(movie)
            require(fact['sha256']==run['output']['sha256'] and digest(movie)==fact['sha256'], 'return drift')
            require(fact['pixels_sha256'] not in files, 'duplicate decoded footage, even if renamed or remuxed')
            files.add(fact['pixels_sha256'])
            if not fact['matched_format']:alerts.append([model,'OUTPUT_MISMATCH'])
            r['original']=fact
        if known and runs:r['observed_fee']=str(total)
        if zero_scope is not None and total>0:
            alerts.append([model,'COST_LIMIT'])
        r.update(work_s=work,wait_s=wait)
        results.append(r)
    require(digest(picture)==locked['picture'] and digest(brief)==locked['brief'], 'input drift')
    return dict(**locked,pair_sha256=pair_hash,lanes=results,alerts=alerts,
                state='HOLD' if alerts else 'REVIEW_PICTURES',dispatch=False,batch=False,approval=False,
                account_verified=False,zero_scope_bound=zero_scope is not None,authenticity='verify actual receipts',winner=None)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('comparison',type=Path)
    cli.add_argument('--zero-scope',type=Path,help='audit this one scope, never authorize or submit')
    args=cli.parse_args()
    try:
        before=digest(args.comparison)
        scope=None
        if args.zero_scope:
            stamp=digest(args.zero_scope)
            scope=json.loads(args.zero_scope.read_text())
            require(isinstance(scope,dict),'invalid scope')
        r=evaluate(json.loads(args.comparison.read_text()),args.comparison.parent,scope)
        if args.zero_scope:
            require(stamp==digest(args.zero_scope),'scope changed')
        require(before==digest(args.comparison),'comparison changed')
    except (OSError, ValueError, ArithmeticError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError) as exc:
        cli.error(str(exc))
    print(json.dumps(r,ensure_ascii=False,indent=2))
    return 3 if r['alerts'] else 0


if __name__=='__main__':
    raise SystemExit(main())
