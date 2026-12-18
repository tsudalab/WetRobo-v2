"""Empty rewind then matched-reference reach in one call, created2026-10-22.

Derive rewind from the measured loaded stroke, never its requested angle. Stop on
any interrupted reset, and run the normal fresh guarded reach before returning
all stage evidence. Final opposing-pad review/closure is deliberately separate.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time


def rewind_angle(receipt):
    if not receipt.get('motion_attempted') or not receipt.get('profile_restored'):
        raise ValueError('Completed restored loaded-turn receipt required')
    if receipt.get('counts_as_bottle_rotation') is False:raise ValueError('Loaded turn required')
    measured=(receipt.get('result') or receipt.get('refusal_report') or {}).get('achieved_angle_deg')
    if measured is None or not math.isfinite(measured) or not 0<abs(measured)<=60:
        raise ValueError('Finite measured stroke up to60degrees required')
    return -measured


def prepare(*,config,turn_receipt,release,views,review,reference,output,skip_reset=False,reset_angle_deg=None):
    config=json.loads(Path(config).read_text())
    offset=config.get('vertical_offset_m',0.)
    if not math.isfinite(offset) or abs(offset)>.08:
        raise ValueError('Reference vertical offset must be finite and within80mm')
    angle=rewind_angle(json.loads(Path(turn_receipt).read_text()))
    if reset_angle_deg is not None:
        if skip_reset or not math.isfinite(reset_angle_deg) or not 0<abs(reset_angle_deg)<=60 or reset_angle_deg*angle<=0:
            raise ValueError('Explicit reset must oppose loaded stroke and be at most60degrees')
        if not json.loads(Path(review).read_text()).get('reset_angle_review','').strip():
            raise ValueError('Explicit reset range needs actual review')
        angle=reset_angle_deg
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    r=dict(started_s=time.time(),status='running',stages={},counts_as_bottle_rotation=False,skip_reset=skip_reset,
           reset_angle_deg=angle,turn_receipt=str(turn_receipt))
    root=Path(__file__).resolve().parents[2]
    def save():(output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    def run(stage,script,args):
        r['inflight']=stage;save();tick=time.monotonic()
        with (output/(stage+'.log')).open('x') as log:
            p=subprocess.run([sys.executable,str(root/script),*map(str,args)],stdout=log,stderr=subprocess.STDOUT)
        path=output/stage/'report.json'
        result=json.loads(path.read_text()) if path.exists() else {}
        r['stages'][stage]=dict(returncode=p.returncode,elapsed_s=time.monotonic()-tick,
            receipt=str(path),result=result)
        if p.returncode or not result:raise RuntimeError(stage+' outcome needs review; do not replay')
        r.pop('inflight',None);save();return result
    save()
    try:
        if skip_reset:
            from supported_turn_cycle import check_current
            observed=json.loads(Path(views).read_text());interpretation=json.loads(Path(review).read_text())
            released=json.loads(Path(release).read_text())
            if (not observed.get('stationary') or not observed.get('frames') or
                observed.get('after',{}).get('arm')!=config['arm'] or
                released.get('error') or released.get('after',{}).get('gripper_ratio',0)<.9 or
                not all(interpretation.get(k) is True for k in ('bottle_supported','empty_gripper','opening_clear','entire_reset_sweep_clear')) or
                not all(0<=time.time()-f['frame_unix_s']<120 and interpretation.get('camera_reviews',{}).get(f['camera']) for f in observed['frames'])):
                raise ValueError('Fresh reviewed empty supported state required')
            check_current(config,observed,empty=True)
            r['stages']['reset']=dict(skipped=True,reason='Current wrist has reviewed remaining travel; avoid unnecessary empty rewind')
            save()
        else:
            reset_args=[
            '--hub-root',config['hub_root'],'--arm',config['arm'],'--camera',config['camera'],
            '--views',views,'--review',review,'--release',release,'--angle-deg',angle,
            '--segment-duration-s',1,'--endpoint-tolerance-deg',1,
            '--endpoint-review','Empty rewind accepts1degree residual; bottle rotation ledger excludes rewind.',
            '--max-corrections',0,'--planning-margin-m',config.get('planning_margin_m',.02),
            '--margin-review',config['margin_review'],'--output',output/'reset','--execute']
            for label in json.loads(Path(review).read_text()).get('self_parts',{}):
                reset_args+=['--self-label',label]
            reset=run('reset','experiments/cap_rotation/rewind_empty_wrist.py',reset_args)
            if reset.get('error') or not reset.get('profile_restored') or not reset.get('result',{}).get('reached'):
                r['status']='reset_requires_review';return r
        args=['--hub-root',config['hub_root'],'--arm',config['arm'],'--camera',config['camera'],
            '--reference',reference,'--output',output/'approach','--motion-phase','approach',
            '--vertical-offset-m',offset,
            '--scene-review',config['approach_review'],'--planning-margin-m',config.get('planning_margin_m',.02),
            '--intrinsic-tolerance-px',config.get('intrinsic_tolerance_px',.5),
            '--fixture-shift-tolerance-px',config.get('fixture_shift_tolerance_px',3),
            '--intrinsic-review',config.get('intrinsic_review','')]
        for box in config['fixture_boxes']:args+=['--fixture-box',*box]
        for label in config.get('contact_labels',[]):args+=['--contact-label',label]
        reached=run('approach','skills/reach-reviewed-fixture-pose/scripts/reach_reference.py',args)
        r['snapshot']=reached.get('snapshot');r['status']=reached['status']
    except Exception as exc:r.update(status='review_required',error=str(exc))
    finally:r['elapsed_s']=time.time()-r['started_s'];save()
    return r


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('config','turn-receipt','release','views','review','reference','output'):p.add_argument('--'+key,required=True)
    p.add_argument('--skip-reset',action='store_true')
    p.add_argument('--reset-angle-deg',type=float,help='Reviewed empty reset after multiple loaded calls; at most60degrees')
    print(json.dumps(prepare(**vars(p.parse_args()))))
