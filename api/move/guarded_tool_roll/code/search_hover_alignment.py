"""Read-only public tool-axis alignment search at a measured hover jaw point.

Last checked 2026-10-12. Captures actual state once, then evaluates frozen local
models of current q6 and explicitly hypothetical relative q6 rolls. Never calls
motion, acquires a lease, writes registry, or certifies a collision-free path.
The flask direction is a prior image-derived axis; it must be reobserved before
execution. Hypothetical poses must be rechecked from actual post-roll feedback.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--direction-report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--relative-roll-deg', type=float, nargs='+', default=[0, -45])
    parser.add_argument('--limits-report', type=Path, default=Path(__file__).with_name('limit_profile_proposal.json'))
    parser.add_argument('--arm', default='arm1')
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hub import clearance
    from hub.motion import Arm
    from validate_pose import plan_pose
    from rank_closing_alignment import alignment

    source = json.loads(args.direction_report.read_text())
    desired = np.asarray(source['desired_closing_direction_robot'], float)
    live = Arm(args.arm)
    measured = live.q().copy()
    if live.profile.get('driven_joints') != list(range(5)):
        raise RuntimeError('Wait until the scoped tool-roll profile has been restored')
    time.sleep(.3)
    if np.max(np.abs(live.q()-measured)) > .0015:
        raise RuntimeError('Initial live pose is moving; wait for the trial to finish')
    bounds = json.loads(args.limits_report.read_text())['proposed_limits_fields']['tool_roll_joint_rad']
    ratio = live.gripper()
    before = live.state()
    up = np.asarray(live.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    desired /= np.linalg.norm(desired)
    tangent = np.cross(up, desired)
    fixed = Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
    mount = Rotation.from_euler('z', live.profile['tool']['mount_rotation_deg'], degrees=True).as_matrix()
    offset = np.asarray(live.profile['tool']['jaw_point_link6_m'])
    live.ik.update_configuration(measured)
    original_fk = live.ik.forward_kinematics()
    original_rotation = original_fk.rotation().as_matrix() @ fixed @ mount
    jaw = np.asarray(original_fk.translation()) + original_rotation @ offset
    report = {'kind': 'read_only_frozen_hover_public_pose_search', 'motion_commanded': False,
              'created_unix_s': time.time(), 'actual_before': before,
              'direction_source': str(args.direction_report), 'desired_closing_direction_robot': desired.tolist(),
              'jaw_robot_m': jaw.tolist(), 'cases': [],
              'conservative_q6_bounds_rad': bounds,
              'limitations': ['No collision/path verdict, no grasp clearance evidence.',
                             'Direction from prior image: refresh before movement.',
                             'Hypothetical relative rolls are local FK only, not hardware response.',
                             'Public move_to first pass with measured q6 held after IK; finite grid only.']}

    class FrozenRPC:
        def __init__(self, pose): self.pose = pose
        def __getattr__(self, name):
            if name == f'get_{live.side}_ee_pose': return lambda: self.pose
            raise AttributeError('Frozen read-only RPC forbids '+name)

    for roll in args.relative_roll_deg:
        local = Arm(args.arm)
        frozen_q = measured.copy()
        frozen_q[5] += np.radians(roll)
        if not bounds[0] <= frozen_q[5] <= bounds[1]:
            report['cases'].append({'hypothetical_relative_roll_deg': roll, 'skipped': 'outside_conservative_q6_bounds', 'frozen_q_rad': frozen_q.tolist()})
            continue
        local.ik.init(frozen_q)
        local.ik.update_configuration(frozen_q)
        frozen_pose = local.ik.forward_kinematics()
        local.rpc = FrozenRPC(frozen_pose)
        local.q = lambda q=frozen_q: q.copy()
        local.gripper = lambda: ratio
        # Cache current learned gains before any hypothetical solve.
        gains = {(axis, positive): live._gain(axis, positive) for axis in range(3) for positive in (True, False)}
        local._gain = lambda axis, positive: gains[(axis, positive)]
        current_axis = frozen_pose.rotation().as_matrix() @ fixed[:, 2]
        case = {'hypothetical_relative_roll_deg': roll, 'frozen_q_rad': frozen_q.tolist(), 'candidates': []}

        def evaluate(axis, label):
            axis = np.asarray(axis, float); axis /= np.linalg.norm(axis)
            pose = plan_pose(local, jaw-axis*offset[2], axis)
            local.ik.update_configuration(pose['nominal_terminal_q'])
            terminal = local.ik.forward_kinematics()
            rotation = terminal.rotation().as_matrix() @ fixed @ mount
            predicted_jaw = np.asarray(terminal.translation())+rotation@offset
            metrics = alignment(rotation[:, 1], desired, up)
            item = {'label': label, 'requested_tool_axis': axis.tolist(), 'pose': pose,
                    'jaw_error_m': float(np.linalg.norm(predicted_jaw-jaw)), **metrics}
            case['candidates'].append(item)
            local.ik.update_configuration(frozen_q)

        evaluate(current_axis, 'current')
        evaluate(-up, 'down')
        for tilt in (5, 10, 15, 20, 25, 30, 45, 60, 75, 90):
            for azimuth in range(0, 360, 15 if tilt <= 30 else 45):
                axis = -up*np.cos(np.radians(tilt))+np.sin(np.radians(tilt))*(desired*np.cos(np.radians(azimuth))+tangent*np.sin(np.radians(azimuth)))
                evaluate(axis, f'tilt_{tilt}_azimuth_{azimuth}')
        case['ranked_indices'] = sorted(range(len(case['candidates'])), key=lambda i: (not case['candidates'][i]['pose']['valid'], case['candidates'][i]['full_3d_alignment_deg']))
        report['cases'].append(case)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'relative_roll_deg': roll, 'valid_count': sum(c['pose']['valid'] for c in case['candidates']), 'shortlist': [case['candidates'][i] for i in case['ranked_indices'][:3]]}), flush=True)
    report['actual_after'] = live.state()
    report['live_stationary_during_search'] = bool(np.max(np.abs(live.q()-measured)) <= .0015)
    report['finished_unix_s'] = time.time()
    args.output.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
