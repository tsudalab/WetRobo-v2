"""Fresh public-API audit for an empty-tool paired-source hover, 2026-10-17.

Replans from live measured state. The paired source is an explicitly uncertain
cap-height hypothesis; standoff and lift are reviewed run inputs. No motion.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--paired',type=Path,required=True)
    p.add_argument('--index',type=int,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--standoff-m',type=float,required=True)
    p.add_argument('--lift-m',type=float,required=True)
    p.add_argument('--horizontal-offset-robot',type=float,nargs=3,default=[0.,0.,0.],
        help='Inspected free staging offset, perpendicular to runtime vertical')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    arm=Arm(a.arm);paired=json.loads(a.paired.read_text());c=paired['candidates'][a.index]
    axis=np.array(c['axis']);up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    horizontal=np.asarray(a.horizontal_offset_robot,float)
    if not np.isfinite(horizontal).all() or abs(horizontal@up)>1e-6:
        raise ValueError('Staging offset must be finite and horizontal')
    goal=np.array(c['source_plan']['goal'])-axis*a.standoff_m+up*a.lift_m+horizontal
    a.output.mkdir(parents=True,exist_ok=False)
    plan=plan_pose(arm,goal,axis);audit=audit_sweep(arm,plan,a.camera,False,[],a.output/'sweep')
    result=[dict(candidate_index=a.index,hover_plan=plan,audit=audit,source=str(a.paired),
                 horizontal_offset_robot_m=horizontal.tolist())]
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(valid=plan['valid'],reasons=plan['reasons'],audit=audit),indent=2))


if __name__=='__main__':main()
