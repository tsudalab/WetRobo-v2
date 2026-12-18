"""Collect bounded local image-motion samples through guarded public adapters.

First tried 2026-10-16. Excitation lengths are experiment design hypotheses, not
measured accuracy. Runtime vertical defines the sampling basis. Every segment
gets native and articulated checks; any failure stops the sequence. No joint
commands, calibration writes or gripper closing. Endpoint observations are saved.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import numpy as np


def refresh_collection_observation(arm, previous, *, hub_root, output, capture_api=None):
    """Remeasure settling with the existing capture API, without replaying travel.

    Reuse audit2026-11-07: empirical_motion.capture already pairs stable measured
    feedback and fresh imagery. Keep original sample receipts immutable; this
    observation describes only the starting state of the next commanded segment.
    """
    from types import SimpleNamespace
    if capture_api is None:
        from empirical_motion import capture
        capture_api = capture
    capture_api(SimpleNamespace(hub_root=Path(hub_root), arm=arm.name,
        camera=previous['camera'], output=Path(output)))
    return json.loads((Path(output)/'report.json').read_text())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--start-stage',type=int,default=1)
    p.add_argument('--review-monotonic-retreat-stage',type=int)
    p.add_argument('--resume',action='store_true',help='Continue only after exact measured-state and saved-design checks')
    p.add_argument('--level-config',type=Path,help='Use native level-closing paths with the baseline pointing objective')
    p.add_argument('--self-review-stage',nargs=2,action='append',default=[],metavar=('STAGE','REVIEW_JSON'))
    p.add_argument('--outward',type=float,nargs=3,required=True,help='Run-specific inspected free direction in the robot frame')
    p.add_argument('--excursions',type=float,nargs=3,default=[.06,.05,.05],
                   help='Inspected outward, signed vertical, transverse metres; native checks remain required')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    r=json.loads((a.baseline/'report.json').read_text());arm=Arm(r['after']['arm'])
    up=np.array(r['vertical'],float);up/=np.linalg.norm(up)
    outward=np.array(a.outward,float);outward-=up*np.dot(up,outward)
    if np.linalg.norm(outward)<1e-5:raise ValueError('Outward direction parallel to vertical')
    outward/=np.linalg.norm(outward)
    toward=np.cross(up,outward);toward/=np.linalg.norm(toward)
    origin=np.array(r['after']['ee_xyz_m'])
    outward_m,vertical_m,transverse_m=a.excursions
    if not (np.isfinite(a.excursions).all() and .01<=outward_m<=.06 and
            .01<=abs(vertical_m)<=.05 and .01<=transverse_m<=.05):
        raise ValueError('Excursions require outward 10--60 mm, signed vertical 10--50 mm, transverse 10--50 mm')
    offsets=[outward_m*outward,outward_m*outward+vertical_m*up,
             outward_m*outward+vertical_m*up+transverse_m*toward,
             .5*(outward_m*outward+vertical_m*up+transverse_m*toward)]
    design=dict(baseline=str(a.baseline),offsets_m=[x.tolist() for x in offsets],
        last_is_held_out=True,orientation_reference=str(a.baseline/'report.json'))
    if a.level_config:design['level_config']=json.loads(a.level_config.read_text())
    a.output.mkdir(parents=True,exist_ok=a.resume)
    if a.resume:
        old=json.loads((a.output/'design.json').read_text())
        if old!=design:raise RuntimeError('Resume design differs; never replay changed waypoints')
    else:(a.output/'design.json').write_text(json.dumps(design,indent=2)+'\n')
    folder=Path(__file__).resolve().parent
    timing_path=a.output/'timing.json'
    if a.resume and not timing_path.exists():
        receipts=[json.loads(path.read_text()) for path in a.output.glob('move*/report.json')]
        if list(a.output.glob('pose*/report.json')) or any(x.get('motion_commanded') for x in receipts):
            raise RuntimeError('Missing timing after possible motion requires separate recovery')
        timing=dict(started_s=min([x.get('preflight_started_s',time.time()) for x in receipts] or [time.time()]),stages=[])
    else:
        timing=json.loads(timing_path.read_text()) if a.resume else dict(started_s=time.time(),stages=[])
    timing_path.write_text(json.dumps(timing,indent=2)+'\n')
    self_reviews={int(stage):path for stage,path in a.self_review_stage}
    previous=r
    for i,offset in enumerate(offsets,1):
        if i<a.start_stage:continue
        if a.resume and (a.output/f'pose{i}/report.json').exists():
            previous=json.loads((a.output/f'pose{i}/report.json').read_text());continue
        if np.max(np.abs(arm.q()-previous['after']['q_rad']))>.0015:
            refreshed=a.output/f'prestage{i}-{time.time_ns()}'
            previous=refresh_collection_observation(arm,previous,
                hub_root=a.hub_root,output=refreshed)
            timing.setdefault('start_refreshes',[]).append(dict(stage=i,observation=str(refreshed)))
            timing_path.write_text(json.dumps(timing,indent=2)+'\n')
        delta=origin+offset-arm.ee();move=a.output/f'move{i}';capture=a.output/f'pose{i}'
        attempt=0
        while move.exists():
            prior=json.loads((move/'report.json').read_text())
            if prior.get('motion_commanded'):raise RuntimeError('Prior motion without a complete observation; inspect before any retry')
            attempt+=1;move=a.output/f'move{i}_retry{attempt}'
        cmd=[sys.executable,str(folder/'move_capture.py'),'--hub-root',str(a.hub_root),'--arm',arm.name,'--camera',r['camera'],
            '--delta',*[format(v,'.10f') for v in delta],'--output',str(move),'--observation-output',str(capture),
            '--execute',('--level-reference' if a.level_config else '--axis-reference'),str(a.baseline/'report.json')]
        if a.level_config:cmd.extend(['--level-config',str(a.level_config)])
        if i==a.review_monotonic_retreat_stage:cmd.append('--review-monotonic-retreat')
        if i in self_reviews:cmd.extend(['--self-review',self_reviews[i]])
        print(json.dumps(dict(stage=i,phase='preflight_then_move',delta_m=delta.tolist())),flush=True)
        stage_started=time.time()
        with move.with_suffix('.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
        report=json.loads((move/'report.json').read_text())
        if not report.get('motion_commanded') or 'result' not in report:
            raise RuntimeError(f'Segment {i} refused; see {move}')
        observation=json.loads((capture/'report.json').read_text())
        if observation['frame_s']!=report['after_frame_s']:raise RuntimeError('Observation differs from settled move frame')
        previous=observation
        timing['stages'].append(dict(stage=i,elapsed_s=time.time()-stage_started,capture_wait_s=report['capture_gate']['elapsed_s']))
        timing['elapsed_s']=time.time()-timing['started_s']
        (a.output/'timing.json').write_text(json.dumps(timing,indent=2)+'\n')
        print(json.dumps(dict(stage=i,phase='captured',capture=str(capture))),flush=True)

if __name__=='__main__':main()
