"""Read-only jaw-roll hypothesis from a fresh horizontal flask axis, 2026-10-17.

Uses accepted camera calibration and measured mounted tool axes. Reports both
parallel-jaw-equivalent angles and registered proposal bounds, never enables a
joint or commands hardware. Image marks and a horizontal flask axis are inputs
requiring visual review, not a certified grasp or metric object reconstruction.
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
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--long-axis-upright',type=float,nargs=4,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub import clearance,vision
    from hub.motion import Arm
    from derive_tool_roll import closing_roll_candidates
    from lift_route import upright_to_raw
    obs=json.loads((a.observation/'report.json').read_text())
    data=np.load(a.observation/'frame.npz')
    h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics']
    if not 0<=time.time()-obs['frame_s']<300:raise RuntimeError('Fresh observation required')
    arm=Arm(a.arm,token='')
    if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:raise RuntimeError('Measured pose changed')
    basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
    rot=(basis[1:]-basis[0]).T
    up=-arm.down_axis()
    rays=[]
    for pixel in np.array(a.long_axis_upright).reshape(2,2):
        u,v=upright_to_raw(pixel,w,h,obs['rotation_cw_deg'])
        ray=rot@np.array([(u-cx)/fx,(v-cy)/fy,1.])
        if abs(ray@up)<1e-6:raise RuntimeError('Ray parallel to support')
        rays.append(ray/(ray@up))
    desired=np.cross(up,rays[1]-rays[0]);desired/=np.linalg.norm(desired)
    mounted,_=clearance.link6_pose(arm)
    solution=closing_roll_candidates(mounted[:,1],mounted[:,2],desired)
    bounds=json.loads((Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())['proposed_limits_fields']['tool_roll_joint_rad']
    q6=float(arm.q()[5])
    result=dict(hardware_motion=False,observation=str(a.observation),
        long_axis_upright=a.long_axis_upright,desired_closing_direction_robot=desired.tolist(),
        current_tool_axis_robot=mounted[:,2].tolist(),current_closing_axis_robot=mounted[:,1].tolist(),
        solution=solution,current_q6_rad=q6,conservative_bounds_rad=bounds,
        candidates=[dict(angle_deg=angle,target_q6_rad=q6+np.radians(angle),
            inside_proposed_bounds=bool(bounds[0]<=q6+np.radians(angle)<=bounds[1]))
            for angle in solution['angle_candidates_deg']],
        limitation='Assumes horizontal flask axis and measured-model positive q6 = positive mounted-z roll; requires current-direction qualification and fresh sweep before motion.')
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


if __name__=='__main__':main()
