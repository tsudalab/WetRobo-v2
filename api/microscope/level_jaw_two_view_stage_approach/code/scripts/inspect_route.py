"""Read-only level-jaw route evidence; first used 2026-10-28.

Reuse audit: find_api found clearance (tool geometry/path clearance),
align-grasp-direction (endpoint image alignment), reach-tool-angle (roll
execution), and empty-jaw-relief (endpoint pointing candidates). None evaluates
closing-axis tilt along the native interpolated Cartesian route. Compose
Arm.plan_path, waypoint_commands, clearance.link6_pose and the existing
rank_closing_alignment.alignment; do not duplicate their implementations.
Model predictions are not measured tool alignment.
No additional motion gates or tolerances are installed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'experiments/molmo_er_grasp'))
from rank_closing_alignment import alignment


def tilt_deg(rotation, closing_axis_site, up):
    """Unsigned inclination of the configured closing line above horizontal."""
    closing = np.asarray(rotation) @ np.asarray(closing_axis_site)
    vertical = np.asarray(up) / np.linalg.norm(up)
    basis = np.eye(3)[np.argmin(np.abs(vertical))]
    return alignment(closing, basis, vertical)['closing_axis_tilt_from_support_deg']


def inspect_route(arm, closing_axis_site, up, *, waypoints=None,
                  duration_s=None, rate_hz=None, sampler=None, level_closing=None):
    """Inspect measured start and the native command samples without motion."""
    before = arm.state()
    start = np.asarray(before['q_rad'])
    pose = arm._fk_pose(start)
    result = dict(motion_commanded=False, before=before,
        closing_axis_site=np.asarray(closing_axis_site).tolist(),
        vertical_m=np.asarray(up).tolist(),
        start_model_jaw_tilt_deg=tilt_deg(pose.rotation().as_matrix(),
                                         closing_axis_site, up))
    try:
        if waypoints is not None:
            options = {'preserve_rotation': True} if level_closing is None else {'level_closing': level_closing}
            plan = arm.plan_path(waypoints, **options)
            result['plan'] = plan
            knots = [stage['q'] for stage in plan['stages']]
            commands = sampler(start, knots[-1], duration_s, rate_hz,
                               waypoints=knots[:-1])
            rows = []
            for q in commands:
                sampled_pose = arm._fk_pose(np.asarray(q))
                rows.append(dict(ee_m=np.asarray(sampled_pose.translation()).tolist(),
                    model_jaw_tilt_deg=tilt_deg(sampled_pose.rotation().as_matrix(),
                                               closing_axis_site, up)))
            result.update(command_samples=rows,
                maximum_model_jaw_tilt_deg=max(r['model_jaw_tilt_deg'] for r in rows),
                final_model_jaw_tilt_deg=rows[-1]['model_jaw_tilt_deg'])
    finally:
        arm.ik.update_configuration(start)
    result['interpretation'] = ('Measured encoder start, model-derived closing direction; '
        'native interpolated route predictions, not physical levelness or clearance certification')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--route', type=Path,
                   help='JSON: waypoints_m, duration_s, rate_hz')
    p.add_argument('--level-config', type=Path,
                   help='JSON with held_joints, spacing_m and optional objective scales')
    p.add_argument('--motion-report', type=Path, help='Audit measured native log from move_path_and_capture')
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub.motion import Arm
    from hub.clearance import link6_pose
    from hub.rt.right_joint_motion import waypoint_commands
    arm = Arm(a.arm)
    if a.motion_report:
        from hub.pointing import level_trace
        movement = json.loads(a.motion_report.read_text())['stages']['motion']['result']
        result = level_trace(arm, movement['stream']['log'], movement['plan']['level_closing'])
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(json.dumps(result, indent=2)+'\n')
        print(json.dumps({k:v for k,v in result.items() if k != 'samples'}, indent=2))
        return
    q = arm.q()
    mounted, _ = link6_pose(arm)
    site = np.asarray(arm._fk_pose(q).rotation().as_matrix())
    closing_axis_site = site.T @ mounted[:, 1]
    level = None
    if a.level_config:
        level = dict(json.loads(a.level_config.read_text()),
            closing_axis_site=closing_axis_site.tolist(),
            tool_axis_site=(site.T@mounted[:, 2]).tolist(),
            normal_robot=arm.profile['frame']['vertical_m'])
    route = json.loads(a.route.read_text()) if a.route else {}
    result = inspect_route(arm, closing_axis_site,
        arm.profile['frame']['vertical_m'], waypoints=route.get('waypoints_m'),
        duration_s=route.get('duration_s'), rate_hz=route.get('rate_hz'),
        sampler=waypoint_commands, level_closing=level)
    result['arm'] = a.arm
    result['tool_geometry_source'] = 'runtime hub.clearance.link6_pose and arm profile'
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k not in ('plan', 'command_samples')}, indent=2))


if __name__ == '__main__':
    main()
