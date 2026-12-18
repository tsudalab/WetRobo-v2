"""Execute a reviewed geometry correction through public motion, 2026-10-12.

Explicit task-context exception for individually inspected phantom/self depth
pixels in a saved extra articulated audit. Never changes hub/native guards or
global margins. Requires a passing hub path, exact evidence hash/pixels, current
pose/opening, fresh reviewed images and fresh target verification. This is a
human/agent visual classification, not an automatic detector or certified skill.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np
from execute_route import observe_target
from finish_grasp import capture, validate_review
from validate_pose import plan_pose, sweep_distances


def corrected_sweep(source, review):
    sweep = source['sweep']
    path = Path(sweep['evidence']['arrays_path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != review['arrays_sha256']:
        raise ValueError('Reviewed arrays changed')
    if review['classification'] != 'visually_reviewed_phantom_or_robot_self_depth':
        raise ValueError('Explicit semantic review required')
    data = np.load(path)
    cloud = data['cloud']
    cam = (cloud-data['transform'][:3, 3]) @ np.linalg.inv(data['transform'][:3, :3]).T
    fx, fy, cx, cy = data['intrinsics']
    uv = np.c_[cam[:, 0]/cam[:, 2]*fx+cx, cam[:, 1]/cam[:, 2]*fy+cy]
    remove = np.zeros(len(cloud), bool)
    for point in review['raw_pixels']:
        match = np.linalg.norm(uv-np.asarray(point), axis=1) < .01
        if match.sum() != 1:
            raise ValueError('Reviewed pixel does not uniquely identify a saved cloud point')
        remove |= match
    if remove.sum() != len(review['raw_pixels']):
        raise ValueError('Duplicate review points')
    distances, _, _ = sweep_distances(data['tool_local'], data['origins'], data['rotations'], cloud[~remove])
    required = sweep['margin_m'] + sweep['sampling_allowance_m']
    return {'removed_point_count': int(remove.sum()), 'minimum_clearance_m': float(distances.min()),
            'required_clearance_m': required, 'ok': bool(distances.min() >= required),
            'source_arrays_sha256': review['arrays_sha256'], 'original_sweep_ok': sweep['ok']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--source-report', type=Path, required=True)
    p.add_argument('--review', type=Path, required=True)
    p.add_argument('--reviewed-views', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--target-point', type=float, nargs=2, required=True)
    p.add_argument('--target-negative-point', type=float, nargs=2)
    p.add_argument('--execute', action='store_true')
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import clearance
    from hub.motion import Arm
    obs = json.loads((a.run_dir/'observation.json').read_text())
    source = json.loads(a.source_report.read_text())
    review = json.loads(a.review.read_text())
    arm = Arm(obs['arm'])
    a.output.mkdir(parents=True, exist_ok=False)
    report = {'kind': 'explicit_reviewed_self_depth_correction', 'before': arm.state(),
              'source_report': str(a.source_report), 'review': review, 'dispatch_attempted': False}
    guard = None
    try:
        if source['dispatch_attempted'] or not source['path']['ok'] or not source['pose']['valid']:
            raise ValueError('Requires undispatched valid pose and passing hub path')
        if source['sweep']['reasons'] != ['tool_obstacle_clearance']:
            raise ValueError('Only isolated extra-audit depth classification is reviewable')
        if source['before']['arm'] != obs['arm'] or np.max(abs(arm.q()-np.array(source['before']['q_rad']))) > .0015:
            raise ValueError('Measured start changed')
        if abs(arm.gripper()-source['sweep']['opening_ratio']) > .002:
            raise ValueError('Opening changed')
        if arm.profile['tool'] != source['pose']['tool_profile']:
            raise ValueError('Tool model changed')
        report['view_validation'] = validate_review(json.loads(a.reviewed_views.read_text()), arm.q(), obs['arm'], time.time(), obs['camera'])
        report['corrected_sweep'] = corrected_sweep(source, review)
        if not report['corrected_sweep']['ok']:
            raise ValueError('Unreviewed obstacles still violate the original margin')
        report['target_before'] = observe_target(arm, obs['camera'], obs, a.output, a.target_point, a.target_negative_point)
        if not report['target_before']['ok']:
            raise ValueError('Target changed; reviewed motion invalid')
        goal, axis = source['ee_goal_m'], source['tool_axis']
        current_plan = plan_pose(arm, goal, axis)
        report['current_plan'] = current_plan
        if not current_plan['valid'] or np.max(abs(np.array(current_plan['predicted_q'])-source['pose']['predicted_q'])) > .0015:
            raise ValueError('Public API plan changed')
        if a.execute:
            if np.max(abs(arm.q()-np.array(source['before']['q_rad']))) > .0015 or abs(arm.gripper()-source['sweep']['opening_ratio']) > .002:
                raise ValueError('Start changed during revalidation')
            report['dispatch_attempted'] = True
            with arm.tabletop_contact('descend') as guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.0015, passes=1)
            report['jaw_after'] = clearance.jaw_point(arm)
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        report['after'] = arm.state()
        try:
            report['image_after'] = capture(obs['camera'], a.output, 'reviewed-descend-after')
        except Exception as exc:
            report['image_after_error'] = str(exc)
        (a.output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
    if report.get('error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
