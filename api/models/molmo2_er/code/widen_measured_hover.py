"""Widen empty jaws at a freshly measured clear hover, checked 2026-10-12.

Public grip only. Requires reviewed stationary views, a fresh calibrated support
plane, and the entire widest tool mesh at least 40mm above that support. Visual
review of neighboring objects is still required; this is not a grasp detector.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from finish_grasp import capture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--ratio',type=float,default=.8)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();obs=json.loads((a.run_dir/'observation.json').read_text())
    sys.path.insert(0,str(a.hub_root))
    from hub import clearance,vision
    from hub.motion import Arm
    arm=Arm(obs['arm']);folder=a.run_dir/f'widen-hover-{time.time_ns()}';folder.mkdir()
    report={'before':arm.state(),'requested_ratio':a.ratio,'dispatch_attempted':False}
    try:
        views=json.loads(a.reviewed_views.read_text())
        latest=max(f['frame_unix_s'] for f in views['frames'])
        if not views['stationary'] or not 0<=time.time()-latest<300:raise RuntimeError('Fresh reviewed empty-hand hover required')
        if np.max(abs(arm.q()-views['after']['q_rad']))>.0015:raise RuntimeError('Reviewed pose changed')
        if not .4<=arm.gripper()<=a.ratio<=.9:raise RuntimeError('Expected open jaws and bounded widening')
        r,origin=clearance.link6_pose(arm)
        basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
        rotation=(basis[1:]-basis[0]).T
        if not np.allclose(rotation,obs['camera_to_robot_rotation'],atol=1e-6,rtol=0):raise RuntimeError('Calibration changed')
        frame=vision.snapshot(obs['camera'])
        if not 0<=frame.age_s<2:raise RuntimeError('Fresh support frame required')
        h,w=frame.rgb.shape[:2];point=np.array(obs['table_point_raw_fractions'])*[w-1,h-1]
        plane=vision.table_plane(frame,table_pixel=tuple(point))
        points=np.vstack([clearance.tool_model(ratio)@r.T+origin for ratio in np.linspace(arm.gripper(),a.ratio,9)])
        camera=(points-basis[0])@rotation
        heights=camera@np.array(plane['normal'])+plane['offset_m']
        up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
        sign=np.sign(np.dot(np.array(plane['normal']),rotation.T@up))
        minimum=float((heights*sign).min());report['minimum_tool_support_height_m']=minimum
        if minimum<.04:raise RuntimeError('Measured tool hover under40mm; lift first')
        report['image_before']=capture(obs['camera'],folder,'widen-hover-before')
        if a.execute:
            report['dispatch_attempted']=True;report['gripper_result']=arm.grip(a.ratio)
        report['image_after']=capture(obs['camera'],folder,'widen-hover-after')
    except Exception as exc:report['error']=str(exc)
    finally:
        report['after']=arm.state();(folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({'report':str(folder/'report.json'),**report}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
