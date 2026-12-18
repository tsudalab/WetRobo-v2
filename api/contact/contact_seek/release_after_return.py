"""Release a visually reviewed flask after returning to its measured support.

Checked 2026-10-12. Requires this episode's successful lift and actual descent,
fresh stationary images and matching pose. This does not independently detect
support contact: the caller must inspect the flask on the table before using it.
Uses only public timed grip; native guards and current lease remain required.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--lift-report',type=Path,required=True)
    p.add_argument('--return-report',type=Path,required=True)
    p.add_argument('--translation-report',type=Path,
                   help='Optional same-episode guarded carry; caller must review new support')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance,identity
    from finish_grasp import validate_review,capture
    lift=json.loads(a.lift_report.read_text()); returned=json.loads(a.return_report.read_text())
    arm=Arm(lift['before']['arm']); views=json.loads(a.reviewed_views.read_text())
    report={'before':arm.state(),'lift_report':str(a.lift_report),'return_report':str(a.return_report),
            'dispatch_attempted':False,'support_classification':'caller visually reviewed return, not force-certified'}
    try:
        if a.execute and not identity.load_token(arm.name):raise RuntimeError('Own lease required')
        report['review']=validate_review(views,arm.q(),arm.name,time.time(),'side')
        if returned.get('error') or returned.get('operation',{}).get('status') not in ('contact_not_detected','contact_candidate','load_event_unclassified'):
            raise RuntimeError('No completed guarded return')
        if max(abs(arm.q()-np.array(returned['after']['q_rad'])))>.0015:
            raise RuntimeError('Return pose changed')
        jaw=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
        prior=np.asarray(lift['jaw_before']['jaw_point_m'])
        if a.translation_report is not None:
            carry=json.loads(a.translation_report.read_text())
            if (carry.get('error') or not carry.get('dispatch_attempted')
                or carry.get('lift_report') != str(a.lift_report.resolve())
                or carry.get('after',{}).get('arm') != arm.name
                or not carry.get('payload_sweep',{}).get('ok')):
                raise RuntimeError('No matching completed guarded payload carry')
            delta=np.asarray(carry.get('measured_jaw_delta_m'),float)
            if delta.shape != (3,) or not np.isfinite(delta).all() or np.linalg.norm(delta)>.07:
                raise RuntimeError('Invalid measured carry displacement')
            prior=prior+delta
            report['translation_report']=str(a.translation_report)
            report['measured_carry_delta_m']=delta.tolist()
            report['support_classification']='caller visually reviewed NEW support; translated same-episode grasp height; not force-certified'
        distance=float(np.linalg.norm(jaw-prior))
        report['distance_from_this_episode_pre_lift_jaw_m']=distance
        if distance>.008:raise RuntimeError('Not yet back near the observed supported pose')
        report['image_before']=capture('side',a.output,'release-before')
        if a.execute:
            report['dispatch_attempted']=True
            report['gripper_result']=arm.grip(.8,duration_s=1.)
        report['image_after']=capture('side',a.output,'release-after')
    except Exception as exc:
        report['error']=str(exc)
    finally:
        report['after']=arm.state()
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
