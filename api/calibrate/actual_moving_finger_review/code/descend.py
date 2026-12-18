"""Fresh tabletop pre-grasp descent through the public hub API, 2026-10-10.

Pad centre 30 mm above support is a provisional contact hypothesis, not a measured
flask dimension. Fingers must visually straddle the flask before any close. The
hub's default collision margin and target-only final exclusion are unchanged.
"""
import argparse
import json
from pathlib import Path
import sys
from contextlib import nullcontext
import numpy as np
import mink
from scipy.spatial.transform import Rotation

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision
from hub.motion import Arm
import target_motion


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--table-contact', action='store_true')
    parser.add_argument('--pad-height', type=float, default=.03)
    parser.add_argument('--vertical-only', action='store_true', help='Keep current horizontal position after raised alignment')
    parser.add_argument('--target-name', default='culture_flask')
    args = parser.parse_args()
    arm = Arm('arm1')
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    observation = target_motion.observe('side', up, args.target_name)
    target_motion.require_observation(observation)
    support = np.asarray(observation['support_m'])
    target = clearance.grasp_target(arm, support + args.pad_height * up)
    goal = np.asarray(target['ee_target_m'])
    if args.vertical_only:
        target_motion.require_alignment_if_invalidated()
        current_ee = arm.ee()
        goal = current_ee + up * ((goal - current_ee) @ up)
        target['ee_target_m'] = goal.tolist()
        target['note'] = 'Fresh support sets height only; operator requested pure vertical descent after raised alignment.'
    start = arm.q()
    axis = arm.tool_axis()
    # A <=5 degree tilt offsets the 14.8 mm pad-to-tip span by <=1.3 mm.
    # Preserve this measured pointing direction; do not add an unchecked turn.
    if axis @ -up < np.cos(np.radians(5)) or arm.gripper() < .95:
        raise RuntimeError('Need downward open gripper')
    delta = goal - arm.ee()
    compensated = arm.ee() + np.array([delta[i] / max(arm._gain(i, delta[i] >= 0), .6) for i in range(3)])
    compensated = np.clip(compensated, arm.wmin, arm.wmax)
    arm.ik.update_configuration(start)
    solution, solved = arm.ik.solve_ik(mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(arm._rotation_pointing(axis)), compensated), max_iter=200, rot_eps=np.radians(1))
    solution = np.asarray(solution)
    for i in range(len(start)):
        if i not in arm.profile['driven_joints']:
            solution[i] = start[i]
    error = float(np.linalg.norm(arm.fk(solution) - compensated))
    reached_axis = arm.ik.forward_kinematics().rotation().as_matrix() @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T[:, 2]
    axis_error = float(np.degrees(np.arccos(np.clip(reached_axis @ axis, -1, 1))))
    limits = arm.ik.model.jnt_range[arm.ik.dof_ids]
    within_limits = bool(np.all(solution >= limits[:, 0]) and np.all(solution <= limits[:, 1]))
    check = clearance.check_path(arm, [goal], camera='side', final_ignore=['culture_flask'], allow_table_contact=args.table_contact)
    report = {'pad_height_m': args.pad_height, 'support_m': support.tolist(), 'target': target, 'solved': bool(solved), 'endpoint_error_m': error, 'path': check, 'before': arm.state()}
    report['target_before'] = observation
    report['cap_before'] = target_motion.observe('side', up, 'flask_cap')
    report.update(axis_error_deg=axis_error, within_joint_limits=within_limits)
    dispatched = False
    reached = False
    load_guard = None
    try:
        if not solved or error > .002 or axis_error > 2 or not within_limits or not check['ok']:
            raise RuntimeError('Descent preflight refused')
        if args.execute:
            if np.max(np.abs(arm.q()-start)) > .0015:
                raise RuntimeError('Arm moved during planning')
            target_motion.save_state(observation, {'decision': 'hold'}, 'descent_pending')
            dispatched = True
            with arm.tabletop_contact('descend') if args.table_contact else nullcontext() as load_guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.004, passes=1)
            if not report['motion']['within_tolerance'] or report['motion']['tool_axis_error_deg'] > 2:
                raise RuntimeError('Pregrasp not reached; do not close')
            reached = True
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        if load_guard is not None:
            report['contact_load'] = load_guard.report()
        if dispatched:
            target_motion.finish(observation, 'side', up,
                                 'descent' if reached else 'descent_failed', report)
            if reached and not report['target_after']['ok'] and report['cap_before']['ok']:
                cap_after = target_motion.observe('side', up, 'flask_cap')
                cap_motion = target_motion.compare(report['cap_before'], cap_after, up)
                report.update(cap_after=cap_after, cap_motion=cap_motion)
                if cap_motion['decision'] == 'continue':
                    target_motion.save_state(cap_after, cap_motion, 'descent')
                    report['tracking_note'] = 'Body occluded; same attached cap verified before and after descent. This does not prove a grasp.'
        report['after'] = arm.state()
        import time
        Path(__file__).with_name(f'descent-{time.time_ns()}.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
