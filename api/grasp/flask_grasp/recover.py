"""Operator-requested vertical retreat and fresh horizontal alignment, 2026-10-10.

Uses only the public Cartesian hub motion surface. All positions, verticals and
flask support are measured at invocation; no prior joint or Cartesian goal is
replayed. Each invocation saves its plan and measured outcome. First verification
is this continuation; no successful grasp is implied by a completed retreat.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from contextlib import nullcontext

import mink
import numpy as np
from scipy.spatial.transform import Rotation

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision
from hub.motion import Arm
import target_motion


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['lift', 'align', 'calibration'])
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--table-contact', action='store_true', help='Operator-authorized table contact with live arm-load monitoring')
    parser.add_argument('--contact-height', type=float, help='Intersect mask-centre camera ray with this height above the table, rather than treating the table intersection as the object centre')
    parser.add_argument('--lift-distance', type=float, default=.05, help='Vertical displacement for a checked retreat or raised calibration observation')
    parser.add_argument('--target-name', default='culture_flask')
    args = parser.parse_args()
    arm = Arm('arm1')
    start_q, start_ee = arm.q(), arm.ee()
    axis = arm.tool_axis()
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    report = {'action': args.action, 'before': arm.state(), 'jaw_before': clearance.jaw_point(arm)}
    load_guard = None
    path = Path(__file__).with_name(f'{args.action}-{time.time_ns()}.json')
    try:
        if args.action == 'lift':
            if not .010 <= args.lift_distance <= .100:
                raise ValueError('Lift distance must be 10 to 100 mm')
            goal = start_ee + args.lift_distance * up
        elif args.action == 'calibration':
            report['calibration_candidates'] = []
            goal = None
            for basis in np.eye(3):
                direction = basis - up * (basis @ up)
                if np.linalg.norm(direction) < .1:
                    continue
                direction /= np.linalg.norm(direction)
                for sign in [-1, 1]:
                    candidate = start_ee + sign * .04 * direction
                    delta = candidate - start_ee
                    compensated = start_ee + np.array([delta[i] / max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)])
                    if np.any(compensated < arm.wmin) or np.any(compensated > arm.wmax):
                        continue
                    arm.ik.update_configuration(start_q)
                    sol, solved = arm.ik.solve_ik(mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(arm._rotation_pointing(axis)), compensated), max_iter=200, rot_eps=np.radians(1))
                    sol = np.asarray(sol)
                    fixed = [i for i in range(len(start_q)) if i not in arm.profile['driven_joints']]
                    sol[fixed] = start_q[fixed]
                    error = float(np.linalg.norm(arm.fk(sol)-compensated))
                    report['calibration_candidates'].append({'goal_m':candidate.tolist(), 'solved':bool(solved), 'error_m':error})
                    if solved and error < .002:
                        goal = candidate
                        break
                if goal is not None:
                    break
            if goal is None:
                raise RuntimeError('No reachable raised calibration displacement')
        else:
            observation = target_motion.observe('side', up, args.target_name)
            report['target_before'] = observation
            target_motion.require_observation(observation)
            support = np.asarray(observation['support_m'])
            if args.contact_height is not None:
                camera_origin = vision.to_robot('side', np.zeros((1, 3)))[0]
                ray = support - camera_origin
                scale = 1 + args.contact_height / (ray @ up)
                if not 0 < scale < 1:
                    raise RuntimeError('Invalid contact-height ray intersection')
                elevated = camera_origin + scale * ray
                report['table_intersection_m'] = support.tolist()
                report['contact_height_hypothesis_m'] = args.contact_height
                report['elevated_ray_intersection_m'] = elevated.tolist()
                report['ray_parallax_correction_m'] = (elevated - (support + up * args.contact_height)).tolist()
                support = elevated - up * args.contact_height
            jaw = np.asarray(report['jaw_before']['jaw_point_m'])
            lateral = support - jaw
            lateral -= up * (lateral @ up)
            report['support_m'] = support.tolist()
            report['lateral_m'] = lateral.tolist()
            report['lateral_distance_m'] = float(np.linalg.norm(lateral))
            target = clearance.grasp_target(arm, jaw + lateral)
            goal = np.asarray(target['ee_target_m'])
        report['goal_m'] = goal.tolist()
        delta = goal - start_ee
        compensated = start_ee + np.array([delta[i] / max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)])
        compensated = np.clip(compensated, arm.wmin, arm.wmax)
        arm.ik.update_configuration(start_q)
        solution, solved = arm.ik.solve_ik(mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(arm._rotation_pointing(axis)), compensated), max_iter=200,
                                         rot_eps=np.radians(1.0))
        solution = np.asarray(solution)
        fixed = [i for i in range(len(start_q)) if i not in arm.profile['driven_joints']]
        solution[fixed] = start_q[fixed]
        error = float(np.linalg.norm(arm.fk(solution) - compensated))
        reached_axis = arm.ik.forward_kinematics().rotation().as_matrix() @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T[:, 2]
        angle = float(np.degrees(np.arccos(np.clip(reached_axis @ axis, -1, 1))))
        limits = arm.ik.model.jnt_range[arm.ik.dof_ids]
        report['ik'] = {'solved': bool(solved), 'position_error_m': error, 'axis_error_deg': angle, 'within_limits': bool(np.all(solution >= limits[:, 0]) and np.all(solution <= limits[:, 1]))}
        report['path'] = clearance.check_path(arm, [goal], camera='side', final_ignore=['culture_flask'] if args.action == 'lift' else None, allow_table_contact=args.table_contact)
        if not (solved and error < .002 and angle < 2 and report['ik']['within_limits'] and report['path']['ok']):
            raise RuntimeError('Preflight refused; no motion dispatched')
        if args.execute:
            if np.max(np.abs(arm.q() - start_q)) > .0015:
                raise RuntimeError('Arm moved during planning')
            if args.action == 'align':
                target_motion.save_state(observation, {'decision': 'hold'}, 'alignment_pending')
            with arm.tabletop_contact('retreat' if args.action == 'lift' else 'align') if args.table_contact else nullcontext() as load_guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.004, passes=1)
            measured_delta = arm.ee() - start_ee
            report['vertical_achieved_m'] = float(measured_delta @ up)
            report['lateral_achieved_m'] = (measured_delta - up * (measured_delta @ up)).tolist()
            if not report['motion']['within_tolerance'] or report['motion']['tool_axis_error_deg'] > 2:
                raise RuntimeError('Target not reached; next stage must not proceed')
            if args.action == 'align':
                target_motion.finish(observation, 'side', up, 'aligned', report)
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        if load_guard is not None:
            report['contact_load'] = load_guard.report()
        report['after'] = arm.state()
        path.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps({'report': str(path), **report}, indent=2), flush=True)


if __name__ == '__main__':
    main()
