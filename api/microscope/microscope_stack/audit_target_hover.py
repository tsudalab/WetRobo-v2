"""Read-only tool sweep to a freshly measured cap hover, 2026-10-17.

Runtime axial jaw offset and gravity are used. Target metrology may be an
explicit silhouette/support hypothesis, which is suitable only for a distant
hover until image review. No actuator or profile change.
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
    p.add_argument('--axis-reference',type=Path,required=True)
    p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
    p.add_argument('--lift-m',type=float,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    arm=Arm(a.arm,token='')
    target=json.loads(a.target.read_text())['selections']['body_front_hypothesis']
    axis=np.array(json.loads(a.axis_reference.read_text())['tool_axis']);axis/=np.linalg.norm(axis)
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
    if np.linalg.norm(offset[:2])>1e-9: raise RuntimeError('Axial jaw required')
    goal=np.array(target['point_robot_m'])+a.lift_m*up-offset[2]*axis
    a.output.mkdir(parents=True,exist_ok=False)
    plan=plan_pose(arm,goal,axis)
    audit=audit_sweep(arm,plan,a.camera,False,[],a.output/'sweep') if plan['valid'] else {'ok':False,'reasons':['Invalid numerical plan']}
    report=[dict(candidate_index=0,hover_plan=plan,audit=audit,target=str(a.target),
                 lift_m=a.lift_m,axis_reference=str(a.axis_reference),hardware_motion=False)]
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(valid=plan['valid'],reasons=plan['reasons'],audit=audit),indent=2))


if __name__=='__main__':main()
