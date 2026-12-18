"""Prepare a measured-target hover before taking a new ER input image.

Created 2026-10-11. This is explicitly deterministic preparation, NOT an ER
waypoint or model action. Uses the same permitted Cartesian and load-guard path.
Dry run by default; target and runtime geometry are measured, never replayed.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np

from execute_route import observe_target
from validate_pose import plan_pose, audit_sweep


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--target-point', type=float, nargs=2, help='Fresh raw image fractions before motion only')
    p.add_argument('--hover-m', type=float, default=.10)
    p.add_argument('--orientation', choices=['down', 'current'], default='down')
    p.add_argument('--axis', type=float, nargs=3, help='Explicit reachable tool direction from read-only pose search')
    p.add_argument('--pose-only', action='store_true')
    p.add_argument('--execute', action='store_true')
    args = p.parse_args()
    if args.pose_only and args.execute:
        p.error('Pose-only cannot dispatch')
    if not .05 <= args.hover_m <= .20:
        p.error('Hover must be 50–200 mm above the height hypothesis')
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance
    from hub.motion import Arm
    obs = json.loads((args.run_dir/'observation.json').read_text())
    arm = Arm(obs['arm'])
    folder = args.run_dir/f'prepare-hover-{time.time_ns()}'
    folder.mkdir()
    report = {'kind': 'deterministic_preparation_not_ER_action', 'before': arm.state(), 'dispatch_attempted': False}
    guard = None
    try:
        target = observe_target(arm, obs['camera'], obs, folder, args.target_point)
        report['target_before'] = target
        if not target['ok']:
            raise RuntimeError('Fresh target cannot be established from this observation')
        up = np.asarray(arm.profile['frame']['vertical_m'], float)
        up /= np.linalg.norm(up)
        jaw = np.asarray(target['target_m'])+args.hover_m*up
        if args.axis is not None or args.orientation == 'down':
            axis = -up if args.axis is None else np.asarray(args.axis, float)
            if np.linalg.norm(axis) < 1e-9:
                raise ValueError('Tool direction cannot be zero')
            axis = axis/np.linalg.norm(axis)
            offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'])
            if np.linalg.norm(offset[:2]) > 1e-9:
                raise RuntimeError('Requires pose-aware nonaxial offset conversion')
            goal = jaw-axis*offset[2]
        else:
            axis = None
            goal = np.asarray(clearance.grasp_target(arm, jaw)['ee_target_m'])
        report.update(jaw_goal_m=jaw.tolist(), ee_goal_m=goal.tolist(), hover_above_target_m=args.hover_m,
                      tool_axis=None if axis is None else axis.tolist())
        report['pose'] = plan_pose(arm, goal, axis)
        if not report['pose']['valid']:
            raise RuntimeError('Public Cartesian hover pose failed numerical preflight')
        if not args.pose_only:
            report['path'] = clearance.check_path(arm, [goal], camera=obs['camera'],
                final_ignore=['culture_flask', obs['object']], allow_table_contact=True)
            if not report['path']['ok']:
                raise RuntimeError('Hub geometric path refused; predicted animation saved')
            report['sweep'] = audit_sweep(arm, report['pose'], camera=obs['camera'],
                allow_table_contact=True, ignore_labels=['culture_flask', obs['object']], output_dir=folder)
            if not report['sweep']['ok']:
                raise RuntimeError('Nominal articulated tool path refused; predicted animation saved')
        if args.execute:
            # Revalidate the scene after potentially lengthy mesh processing.
            report['target_at_dispatch'] = observe_target(arm, obs['camera'], obs, folder, args.target_point)
            if not report['target_at_dispatch']['ok'] or np.max(abs(arm.q()-report['before']['q_rad'])) > .0015:
                raise RuntimeError('Target or arm changed during planning')
            report['dispatch_attempted'] = True
            with arm.tabletop_contact('approach') as guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.0015, passes=1)
            report['jaw_after'] = clearance.jaw_point(arm)
            report['jaw_error_m'] = float(np.linalg.norm(np.asarray(report['jaw_after']['jaw_point_m'])-jaw))
            report['target_after'] = observe_target(arm, obs['camera'], obs, folder)
            if report['jaw_error_m'] > .008 or not report['target_after']['ok']:
                raise RuntimeError('Preparation ended away from goal or target changed; inspect fresh scene')
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        report['after'] = arm.state()
        (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(folder/'report.json'), **report}, indent=2))
    if 'error' in report:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
