"""Lower a carried flask toward this episode's measured support height.

Created 2026-10-13. Runtime jaw height determines descent on the same support;
no saved joint command is replayed. A load event never authorizes release. Caller
must review the supported flask and use the separate guarded release adapter.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--lift-report',type=Path,required=True)
    p.add_argument('--carry-report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance
    from finish_grasp import capture
    lift=json.loads(a.lift_report.read_text());carry=json.loads(a.carry_report.read_text())
    obs=json.loads(Path(carry['payload_assumptions']['source_observation']).read_text())
    camera=obs['camera']
    arm=Arm(lift['before']['arm']);report={'before':arm.state(),'dispatch_attempted':False,'camera':camera,
          'lift_report':str(a.lift_report),'carry_report':str(a.carry_report)}
    try:
        if carry.get('error') or not carry.get('dispatch_attempted') or carry.get('lift_report')!=str(a.lift_report.resolve()):
            raise RuntimeError('Matching completed carry required')
        if max(abs(arm.q()-np.array(carry['after']['q_rad'])))>.0015:
            raise RuntimeError('Arm changed since carry')
        up=np.asarray(arm.profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
        current=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
        prior=np.asarray(lift['jaw_before']['jaw_point_m'])
        distance=float((current-prior)@up)
        report['measured_height_above_episode_grasp_m']=distance
        if not .01<distance<=.08:raise RuntimeError('Placement requires a different bounded approach')
        report['image_before']=capture(camera,a.output,'place-before')
        action=arm.descend_until_contact if a.execute else arm.plan_contact_descent
        report['dispatch_attempted']=a.execute
        report['operations']=[]
        # At most two decisive bounded descents, remeasuring between them. Any
        # load event ends the sequence; it is never followed by another descent.
        for index in range(2):
            current=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
            remaining=float((current-prior)@up)
            if remaining<=.01:break
            operation=action(min(.04,remaining),camera,duration_s=5.,ignore=['culture_flask',obs['object'],'gripper_finger'])
            report['operations'].append(operation);report['operation']=operation
            if not a.execute or operation.get('status')!='contact_not_detected':break
    except Exception as exc:
        report['error']=str(exc);report['error_report']=getattr(exc,'report',{})
    finally:
        report['after']=arm.state();report['finished_unix_s']=time.time();time.sleep(.3)
        report['image_after']=capture(camera,a.output,'place-after')
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:report.get(k) for k in ('error','dispatch_attempted','measured_height_above_episode_grasp_m','after')}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
