"""Optimize public tool pointing for a level carried flask, 2026-10-17.

Read-only diagnostic of paired_reach hypotheses. Search pointing direction and
cap position while preserving the carried support normal and body-centre goal.
Uses only the unchanged public move predictor; never sends joints or motion.
Successful numerical candidates still require fresh source/route/payload audit.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


def plan_level_destination(arm, *, source_rotation, body_goal, initial_axis,
                           jaw_offset_from_body=(0., 0., 0.), source_normal=None,
                           target_normal=None, solver='position_axis',
                           max_nfev=45, position_scale_m=.01, normal_scale=.1):
    """Read-only pointing/position fit; measured attachment is caller evidence.

    Extracted 2026-10-24 for sequential transfer previews. Defaults hypothesize a
    level source. Returned endpoint errors and plan validity are separate; neither
    establishes intervening clearance, physical attachment or actual support.
    """
    from hub.motion import SITE_IN_LINK6
    from validate_pose import plan_pose, _pose
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    sr = np.asarray(source_rotation, float)
    vectors = [np.asarray(v, float) for v in (body_goal, initial_axis,
        jaw_offset_from_body, up if source_normal is None else source_normal,
        up if target_normal is None else target_normal)]
    if (sr.shape != (3, 3) or not np.isfinite(sr).all()
            or not np.allclose(sr.T @ sr, np.eye(3), atol=1e-6)
            or not np.isclose(np.linalg.det(sr), 1.)
            or any(v.shape != (3,) or not np.isfinite(v).all() for v in vectors)):
        raise ValueError('Finite rigid source frame and three-vectors required')
    bodygoal, axis, rel, sn, tn = vectors
    if any(np.linalg.norm(v) < 1e-8 for v in (axis, sn, tn)):
        raise ValueError('Nonzero axis and normals required')
    if (not isinstance(max_nfev, int) or isinstance(max_nfev, bool) or max_nfev < 1
            or not all(np.isfinite(v) and v > 0 for v in (position_scale_m, normal_scale))):
        raise ValueError('Positive fit budget and residual scales required')
    axis = axis / np.linalg.norm(axis)
    sn = sn / np.linalg.norm(sn); tn = tn / np.linalg.norm(tn)
    q = np.asarray(arm.q(), float).copy()
    offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
    if np.linalg.norm(offset[:2]) > 1e-9:
        raise ValueError('Axial jaw offset required')
    fixed = Rotation.from_euler('xyz', SITE_IN_LINK6).as_matrix().T
    goal = bodygoal + rel - offset[2]*axis
    initial = np.r_[np.arctan2(axis[1], axis[0]), np.arcsin(axis[2]),
                    np.clip(goal, arm.wmin+1e-6, arm.wmax-1e-6)]

    def evaluate(x, details=False):
        az, el = x[:2]
        direction = np.array([np.cos(az)*np.cos(el), np.sin(az)*np.cos(el), np.sin(el)])
        try:
            plan = plan_pose(arm, x[2:], direction, solver=solver)
            origin, end_rotation = _pose(arm, np.asarray(plan['nominal_terminal_q']))
            rotation = end_rotation @ sr.T
            actual_axis = end_rotation @ fixed[:, 2]
            body = origin + offset[2]*actual_axis - rotation @ rel
            normal = rotation @ sn
            if details:
                return dict(plan=plan, body_error_m=float(np.linalg.norm(body-bodygoal)),
                    tilt_deg=float(np.degrees(np.arccos(np.clip(tn @ normal, -1, 1)))),
                    axis=direction.tolist(), predicted_body_m=body.tolist(),
                    predicted_normal=normal.tolist())
            return np.r_[(body-bodygoal)/position_scale_m, (normal-tn)/normal_scale,
                plan['residuals']['nominal_terminal']['tool_axis_deg']/10]
        finally:
            arm.ik.update_configuration(q)

    fit = least_squares(evaluate, initial,
        bounds=(np.r_[-np.inf, -np.pi/2, arm.wmin], np.r_[np.inf, np.pi/2, arm.wmax]),
        diff_step=2e-3, max_nfev=max_nfev, xtol=1e-5, ftol=1e-5, gtol=1e-5)
    result = evaluate(fit.x, True)
    result.update(nfev=fit.nfev, optimizer_success=bool(fit.success), motion_commanded=False)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--paired',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--closing-limit-deg',type=float,default=90)
    p.add_argument('--minimum-vertical',type=float,default=-1)
    p.add_argument('--lift-m',type=float,default=0,help='Read-only destination hover height above the support')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance
    from validate_pose import plan_pose
    arm=Arm(a.arm);data=json.loads(a.paired.read_text())
    ratio=arm.gripper();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=arm.profile['tool']['jaw_point_link6_m'][2]
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    rel=np.array(data['source_cap_robot_m'])-data['source_centre_robot_m']
    bodygoal=np.array(data['destination_centre_robot_m'])+a.lift_m*up;results=[]
    for i,c in enumerate(data['candidates']):
        q=np.array(c['source_plan']['nominal_terminal_q']);arm.ik.update_configuration(q)
        pose=arm.ik.forward_kinematics();sr=pose.rotation().as_matrix()
        closing=sr@fixed@mount
        closing_tilt=float(np.degrees(np.arcsin(np.clip(abs(closing[:,1]@up),0,1))))
        if closing_tilt>a.closing_limit_deg or np.array(c['axis'])@up<a.minimum_vertical:continue
        class FrozenRPC:
            def __getattr__(self,name):
                if name==f'get_{arm.side}_ee_pose':return lambda:pose
                raise RuntimeError('No physical command: '+name)
        arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda j,s:gains[j,s]
        result=plan_level_destination(arm, source_rotation=sr, body_goal=bodygoal,
            initial_axis=c['axis'], jaw_offset_from_body=rel, solver='legacy')
        closing=sr@fixed@mount
        closing_tilt=float(np.degrees(np.arcsin(np.clip(abs(closing[:,1]@up),0,1))))
        result.update(source_index=i,source_axis=c['axis'],source_closing_tilt_deg=closing_tilt,lift_m=a.lift_m)
        results.append(result);a.output.write_text(json.dumps(results,indent=2)+'\n')
        print(json.dumps({k:v for k,v in result.items() if k!='plan'}|{'plan_valid':result['plan']['valid']}),flush=True)


if __name__=='__main__':main()
