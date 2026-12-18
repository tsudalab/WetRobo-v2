"""Run measured local calibration and independent image-goal validation, 2026-10-16.

Requires an own lease, a fresh reviewed baseline and observation-specific tool
selection. Moves only through existing deterministic guarded adapters. Records
each phase and stops on failure without silently replaying any physical action.

Reuse audit 2026-11-07: this is the existing entrypoint named by the workspace's
empirical-image-calibration/SKILL.md, read before manipulation. Also inspected
run-contact-placement; it orchestrates placement, not local image calibration.
Extend this workflow's argument handoffs to collect_empirical/probe_image_goal;
their optional level mode calls move_reviewed.move_path_and_capture. No
calibration, tracking, IK or controller implementation is copied or replaced.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from PIL import Image
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--run',type=Path,required=True)
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--outward',nargs=3,type=float,required=True)
    p.add_argument('--excursions',nargs=3,type=float,default=[.06,.05,.05],
                   help='Inspected outward, signed vertical, transverse metre excursions')
    p.add_argument('--image-delta-norm',nargs=2,type=float,required=True,help='Test displacement as fractions of current image width/height')
    p.add_argument('--park-on-success',action='store_true')
    p.add_argument('--resume',action='store_true',help='Reviewed continuation of an interrupted collection, never automatic motion retry')
    p.add_argument('--level-config',type=Path,help='Use the existing level-closing objective for collection and validation')
    p.add_argument('--self-review-stage',nargs=2,action='append',default=[],metavar=('STAGE','REVIEW_JSON'))
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import identity,leases
    baseline=json.loads((a.baseline/'report.json').read_text())
    if not a.selection.is_file():raise RuntimeError('Review current gripper selection before running')
    arm=Arm(baseline['after']['arm']);token=identity.load_token(arm.name)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(arm.name,token)
    expected=baseline
    if a.resume:
        for i in range(1,5):
            pose=a.run/'samples'/f'pose{i}/report.json'
            if not pose.exists():break
            expected=json.loads(pose.read_text())
        from hub import vision
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/flask_cycles/visual_lift'))
        from verify_lift import background_check
        import cv2
        frame=vision.snapshot(baseline['camera'])
        source=(a.run/'samples'/f'pose{i-1}' if i>1 else a.baseline) if not pose.exists() else pose.parent
        before=cv2.cvtColor(np.array(Image.open(source/'raw.png')),cv2.COLOR_RGB2GRAY)
        check=background_check(before,cv2.cvtColor(frame.rgb,cv2.COLOR_RGB2GRAY),np.zeros_like(before))
        if frame.age_s>2 or not check['ok']:raise RuntimeError('Fresh image changed since the last completed collection step')
    # Reviewed resume already checks fresh imagery above. The collector
    # remeasures settling before its next segment and keeps prior receipts.
    if not a.resume and np.max(np.abs(arm.q()-expected['after']['q_rad']))>.0015:
        raise RuntimeError('Current arm no longer matches reviewed baseline')
    a.run.mkdir(parents=True,exist_ok=True)
    state_path=a.run/'workflow.json'
    if state_path.exists() and not a.resume:raise RuntimeError('Existing workflow: inspect its receipts; do not replay moves blindly')
    folder=Path(__file__).resolve().parent
    state=dict(status='running',started_s=time.time(),baseline=str(a.baseline),selection=str(a.selection),
        selection_sha256=hashlib.sha256(a.selection.read_bytes()).hexdigest(),phases=[],
        scope='local image-position calibration, not global metric calibration or flask placement')
    if a.resume:
        old=json.loads(state_path.read_text())
        if old['status']!='review_required' or old['failed_phase']!='collect':raise RuntimeError('Only reviewed interrupted collection can resume here')
        if old['selection_sha256']!=state['selection_sha256'] or old['baseline']!=state['baseline']:
            raise RuntimeError('Baseline or selection differs from the interrupted workflow')
        state=old;state.setdefault('resumes',[]).append(dict(started_s=time.time(),self_reviews=a.self_review_stage,prior_error=state.get('error')))
        state['status']='running';state.pop('error',None)
    def save():state_path.write_text(json.dumps(state,indent=2)+'\n')
    def step(name,script,args):
        count=sum(r['name']==name for r in state['phases'])
        log_name=f'{name}-{count+1}.log' if count else f'{name}.log'
        row=dict(name=name,status='running',started_s=time.time(),log=str(a.run/log_name))
        state['phases'].append(row);save();print(json.dumps(dict(phase=name,status='started')),flush=True)
        try:
            with Path(row['log']).open('w') as log:
                subprocess.run([sys.executable,str(folder/script),*map(str,args)],stdout=log,stderr=subprocess.STDOUT,check=True)
            row['status']='completed'
        except Exception:
            row['status']='failed';raise
        finally:
            row['elapsed_s']=time.time()-row['started_s'];save()
        print(json.dumps(dict(phase=name,status=row['status'],elapsed_s=row['elapsed_s'])),flush=True)
    save()
    try:
        collect_args=['--hub-root',a.hub_root,'--baseline',a.baseline,
            '--output',a.run/'samples','--outward',*[format(v,'.10f') for v in a.outward],
            '--excursions',*[format(v,'.10f') for v in a.excursions]]
        if a.resume:collect_args.append('--resume')
        if a.level_config:collect_args.extend(['--level-config',a.level_config])
        for stage,path in a.self_review_stage:collect_args.extend(['--self-review-stage',stage,path])
        step('collect','collect_empirical.py',collect_args)
        poses=[a.run/'samples'/f'pose{i}' for i in range(1,5)]
        track=['--hub-root',a.hub_root,'track','--baseline',a.baseline,'--selection',a.selection,
               '--samples',*poses,'--affine','--holdout-last']
        fit=a.run/'validated_direct_affine/report.json'
        step('fit_and_holdout','empirical_motion.py',track+['--output',fit.parent])
        measured=json.loads(fit.read_text())
        if measured['motion_rank']!=3 or measured['rows'][-1]['prediction_error_px']>2:
            raise RuntimeError('Independent holdout failed; no probe will be dispatched')
        width,height=Image.open(a.baseline/'raw.png').size
        delta=np.array(a.image_delta_norm)*[width,height]
        probe_args=['--hub-root',a.hub_root,'--fit',fit,
            '--image-delta',*[format(v,'.10f') for v in delta],'--output',a.run/'image_goal01']
        if a.level_config:probe_args.extend(['--level-config',a.level_config])
        step('image_goal','probe_image_goal.py',probe_args)
        step('verify_frozen_fit','empirical_motion.py',['--hub-root',a.hub_root,'track','--baseline',a.baseline,
            '--selection',a.selection,'--samples',*poses,a.run/'image_goal01/pose','--affine',
            '--fixed-fit',fit,'--output',a.run/'image_goal_check'])
        step('summarize','summarize_empirical.py',['--hub-root',a.hub_root,'--run',a.run])
        result=json.loads((a.run/'summary.json').read_text())
        if not result['image_goal_test_passed']:raise RuntimeError('Actual image goal failed; preserve observations for correction')
        state['validated_s']=time.time();state['calibration_elapsed_s']=state['validated_s']-state['started_s'];save()
        if a.park_on_success:
            step('park','park_arm.py',['--hub-root',a.hub_root,'--arm',arm.name,'--camera',baseline['camera'],'--output',a.run/'park'])
        state['status']='completed'
        state.pop('failed_phase',None)
    except Exception as exc:
        state['status']='review_required';state['error']=f'{type(exc).__name__}: {exc}'
        state['failed_phase']=state['phases'][-1]['name'] if state['phases'] else 'preflight'
        raise
    finally:
        state['finished_s']=time.time();state['elapsed_s']=state['finished_s']-state['started_s'];save()
        if state['status']=='completed':
            from workflow_timing import summarize
            (a.run/'workflow_timing.json').write_text(json.dumps(summarize(a.run),indent=2)+'\n')
        print(json.dumps(state,indent=2),flush=True)


if __name__=='__main__':main()
