"""Fresh flask grasp preflight and public-API actions, created 2026-10-10.

Measures the transparent flask's table support from registered camera geometry.
Read-only plans reproduce the hub's IK request and reject invalid endpoints before
dispatch. Last verified: pending this session; no recorded pose is replayed.
"""
import argparse
import json
import sys
from pathlib import Path
from contextlib import nullcontext

import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision, gripperfb
from hub.motion import Arm
import mink
import target_motion


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['zero', 'plan', 'hover', 'baseline', 'close', 'open'])
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--table-contact', action='store_true')
    parser.add_argument('--opening-ratio',type=float,default=1.,help='Opening for the open action, 0..1')
    args = parser.parse_args()
    if not 0<args.opening_ratio<=1: parser.error('Opening ratio must be in (0,1]')
    arm = Arm(args.arm)
    report = {'action': args.action, 'before': arm.state()}
    output = Path(__file__).with_name(args.action + '.json')
    tracked = args.action in ['close', 'open']
    dispatched = False
    load_guard = None
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    try:
        report['finger_feedback_before'] = gripperfb.read(args.arm)
        if tracked:
            marker = 'culture_flask'
            if args.action == 'close' and target_motion.STATE.exists():
                marker = json.loads(target_motion.STATE.read_text())['observation'].get('object_name', marker)
            observation = target_motion.observe(args.camera, up, marker)
            report['target_before'] = observation
            if args.action == 'close':
                target_motion.require_observation(observation)
                target_motion.require_close_ready(observation, up)
        if args.action == 'zero':
            report['result'] = arm.go_zero()
            if not report['result']['at_home']:
                raise RuntimeError('Home was not reached')
            report['open'] = arm.grip(1.0)
        elif args.action == 'open':
            target_motion.save_state(observation, {'decision': 'hold'}, 'open_pending')
            dispatched = True
            with arm.tabletop_contact('open') if args.table_contact else nullcontext() as load_guard:
                report['open'] = arm.grip(args.opening_ratio)
        elif args.action in ['baseline', 'close']:
            if args.action == 'close':
                target_motion.save_state(observation, {'decision': 'hold'}, 'close_pending')
                dispatched = True
            with arm.tabletop_contact('close') if args.table_contact else nullcontext() as load_guard:
                report['grip'] = arm.grip(0.0)
            if args.action == 'baseline':
                report['open'] = arm.grip(1.0)
                if report['open']['measured'] < .95:
                    raise RuntimeError('Gripper did not open fully')
        else:
            frame = vision.snapshot(args.camera)
            table = vision.table_plane(frame)
            hits = [h for h in objects.find('culture_flask', frame, table)['found'] if h['accepted']]
            if len(hits) != 1:
                raise RuntimeError('Expected one unambiguous culture flask')
            measurement = hits[0]['measurement']
            support = vision.to_robot(args.camera, np.asarray([measurement['table_under_mask_centre_m']]))[0]
            up = np.asarray(arm.profile['frame']['vertical_m'], float)
            up /= np.linalg.norm(up)
            report['support_m'] = support.tolist()
            report['jaw_now'] = clearance.jaw_point(arm)
            report['candidates'] = []
            start = arm.q()
            limits = arm.ik.model.jnt_range[arm.ik.dof_ids]
            if np.any(start < limits[:, 0]) or np.any(start > limits[:, 1]):
                raise RuntimeError('Measured joints outside model limits')
            for label, axis in [('current', None), ('down', -up)]:
                jaw = support + up * .08
                target = clearance.grasp_target(arm, jaw)
                if axis is not None:
                    offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'])
                    if np.linalg.norm(offset[:2]) > 1e-6:
                        raise RuntimeError('Nonaxial tool needs hub pose-aware grasp_target')
                    target['ee_target_m'] = (jaw - axis * offset[2]).tolist()
                goal = np.asarray(target['ee_target_m'])
                pose = getattr(arm.rpc, f'get_{arm.side}_ee_pose')()
                rotation = pose.rotation() if axis is None else mink.SO3.from_matrix(arm._rotation_pointing(axis))
                delta = goal - arm.ee()
                compensated = arm.ee() + np.array([delta[i] / max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)])
                compensated = np.clip(compensated, arm.wmin, arm.wmax)
                arm.ik.update_configuration(start)
                solution, solved = arm.ik.solve_ik(mink.SE3.from_rotation_and_translation(rotation, compensated), max_iter=10 if axis is None else 200)
                solution = np.asarray(solution)
                fixed = [i for i in range(len(start)) if i not in arm.profile['driven_joints']]
                frozen_change = float(np.max(np.abs(solution[fixed] - start[fixed]))) if fixed else 0.
                solution[fixed] = start[fixed]
                endpoint = arm.fk(solution)
                from scipy.spatial.transform import Rotation
                reached_axis = arm.ik.forward_kinematics().rotation().as_matrix() @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T[:, 2]
                item = {'orientation': label, 'target': target, 'ik_solved': bool(solved),
                        'frozen_change_rad': frozen_change, 'endpoint_error_m': float(np.linalg.norm(endpoint - compensated)),
                        'within_joint_limits': bool(np.all(solution >= limits[:, 0]) and np.all(solution <= limits[:, 1]))}
                item['axis_error_deg'] = None if axis is None else float(np.degrees(np.arccos(np.clip(reached_axis @ axis, -1, 1))))
                item['path'] = clearance.check_path(arm, [goal], camera=args.camera)
                report['candidates'].append(item)
                if axis is not None and solved:
                    # check_path keeps today's wrist angle; supplement its sweep
                    # with the existing conservative rotating-tool geometry audit.
                    sys.path.insert(0, str(Path(__file__).parents[2] / 'carry/flask_transfer'))
                    from pose_approach import CartesianJawArm, envelope
                    auditor = CartesianJawArm(args.arm)
                    camera_origin = np.asarray(table['normal']) * -table['offset_m']
                    plane_point, displaced = vision.to_robot(args.camera, np.asarray([camera_origin, camera_origin + np.asarray(table['normal'])]))
                    normal = displaced - plane_point
                    normal /= np.linalg.norm(normal)
                    if normal @ up < 0:
                        normal = -normal
                    item['rotating_sweep'] = auditor.audit(start, solution, clearance.obstacles(arm, args.camera)['points'], normal, plane_point, envelope())
                    if args.action == 'hover':
                        if not (item['path']['ok'] and item['rotating_sweep']['ok'] and item['endpoint_error_m'] < .002 and item['axis_error_deg'] < 2 and item['within_joint_limits']):
                            raise RuntimeError('Hover preflight refused')
                        if np.max(np.abs(arm.q() - start)) > .0015:
                            raise RuntimeError('Arm moved during planning')
                        report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.004, passes=1)
                        if not report['motion']['within_tolerance'] or report['motion']['tool_axis_error_deg'] > 2:
                            raise RuntimeError('Hover not reached; do not descend')
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        if load_guard is not None:
            report['contact_load'] = load_guard.report()
        if dispatched:
            target_motion.finish(observation, args.camera, up, args.action, report)
        report['after'] = arm.state()
        try:
            report['finger_feedback_after'] = [gripperfb.read(args.arm) for _ in range(5)]
        except Exception as exc:
            report['finger_feedback_error'] = str(exc)
        output.write_text(json.dumps(report, indent=2) + '\n')
        import time
        output.with_name(f'{args.action}-{time.time_ns()}.json').write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
