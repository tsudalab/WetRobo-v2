"""Preview a vertical/oblique lift with measured pointing, 2026-10-22.

Uses runtime vertical and current flange feedback. Does not move; execute only
through a fresh public path check and reviewed motion adapter.

Reuse audit, 2026-10-24: find_api and the candidate entrypoints were checked.
point-tool-down commands a downward tool axis; this existing read-only planner
preserves or adjusts measured pointing and accounts for the runtime jaw offset.
reviewed-vertical-move and move_and_plan_grasp compose this lower planning layer;
reach-tool-angle handles axial roll rather than vertical translation. This file
continues to import Arm and validate_pose.plan_reviewed_approach instead of
implementing IK or actuation. The duration_s extension only forwards the public
predictor's existing argument, matching the execution adapter's duration.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.spatial.transform import Rotation

from types import SimpleNamespace

def translation_target(arm, *, distance_m, lateral_delta=(0,0,0), yaw_deg=0.,
                       toward_down_deg=0., body_axis_review=None, body_turn_deg=0.,
                       point_down=False):
    """Compute a jaw-relative goal from current state and runtime tool geometry.

    Extracted2026-10-25 for reuse by both existing public path adapters.
    No IK or motion; explicit distances/angles are caller hypotheses.
    point_down reuses Arm.down_axis at call time, preserving the requested jaw
    translation through the existing runtime-offset calculation. Reuse audit
    found point-tool-down for flange-fixed pointing; extend this jaw-relative
    planner instead of introducing another pose or camera implementation.
    """
    a=SimpleNamespace(**locals())
    if a.body_axis_review is not None:a.body_axis_review=Path(a.body_axis_review)
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    original_axis = arm.tool_axis()
    if not np.isfinite(a.yaw_deg): raise ValueError('Finite yaw required')
    axis = Rotation.from_rotvec(up*np.radians(a.yaw_deg)).apply(original_axis)
    if a.point_down:
        if a.yaw_deg or a.toward_down_deg or a.body_axis_review is not None:
            raise ValueError('Choose runtime down or another pointing request')
        axis = np.asarray(arm.down_axis(), float)
    if a.toward_down_deg:
        turn_axis = np.cross(axis, -up)
        if not np.isfinite(a.toward_down_deg) or np.linalg.norm(turn_axis) < 1e-8:
            raise ValueError('Finite nondegenerate pointing change required')
        axis = Rotation.from_rotvec(turn_axis/np.linalg.norm(turn_axis)*np.radians(a.toward_down_deg)).apply(axis)
    body_axis=None
    if a.body_axis_review:
        if a.yaw_deg or a.toward_down_deg:raise ValueError('Body alignment cannot be combined with another pointing objective')
        review=json.loads(a.body_axis_review.read_text())
        observed=json.loads((Path(review['source'])/'report.json').read_text())
        if np.max(abs(arm.q()-observed['after']['q_rad']))>.003:raise RuntimeError('Body axis belongs to another pose')
        body_axis=np.asarray(review['axis_robot_hypothesis'],float);body_axis/=np.linalg.norm(body_axis)
        turn_axis=np.cross(body_axis,up);required=np.arccos(np.clip(body_axis@up,-1,1))
        if not 0<a.body_turn_deg<=60 or np.linalg.norm(turn_axis)<1e-8:raise ValueError('Bounded nondegenerate body turn required')
        axis=Rotation.from_rotvec(turn_axis/np.linalg.norm(turn_axis)*min(np.radians(a.body_turn_deg),required)).apply(original_axis)
    lateral = np.asarray(a.lateral_delta, float)
    if not np.isfinite(lateral).all() or abs(lateral @ up) > 1e-5:
        raise ValueError('Lateral displacement must be finite and perpendicular to runtime vertical')
    offset = arm.profile['tool']['jaw_point_link6_m'][2]
    delta = a.distance_m*up+lateral+offset*(original_axis-axis)
    return dict(goal_m=(arm.ee()+delta).tolist(), delta_m=delta.tolist(),
                tool_axis=axis.tolist(), up=up.tolist(), lateral_delta_m=lateral.tolist(),
                body_axis=None if body_axis is None else body_axis.tolist(),
                distance_m=distance_m, yaw_hypothesis_deg=yaw_deg,
                toward_down_hypothesis_deg=toward_down_deg, point_down=bool(point_down))


def plan_vertical_translation(*, hub_root, arm, distance_m, output, solver='legacy',
                              lateral_delta=(0,0,0), yaw_deg=0., toward_down_deg=0.,
                              body_axis_review=None, body_turn_deg=0., duration_s=None):
    """Plan from current feedback and runtime vertical without commanding motion."""
    a=SimpleNamespace(**locals())
    for key in ["hub_root","output","body_axis_review"]:
        value=getattr(a,key)
        if value is not None:setattr(a,key,Path(value))
    sys.path.insert(0, str(a.hub_root))
    sys.path.insert(0, str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_reviewed_approach as plan_pose, _pose
    arm = Arm(a.arm)
    target = translation_target(arm, distance_m=distance_m, lateral_delta=lateral_delta,
        yaw_deg=yaw_deg, toward_down_deg=toward_down_deg,
        body_axis_review=body_axis_review, body_turn_deg=body_turn_deg)
    goal, axis = np.asarray(target['goal_m']), np.asarray(target['tool_axis'])
    up, lateral = np.asarray(target['up']), np.asarray(target['lateral_delta_m'])
    body_axis = None if target['body_axis'] is None else np.asarray(target['body_axis'])
    plan = plan_pose(arm, goal, axis, solver=a.solver, duration_s=a.duration_s)
    report = dict(distance_m=a.distance_m, tool_axis=axis.tolist(),
                  lateral_delta_m=lateral.tolist(), yaw_hypothesis_deg=a.yaw_deg,
                  toward_down_hypothesis_deg=a.toward_down_deg,
                  plan=plan, motion_commanded=False)
    if plan['valid']:
        _, initial_rotation = _pose(arm, np.asarray(plan['start_q']))
        _, final_rotation = _pose(arm, np.asarray(plan['nominal_terminal_q']))
        body_up = final_rotation @ initial_rotation.T @ (up if body_axis is None else body_axis)
        report['upright_error_deg'] = float(np.degrees(np.arccos(np.clip(body_up @ up, -1, 1))))
        report['payload_hypothesis'] = 'Reviewed initial body axis rigidly attached; predicted tilt is not visual attachment verification' if body_axis is not None else 'Initially upright bottle rigidly attached; predicted tilt is not visual attachment verification'
        report['body_axis_review']=None if a.body_axis_review is None else str(a.body_axis_review)
    with a.output.open('x') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    return report

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--solver', choices=['legacy','position_axis'], default='legacy')
    p.add_argument('--distance-m', type=float, required=True)
    p.add_argument('--duration-s', type=float,
                   help='Forward public motion duration; excludes setup and settling')
    p.add_argument('--lateral-delta', type=float, nargs=3, default=[0, 0, 0],
                   help='Optional displacement perpendicular to runtime vertical, metres')
    p.add_argument('--yaw-deg', type=float, default=0,
                   help='Optional tool-axis yaw about runtime vertical; preserves requested jaw translation')
    p.add_argument('--toward-down-deg', type=float, default=0,
                   help='Reviewed pointing-change hypothesis toward runtime down; no motion')
    p.add_argument('--body-axis-review', type=Path,
                   help='Multi-view image-line body-axis review; rotate body toward gravity')
    p.add_argument('--body-turn-deg', type=float, default=0.)
    p.add_argument('--output', type=Path, required=True)
    print(json.dumps(plan_vertical_translation(**vars(p.parse_args())),indent=2))

if __name__=='__main__':main()
