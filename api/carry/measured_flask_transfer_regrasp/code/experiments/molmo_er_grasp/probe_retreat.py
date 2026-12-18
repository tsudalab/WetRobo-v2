"""Read-only public Cartesian retreat direction probe, checked 2026-10-12.

Freeze the measured jaw, add runtime true-up displacement, and recompute the
axial flange offset for each direction less than five degrees from current.
Uses exact plan_pose and restores local IK state. No capture, check_path,
motion, joint command or gripper operation. Historical output is not executable
without a fresh source-state and full rotating-path check by the caller.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation

from validate_pose import plan_pose


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--source-report', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--lift-m', type=float, default=.05)
    a = p.parse_args()
    if not 0 < a.lift_m <= .10: raise ValueError('Bounded retreat probe requires 0 < lift <= .10 m')
    sys.path.insert(0, str(a.hub_root))
    from hub import motion
    arm = motion.Arm(a.arm)
    source = json.loads(a.source_report.read_text())
    start = arm.q().copy()
    if source['before']['arm'] != a.arm or np.max(np.abs(start-source['before']['q_rad'])) > .0015:
        raise ValueError('Source refusal no longer matches current arm pose')
    report = {'kind': 'read_only_retreat_pose_search', 'hardware_motion': False,
              'path_checks': False, 'source_report': str(a.source_report.resolve()),
              'before': arm.state(), 'exact_start_q_rad': start.tolist(),
              'started_unix_s': time.time(), 'candidates': []}
    fixed = Rotation.from_euler('xyz', motion.SITE_IN_LINK6).as_matrix().T
    offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
    if np.linalg.norm(offset[:2]) > 1e-9: raise ValueError('This probe requires axial runtime jaw offset')
    live = getattr(arm.rpc, f'get_{arm.side}_ee_pose')()
    current = np.asarray(live.rotation().as_matrix()) @ fixed[:, 2]
    jaw = np.asarray(live.translation()) + current*offset[2]
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    goal_jaw = jaw + a.lift_m*up
    report.update({'jaw_start_m': jaw.tolist(), 'jaw_goal_m': goal_jaw.tolist(),
                   'current_axis': current.tolist(), 'up_robot_m': up.tolist(),
                   'jaw_offset_link6_m': offset.tolist()})

    def evaluate(axis, label):
        if np.max(np.abs(arm.q()-start)) > .0015:
            raise RuntimeError('Arm changed during read-only probe')
        axis = np.asarray(axis, float); axis /= np.linalg.norm(axis)
        turn = float(np.degrees(np.arccos(np.clip(axis@current, -1, 1))))
        if turn >= 5: return None
        goal = goal_jaw-axis*offset[2]
        plan = plan_pose(arm, goal, axis)
        arm.ik.update_configuration(plan['nominal_terminal_q'])
        predicted = arm.ik.forward_kinematics()
        actual_axis = np.asarray(predicted.rotation().as_matrix())@fixed[:, 2]
        predicted_jaw = np.asarray(predicted.translation())+actual_axis*offset[2]
        delta = predicted_jaw-jaw
        arm.ik.update_configuration(start)
        row = {'index': len(report['candidates']), 'label': label, 'tool_axis': axis.tolist(),
               'axis_change_from_current_deg': turn, 'flange_goal_m': goal.tolist(),
               'predicted_axis': actual_axis.tolist(), 'predicted_jaw_m': predicted_jaw.tolist(),
               'predicted_vertical_retreat_m': float(delta@up),
               'predicted_lateral_retreat_m': float(np.linalg.norm(delta-up*(delta@up))),
               'predicted_jaw_goal_error_m': float(np.linalg.norm(predicted_jaw-goal_jaw)), 'pose': plan}
        report['candidates'].append(row)
        a.output.write_text(json.dumps(report, indent=2)+'\n')
        return row

    try:
        first = evaluate(current, 'current_axis_explicit_public_API')
        reachable = evaluate(first['predicted_axis'], 'predicted_reachable_axis_recomputed_flange')
        seeds = [current, first['predicted_axis']]
        if reachable is not None: seeds.append(reachable['predicted_axis'])
        tangent = first['predicted_axis']-current*(first['predicted_axis']@current)
        if np.linalg.norm(tangent) < 1e-8:
            tangent = np.cross(current, np.eye(3)[np.argmin(np.abs(current))])
        tangent /= np.linalg.norm(tangent)
        perpendicular = np.cross(current, tangent)
        for angle in (1., 2., 3., 4.):
            for direction in (tangent, -tangent):
                seeds.append(np.cos(np.radians(angle))*current+np.sin(np.radians(angle))*direction)
        for direction in (perpendicular, -perpendicular):
            seeds.append(np.cos(np.radians(2))*current+np.sin(np.radians(2))*direction)
        for i, axis in enumerate(seeds[2:]): evaluate(axis, f'bounded_direction_{i}')
        valid = [r for r in report['candidates'] if r['pose']['valid']]
        valid.sort(key=lambda r:(r['predicted_jaw_goal_error_m'], r['axis_change_from_current_deg']))
        report['valid_count'] = len(valid)
        report['best'] = valid[0] if valid else None
        report['valid_shortlist_indices'] = [r['index'] for r in valid[:3]]
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        arm.ik.update_configuration(start)
        report['after'] = arm.state()
        report['max_joint_change_rad'] = float(np.max(np.abs(arm.q()-start)))
        report['stationary'] = report['max_joint_change_rad'] <= .0015
        report['finished_unix_s'] = time.time()
        a.output.write_text(json.dumps(report, indent=2)+'\n')
    best = report.get('best')
    print(json.dumps({'output': str(a.output), 'error': report.get('error'),
        'stationary': report['stationary'], 'valid_count': report.get('valid_count'),
        'best': {k: best[k] for k in ('index','tool_axis','axis_change_from_current_deg',
             'predicted_vertical_retreat_m','predicted_lateral_retreat_m','predicted_jaw_goal_error_m')} if best else None}, indent=2))


if __name__ == '__main__': main()
