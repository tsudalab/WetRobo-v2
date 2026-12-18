"""Read-only public-API top-grasp hover audit; first tried 2026-10-17.

Target comes from this episode's support/silhouette measurement. Down derives
from runtime gravity. This is a distant hover hypothesis, not a grasp or contact
certificate; the resulting actual image must be inspected before descent.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--lift-m',type=float,required=True)
    p.add_argument('--horizontal-offset-robot',nargs=3,type=float,default=[0.,0.,0.],
        help='Inspected free staging offset in robot metres, perpendicular to runtime vertical')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--tilt-deg',type=float,default=0.,help='Explicit search hypothesis away from down, up to35 degrees')
    p.add_argument('--tilt-toward-robot',type=float,nargs=3,help='Horizontal direction; projected onto runtime support plane')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    arm=Arm(a.arm,token='')
    target=json.loads(a.target.read_text())['selections']['body_front_hypothesis']
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    axis=arm.down_axis()
    if not 0<=a.tilt_deg<=35:raise ValueError('Search tilt must be0--35 degrees')
    if a.tilt_deg:
        if a.tilt_toward_robot is None:raise ValueError('Tilt direction required')
        toward=np.asarray(a.tilt_toward_robot,float)
        toward-=up*(toward@up)
        if not np.isfinite(toward).all() or np.linalg.norm(toward)<1e-8:raise ValueError('Horizontal tilt direction required')
        toward/=np.linalg.norm(toward)
        axis=np.cos(np.radians(a.tilt_deg))*axis+np.sin(np.radians(a.tilt_deg))*toward
    offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
    if np.linalg.norm(offset[:2])>1e-9:raise RuntimeError('Axial jaw required')
    horizontal=np.asarray(a.horizontal_offset_robot,float)
    if not np.isfinite(horizontal).all() or abs(horizontal@up)>1e-6:
        raise ValueError('Staging offset must be finite and horizontal')
    goal=np.array(target['point_robot_m'])+a.lift_m*up+horizontal-offset[2]*axis
    a.output.mkdir(parents=True,exist_ok=False)
    plan=plan_pose(arm,goal,axis)
    audit=audit_sweep(arm,plan,a.camera,False,[],a.output/'sweep') if plan['valid'] else {'ok':False,'reasons':['Invalid numerical plan']}
    report=[dict(candidate_index=0,hover_plan=plan,audit=audit,target=str(a.target),lift_m=a.lift_m,horizontal_offset_robot_m=horizontal.tolist(),tilt_hypothesis_deg=a.tilt_deg,hardware_motion=False)]
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
