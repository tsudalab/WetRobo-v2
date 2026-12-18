"""Find robot-part masks, review them, then prepare the next grasp; 2026-10-22.

Uses the hub's actual find_object implementation and existing guarded preparation.
Returns image judgments to the caller; never invents mask identity or replays an
uncertain physical dispatch. Session config holds arm, camera and self labels.
"""
import argparse
import base64
import json
from pathlib import Path
import sys
import time

import prepare_next_grasp as preparation
from supported_turn_cycle import read, save, check_current, turning


def detect(config, output):
    sys.path.insert(0, config['hub_root'])
    from hub.mcp_server import tool_find_object
    from hub.multiview import snapshot_all
    from hub.motion import Arm
    from hub import registry, identity
    labels = config.get('self_labels', [])
    if not labels or len(set(labels)) != len(labels):
        raise ValueError('Configure distinct robot self labels explicitly')
    before = Arm(config['arm'], token='').state()
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for index, label in enumerate(labels):
        tick = time.monotonic()
        result = tool_find_object(dict(camera=config['camera'], name=label))
        encoded = result.pop('image_base64', None)
        if encoded is None:
            raise RuntimeError('find_object did not return its actual overlay')
        image = output / f'part-{index}.jpg'
        image.write_bytes(base64.b64decode(encoded))
        member = identity.current_member() or 'operator'
        published = registry.ROOT/'state/analysis'/member
        published.mkdir(parents=True,exist_ok=True)
        name = f'grasp-part-{time.time_ns()}-{index}.jpg'
        (published/name).write_bytes(image.read_bytes())
        results.append(dict(name=label, result=result, image=str(image.resolve()),
            url=f'{registry.MONITOR_URL}/analysis/{member}/{name}',elapsed_s=time.monotonic()-tick))
    views = snapshot_all(arm=config['arm'], output=output/'views')
    if max(abs(a-b) for a,b in zip(before['q_rad'],views['after']['q_rad'])) > .0015:
        raise RuntimeError('Pose changed during mask capture; capture again before review')
    return dict(parts=results, views=views['snapshot']['source'], snapshot=views['snapshot'],
                after=views['after'], created_s=time.time())


def advance(output, *, config=None, turn_receipt=None, release=None, reference=None,
            reset_angle_deg=None, review=None, refresh=False, reviewer=None):
    output=Path(output); output.mkdir(parents=True,exist_ok=True)
    path=output/'report.json'
    with turning.session_lock(path):
        if path.exists():
            data=read(path)
            if any(v is not None for v in (config,turn_receipt,release,reference,reset_angle_deg)):
                raise ValueError('Resume with only the actual review or refresh')
        else:
            if not all((config,turn_receipt,release,reference)):
                raise ValueError('New run requires config, turn receipt, release and reference')
            data=dict(status='detect',stages={},config=dict(config=str(config),turn_receipt=str(turn_receipt),
                release=str(release),reference=str(reference),reset_angle_deg=reset_angle_deg))
            save(path,data)
        if data.get('inflight'):
            raise RuntimeError('Unresolved preparation; inspect receipts, never replay')
        c=data['config']; policy=read(c['config'])
        if refresh:
            if data['status']!='needs_mask_review' or review is not None:
                raise ValueError('Refresh only an idle mask-review boundary')
            data['status']='detect'
        if data['status']=='detect':
            tick=time.monotonic()
            result=detect(policy,output/f'detection-{time.time_ns()}')
            data['stages']['find']=dict(result=result,elapsed_s=time.monotonic()-tick)
            data['snapshot']=result['snapshot'];data['status']='needs_mask_review';save(path,data)
        if data['status']!='needs_mask_review':return data
        evidence=data['stages']['find']['result']
        actual=read(review) if isinstance(review,(str,Path)) else review
        if actual is None and reviewer:actual=reviewer(evidence, str(path.resolve()))
        if actual is None:return data
        if (actual.get('detection_report') != str(path.resolve()) or
                actual.get('views') != evidence['views']):
            raise ValueError('Review must identify this detection report')
        if not 0<=time.time()-evidence['created_s']<120:
            raise ValueError('Mask images expired; refresh and inspect them')
        for part in evidence['parts']:
            judgement=actual.get('self_parts',{}).get(part['name'],{})
            if not part['result'].get('found') or not all(judgement.get(k) is True for k in ('robot_part','mask_reviewed')) or not judgement.get('evidence','').strip():
                raise ValueError('Actual robot-part mask review required: '+part['name'])
        if set(actual.get('self_parts',{})) != {p['name'] for p in evidence['parts']}:
            raise ValueError('Review must cover exactly the returned self labels')
        views=read(evidence['views']);check_current(policy,views,empty=True)
        actual_path=output/'mask-review.json';save(actual_path,actual)
        data['inflight']='prepare';save(path,data);tick=time.monotonic()
        result=preparation.prepare(**c,views=evidence['views'],review=actual_path,output=output/'prepare')
        data['stages']['prepare']=dict(result=result,elapsed_s=time.monotonic()-tick)
        data['snapshot']=result.get('snapshot');data['status']=result['status']
        data.pop('inflight');save(path,data)
        return data


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    for key in ('config','turn-receipt','release','reference','review'):parser.add_argument('--'+key)
    parser.add_argument('--reset-angle-deg',type=float)
    parser.add_argument('--refresh',action='store_true')
    print(json.dumps(advance(**vars(parser.parse_args()))))
