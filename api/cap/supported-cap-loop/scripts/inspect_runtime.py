"""Read-only live integration audit; created 2026-10-23.

Checks the public roll capability and real-model Cartesian planner with a frozen
feedback sample. The optional six-joint layout below is a model-only test: no
registry/profile file is changed and the frozen adapter exposes no actuator.
This does not establish path clearance, a grasp, or physical loop qualification.
"""
import argparse
import copy
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import numpy as np

from cap_loop import save
from hub_backend import require_calibration


def audit(hub_root, workspace_root, arm_name, camera, output, lift_m=.04):
    sys.path.insert(0,str(hub_root))
    sys.path.insert(0,str(Path(workspace_root)/'see/molmo_er_grasp'))
    from hub import identity, leases, vision
    from hub.motion import Arm
    from hub.multiview import snapshot_all
    from validate_pose import plan_pose

    token=identity.load_token(arm_name)
    if not token or not leases.check(arm_name,token):
        raise RuntimeError('Existing own lease required; audit never acquires or moves')
    leases.renew(arm_name,token)
    arm=Arm(arm_name,token=token)
    q=arm.q().copy();before=arm.state();axis=arm.tool_axis().copy()
    pose=arm._fk_pose(q);opening=arm.gripper()
    goal=arm.ee()-arm.down_axis()*lift_m
    record=dict(hardware_motion=False,started_s=time.time(),before=before,
                camera=camera,driven_joints=arm.profile.get('driven_joints'),
                limit='Read-only capability/model audit, not a physical loop replay')
    try:
        require_calibration(vision,camera);record['calibration_gate']='accepted'
    except Exception as exc:record['calibration_gate']=str(exc)
    try:
        record['maximum_roll']=arm.maximum_tool_roll(1)
        record['roll_available']=True
    except Exception as exc:
        record.update(roll_available=False,roll_refusal=str(exc))

    # Never modify the live arm or its profile. This adapter contains only
    # measured values, FK, runtime bounds and a frozen read of the EE pose.
    frozen=SimpleNamespace(
        name=arm.name,side=arm.side,profile=copy.deepcopy(arm.profile),ik=arm.ik,
        q=lambda:q.copy(),gripper=lambda:opening,_fk_pose=arm._fk_pose,
        joint_ranges=arm.joint_ranges,wmin=arm.wmin,wmax=arm.wmax,
        _gain=lambda i,positive:1.,
        rpc=SimpleNamespace(**{f'get_{arm.side}_ee_pose':lambda:pose}))
    record['model_only_plans']=[]
    for layout in ([0,1,2,3,4],[0,1,2,3,4,5]):
        frozen.profile=copy.deepcopy(arm.profile)
        frozen.profile['driven_joints']=layout
        plan=plan_pose(frozen,goal,axis,solver='position_axis')
        record['model_only_plans'].append(dict(
            modeled_layout=layout,valid=plan['valid'],reasons=plan['reasons'],
            wrist_preserved=bool(plan['predicted_q'][5]==q[5]),plan=plan))
    record['views']=snapshot_all(arm=arm_name,output=Path(output)/'views')
    record['after']=arm.state();record['finished_s']=time.time()
    save(Path(output)/'report.json',record)
    return record


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root','workspace-root','arm','camera','output'):
        parser.add_argument('--'+name,required=True)
    args=parser.parse_args()
    result=audit(args.hub_root,args.workspace_root,args.arm,args.camera,args.output)
    print(json.dumps({k:v for k,v in result.items() if k not in ('model_only_plans','views')}))
    print(json.dumps(dict(plans=[{k:v for k,v in row.items() if k!='plan'} for row in result['model_only_plans']],
                          snapshot=result['views']['snapshot'],report=str(Path(args.output)/'report.json'))))
