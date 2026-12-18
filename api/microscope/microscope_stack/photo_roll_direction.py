"""Read-only diagnosis of the operator's historical photo, 2026-10-17.

Projects the registered finger axis at the measured photo pose, then finds the
axial turn that points the pictured right finger toward a manually marked base.
This is an image-direction hypothesis, not a grasp or motion authorization.
The historical pose is used only for FK, never as a command. Mount alternatives
are diagnostic hypotheses; no registry reference or actuator state is changed.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import minimize_scalar


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--jaw-upright', type=float, nargs=2, required=True)
    p.add_argument('--base-upright', type=float, nargs=2, required=True)
    p.add_argument('--output', type=Path, required=True)
    a=p.parse_args(); sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm, SITE_IN_LINK6
    from hub import vision
    obs=json.loads((a.observation/'report.json').read_text())
    frame=np.load(a.observation/'frame.npz')
    fx,fy,cx,cy=frame['intrinsics']; h,w=frame['rgb'].shape[:2]
    if obs['rotation_cw_deg']!=90: raise ValueError('This photo uses CW90')
    origin_and_axes=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
    t=origin_and_axes[0]; r=(origin_and_axes[1:]-t).T
    arm=Arm(a.arm,token=''); q=np.array(obs['after']['q_rad'])
    pose=arm._fk_pose(q); origin=pose.translation()
    unmounted=pose.rotation().as_matrix()@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T
    def project(point):
        cam=(point-t)@r
        u=cam[0]/cam[2]*fx+cx; v=cam[1]/cam[2]*fy+cy
        return np.array([h-1-v,u])
    desired=np.array(a.base_upright)-a.jaw_upright; desired/=np.linalg.norm(desired)
    bounds=json.loads((Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())['proposed_limits_fields']['tool_roll_joint_rad']
    results=[]
    for mount in [arm.profile['tool']['mount_rotation_deg'],55.,60.]:
        mounted=unmounted@Rotation.from_euler('z',mount,degrees=True).as_matrix()
        jaw=origin+mounted@np.array(arm.profile['tool']['jaw_point_link6_m'])
        centre=project(jaw)
        sign=1 if (project(jaw+.03*mounted[:,1])-centre)[0]>0 else -1
        def direction(angle):
            v=mounted@Rotation.from_euler('z',angle,degrees=True).as_matrix()[:,1]*sign
            screen=project(jaw+.03*v)-centre
            return screen/np.linalg.norm(screen)
        def loss(angle): return float(1-direction(angle)@desired)
        grid=np.arange(-180.,180.1,.5); best=float(grid[np.argmin([loss(x) for x in grid])])
        fit=minimize_scalar(loss,bounds=(max(-180,best-1),min(180,best+1)),method='bounded')
        angle=float(fit.x); target=float(q[5]+np.radians(angle))
        results.append(dict(mount_hypothesis_deg=mount,right_finger_model_sign=sign,
                            desired_roll_deg=angle,photo_q6_rad=float(q[5]),target_q6_rad=target,
                            inside_conservative_limits=bool(bounds[0]<=target<=bounds[1]),
                            model_screen_direction_before=direction(0).tolist(),
                            model_screen_direction_after=direction(angle).tolist()))
    report=dict(hardware_motion=False,photo_observation=str(a.observation),
                manual_jaw_upright=a.jaw_upright,manual_base_upright=a.base_upright,
                conservative_limits_rad=bounds,results=results,
                limitations=['Historical photo only; fresh target required before approach.',
                             'Model-to-real fingertip mismatch remains unvalidated.',
                             'Toward-base image direction does not certify cap overlap or depth.'])
    a.output.write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2))


if __name__=='__main__': main()
