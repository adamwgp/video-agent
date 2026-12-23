"""Offline shot planning. No model SDK, credentials, interaction or authorization.

A named candidate is a constraint, not an instruction to run it. Public specifications
are dated. They cannot establish the capabilities of an account or the price of a job.
"""
import argparse
import json
from decimal import Decimal
from pathlib import Path

from route import LOCKS, recommend

SEED = 'seedance-2.5-flash'
WAN = 'happywan'
SPECS = {SEED: (4, 30, ('480p', '720p')),
         WAN: (2, 45, ('480p', '720p', '1080p'))}
RATIOS = ('16:9', '9:16', '4:3', '3:4', '1:1', '21:9')
GOALS = ('performance', 'dialogue', 'atmosphere', 'continuous', 'edit', 'plate', 'recut', 'voice')
ROLES = ('first', 'last', 'image', 'video', 'audio')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def inputs(items):
    """A role is not interchangeable with a reference image. Durations are additive per type."""
    require(isinstance(items, list), 'inputs must be an array')
    counts = dict.fromkeys(ROLES, 0)
    durations = {'video': Decimal(0), 'audio': Decimal(0)}
    for item in items:
        role = item['role']
        require(role in counts, 'unrecognized input role')
        counts[role] += 1
        if role in durations:
            require(set(item) == {'role', 'seconds'} and type(item['seconds']) in (int, str, Decimal),
                    'use positive seconds, decimals as strings')
            t = Decimal(item['seconds'])
            require(t.is_finite() and t > 0, 'bad reference duration')
            durations[role] += t
        else:
            require(set(item) == {'role', 'ratio'} and item['ratio'] in RATIOS, 'explicit image ratio needed')
    return counts, durations


def plan(doc):
    base, spec = doc['route'], doc['model_plan']
    path = recommend(base)
    require(doc['shot'] == path['id'], 'shot ID mismatch')
    required = {'goal', 'seconds', 'resolution', 'ratio', 'audio', 'inputs'}
    require(required <= set(spec) <= required | {'model', 'channel', 'usable_local'}, 'check model_plan fields')
    goal, sec, res, ratio, sound = (spec[k] for k in ('goal', 'seconds', 'resolution', 'ratio', 'audio'))
    require(goal in GOALS and type(sec) is int and sec > 0, 'use a supported goal and explicit positive seconds')
    require(isinstance(res, str) and res in ('480p', '720p', '1080p', '4k') and ratio in RATIOS,
            'use normalized resolution and explicit review ratio')
    require(sound in ('silent', 'sync', 'keep', 'effects'), 'explicit audio policy required')
    require(type(spec.get('usable_local', False)) is bool, 'usable_local must be boolean')
    for key in ('model','channel'):
        if key in spec:
            require(isinstance(spec[key], str) and spec[key].strip() == spec[key] and spec[key], 'check '+key)
    named = spec.get('model')
    cnt, times = inputs(spec['inputs'])
    ans = dict(shot=doc['shot'], route=path, requested=named, as_of='2026-12-19',
               candidate=None, public_spec='unchecked', account='unverified', dispatch=False,
               batch=False, final_approval=False, flags=[],
               seconds_in={k:str(v) for k,v in times.items()}, seconds_out=sec,
               audio_lock=sound=='keep')

    def finish(state, why):
        return dict(ans, state=state, reason=why)

    if goal in ('recut', 'voice') or spec.get('usable_local'):
        return finish('LOCAL_EDIT', '用已有镜头本地剪辑或改声，留住通过的部分')
    controlled = ((any(base[k] for k in LOCKS) and (path['production_route'] != '混合' or goal != 'plate'))
                  or (not base.get('variable') and path['production_route'] != '混合'))
    if controlled and not named:
        return finish('CONTROLLED', '制作走可控路线。只对明确点名的对照样片检查公开参数')
    if not named:
        if sec > 30 or res not in SPECS[SEED][2]:
            fit = 31 <= sec <= 45 or (sec <= 30 and res == '1080p')
            if fit and res in SPECS[WAN][2]:
                ans['manual_option'] = WAN
            return finish('REPLAN', '常用短镜规格不合。手选适配路线或按动作拆段，未换模型')
        candidate = SEED
    else:
        candidate = named
    ans['candidate'] = candidate
    if candidate not in SPECS:
        return finish('HOLD_MODEL', '点名型号不在已核范围内，先核入口，不代换')
    low, high, resolutions = SPECS[candidate]
    flags = ans['flags']
    if not low <= sec <= high:
        flags.append('DURATION')
    if res not in resolutions:
        flags.append('RESOLUTION')
    ends = cnt['first'] + cnt['last']
    refs = sum(cnt[k] for k in ('image','video','audio'))
    if max(cnt['first'],cnt['last']) > 1:
        flags.append('DUPLICATE_ENDPOINT')
    if ends and refs:
        flags.append('INCOMPATIBLE_INPUTS' if candidate == WAN else 'REVIEW_INPUT_MODE')
    if any(i['role'] in ('first','last') and i['ratio'] != ratio for i in spec['inputs']):
        flags.append('FRAMING_MISMATCH')
    if candidate == WAN:
        ans['mode'] = 'reference' if refs else 'auto'
        limits = (50, 10, 10, 45)
    else:
        ans['mode'] = 'adaptive_from_first' if ends else ('reference' if refs else 'text')
        limits = (10, 5, 5, 30)
        if cnt['last'] and not cnt['first']:
            flags.append('CHECK_LAST_ONLY')
    if any(cnt[k] > cap for k,cap in zip(('image','video','audio'),limits)):
        flags.append('REFERENCE_COUNT')
    if any(x > limits[-1] for x in times.values()):
        flags.append('REFERENCE_SECONDS')
    if cnt['audio'] and not (cnt['image'] or cnt['video']):
        flags.append('CHECK_AUDIO_ONLY')
    if goal == 'edit' and (cnt['video'] != 1 or times['video'] != sec):
        flags.append('CHECK_EDIT_DURATION')
    if goal == 'edit':
        ans['mode'] = 'edit_requires_channel_review'
    if sound == 'keep':
        ans['edit_check'] = '锁定原剪辑、帧率及声轨，改画后核音轨字节和时间，不凭提示词认定保留'
    if flags:
        ans['public_spec'] = 'needs_review'
        return finish('REPLAN', '本规格冲突或超出核验范围，逐项处理，保留点名型号')
    ans['public_spec'] = 'checked_subset'
    if controlled:
        return finish('CONTROLLED', '仅核对照规格。主体、接触、连续性或复用资产须受控，未改生产路线')
    if path['production_route'] == 'Blender':
        return finish('LOCAL_FIRST', path['reason'])
    if not (cnt['first']==1 and len(spec['inputs'])==1 and sec==5 and res=='720p' and ratio=='16:9'):
        return finish('DESIGN_ONLY', '非统一首样，仅做计划。长镜先看关键短动作，变更输入另核权限和实际扣费')
    return finish('VERIFY_ACCOUNT', '一条同规格候选。核当前入口型号、额度、单次上界、导出与素材权限，不能据此调用')


def compare_request(doc, result):
    """The legacy trial covers a SINGLE still. Never pass a ref clip off as a zero-cost still."""
    if result['state'] != 'VERIFY_ACCOUNT':
        return 'HOLD_PLAN'
    spec, req = doc['model_plan'], doc['trial']['request']
    wanted = dict(model=result['candidate'], channel=spec.get('channel'), seconds=spec['seconds'],
                  resolution=spec['resolution'], ratio=spec['ratio'], audio=spec['audio'] in ('sync','effects'))
    if (not wanted['channel'] or set(req) != set(wanted) | {'instructions_sha256','image_sha256','count','currency'}
            or any(req.get(k) != v or type(req[k]) != type(v) for k,v in wanted.items())):
        return 'RECHECK_SCOPE'
    if doc['trial'].get('model_visible') is not True or doc['trial'].get('export_terms_checked') is not True:
        return 'CHECK_ENTRY'
    return None


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('card', type=Path)
    args = cli.parse_args()
    try:
        result = plan(json.loads(args.card.read_text(), parse_float=Decimal))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(3 if result['state'] in ('REPLAN', 'HOLD_MODEL') else 0)
