"""Validate and optionally execute one ER-derived approach through the hub API.

Created 2026-10-10. Model pixels and adapter heights stay in separate records.
Only public Cartesian move_to is dispatched, with one audited correction pass.
This runner stops before finger closure; a visible pregrasp is required first.
Calibration, target movement and current pose are rechecked before each move.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image, ImageDraw


def task_pose_acceptance(pose, phase, jaw_offset_m, endpoint_tolerance_m):
    """Separate solver failure from the public segment deadband's endpoint error.

    Last checked 2026-10-12: a solved approach stopped nominally 9.4 mrad early,
    predicting 4.03 mm flange error. Bound jaw error including axis error; only
    approach phases may use their already declared 8 mm endpoint tolerance.
    Joint limits, branch/solver errors and grasp precision remain unchanged.
    """
    if pose['valid']:
        return {'ok': True, 'reason': 'strict_pose_preflight'}
    residual = pose.get('residuals', {}).get('nominal_terminal', {})
    bound = float(residual.get('position_to_goal_m', float('inf')) +
                  2*jaw_offset_m*np.sin(np.radians(residual.get('tool_axis_deg', 180))/2))
    allowed = (phase == 'approach' and
               set(pose['reasons']) == {'nominal_terminal_position_residual'} and
               np.isfinite(bound) and bound <= endpoint_tolerance_m)
    return {'ok': bool(allowed), 'reason': 'explicit_approach_endpoint_tolerance',
            'phase': phase,
            'predicted_jaw_error_upper_bound_m': bound,
            'approach_endpoint_tolerance_m': endpoint_tolerance_m,
            'strict_pose_preflight_valid': False}


def observe_target(arm, camera, obs, folder, point=None, negative_point=None, mask_review=None):
    """Measure a stationary target; optional exclusion point is never reused after motion."""
    if negative_point is not None and point is None:
        raise ValueError('Negative target point requires a fresh positive point')
    if mask_review is not None and point is None:
        raise ValueError('Reviewed mask requires a fresh positive point')
    if mask_review is not None and camera != obs['camera']:
        raise ValueError('Reviewed mask camera differs from observation')
    from hub import objects, registry, vision
    basis = vision.to_robot(camera, np.vstack([np.zeros(3), np.eye(3)]))
    rotation, origin = (basis[1:]-basis[0]).T, basis[0]
    if not np.allclose(rotation, obs['camera_to_robot_rotation'], atol=1e-6, rtol=0) or not np.allclose(origin, obs['camera_origin_robot_m'], atol=1e-6, rtol=0):
        raise RuntimeError('Calibration changed since model observation; regenerate route')
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    plane = dict(obs['table_camera'])
    plane['offset_m'] -= obs['height_hypothesis_m'] * float(np.asarray(plane['normal']) @ (rotation.T @ up))
    samples, images, segmentation_acceptance = [], [], []
    previous = 0.
    for index in range(2):
        frame = vision.snapshot(camera)
        if not 0 <= frame.age_s < 2 or frame.unix_s <= previous:
            raise RuntimeError('Fresh, distinct camera frames required')
        if point is None:
            hits = [hit for hit in objects.find(obs['object'], frame, obs['table_camera'])['found'] if hit['accepted']]
        else:
            from hub import segment
            from assess_pregrasp import fresh_point_hit
            reviewed = None
            if mask_review is not None:
                from reviewed_mask import validate_review
                reviewed = validate_review(mask_review, arm=obs['arm'], camera=camera,
                    q_rad=arm.q(), positive_point=point, negative_point=negative_point)
            def segment_with_evidence(rgb, **options):
                result = segment.segment(rgb, **options)
                # Preserve rejected as well as accepted masks: a bare confidence
                # error cannot distinguish an occluded cap from a poor prompt.
                np.savez_compressed(folder/f'target-segmentation-{index}.npz',
                    rgb=rgb, masks=result['masks'], scores=result['scores'])
                (folder/f'target-segmentation-{index}.json').write_text(json.dumps({
                    'frame_unix_s': frame.unix_s, 'options': options,
                    'scores': np.asarray(result['scores']).tolist()}, indent=2)+'\n')
                return result
            hits = [fresh_point_hit(frame.rgb, point, segment_with_evidence, negative_point, reviewed)]
            if mask_review is not None:
                validate_review(mask_review, arm=obs['arm'], camera=camera,
                    q_rad=arm.q(), positive_point=point, negative_point=negative_point)
        if len(hits) != 1:
            name = f'er-target-missing-{time.time_ns()}.jpg'
            missing = Image.fromarray(frame.rgb)
            if obs['display_rotation_cw'] == 90:
                missing = missing.transpose(Image.Transpose.ROTATE_270)
            missing.save(folder/name)
            missing.save(registry.ROOT/'state/analysis/labowner'/name)
            raise RuntimeError('Target missing or ambiguous; no stale-target dispatch')
        hit = hits[0]
        if 'segmentation_acceptance' in hit:
            segmentation_acceptance.append(hit['segmentation_acceptance'])
        yy, xx = np.nonzero(hit['_mask'])
        target_camera_point = vision.ray_to_plane(frame, plane, float(xx.mean()), float(yy.mean()))
        if target_camera_point is None:
            raise RuntimeError('Target height ray invalid')
        samples.append(vision.to_robot(camera, np.asarray([target_camera_point]))[0])
        image = Image.fromarray(frame.rgb)
        ImageDraw.Draw(image).rectangle(hit['box_rgb_xyxy'], outline='magenta', width=3)
        if obs['display_rotation_cw'] == 90:
            image = image.transpose(Image.Transpose.ROTATE_270)
        name = f'er-target-{time.time_ns()}.jpg'
        image.save(folder/name)
        image.save(registry.ROOT/'state/analysis/labowner'/name)
        images.append(f'{registry.MONITOR_URL}/analysis/labowner/{name}')
        previous = frame.unix_s
    points = np.asarray(samples)
    old = np.mean([item['target_robot_m'] for item in obs['target_observations']], axis=0)
    delta = points.mean(axis=0)-old
    delta -= up*(delta @ up)
    spread = float(np.linalg.norm(points[1]-points[0]))
    # Product nominal cap diameter is an explicit prior, not a depth estimate.
    from hub import clearance
    opening_m = 2*clearance.FINGER_TRAVEL_M*arm.gripper()
    nominal_cap_m = .0231
    threshold = min(.01, (opening_m-nominal_cap_m)/2-.002)
    # We compare pair means. Each observed pair has radius half its separation
    # about that mean; summing full separations would count that radius twice.
    # This remains observed repeatability, not a bound on calibration bias.
    uncertainty = (spread+obs['paired_target_difference_m'])/2
    decision = bool(threshold > 0 and uncertainty < threshold/2 and np.linalg.norm(delta)+uncertainty < threshold)
    return {'ok': decision, 'frame_unix_s': previous, 'target_m': points.mean(axis=0).tolist(),
            'shift_m': float(np.linalg.norm(delta)), 'delta_m': delta.tolist(),
            'paired_difference_m': spread, 'repeatability_allowance_m': uncertainty,
            'replan_threshold_m': threshold, 'opening_m': opening_m, 'nominal_cap_diameter_m': nominal_cap_m,
            'images': images, 'localization': 'named_finder' if point is None else 'fresh_raw_point_SAM_before_motion_only',
            'target_point_raw_fractions': point, 'target_negative_point_raw_fractions': negative_point,
            'segmentation_acceptance': segmentation_acceptance,
            'note': 'Same saved height plane; allowance sums pair radii about their means; systematic error is not bounded.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--step', type=int, required=True)
    p.add_argument('--axis', type=float, nargs=3, help='Explicit physical tool direction, separate from model pixels')
    p.add_argument('--target-point', type=float, nargs=2, help='Fresh raw look fractions for BEFORE motion only; never reused after a move')
    p.add_argument('--target-negative-point', type=float, nargs=2,
                   help='Fresh raw SAM exclusion point for BEFORE motion only; requires --target-point')
    p.add_argument('--target-mask-review', type=Path,
                   help='Explicit stationary semantic mask review for BEFORE motion only; requires --target-point')
    p.add_argument('--table-point', type=float, nargs=2,
                   help='Fresh visible support point, raw unrotated image fractions [0,1]; requires optional public Hub capability')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--include-gripper-fingers', action='store_true',
                   help='Include separately labelled/reviewed gripper_finger robot self masks in geometry (2026-10-12)')
    p.add_argument('--resume-report', type=Path, help='Explicit continuation of a partially executed same waypoint; requires matching measured state and target')
    args = p.parse_args()
    if args.target_negative_point is not None and args.target_point is None:
        p.error('--target-negative-point requires --target-point')
    if args.target_mask_review is not None and args.target_point is None:
        p.error('--target-mask-review requires --target-point')
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance
    from hub.motion import Arm
    from validate_pose import plan_pose, audit_sweep
    from table_point_options import table_point_options
    support_options = table_point_options(clearance, args.table_point)
    obs = json.loads((args.run_dir/'observation.json').read_text())
    candidate = json.loads(args.candidate.read_text())
    from lift_route import sha
    from resume_validation import canonical_axis, validate_resume
    requested_axis = canonical_axis(args.axis)
    if candidate['observation_sha256'] != sha(args.run_dir/'observation.json') or not candidate['motion_candidate']:
        raise RuntimeError('No valid observation-bound metric candidate')
    waypoint = candidate['waypoints'][args.step]
    phase = waypoint['model_waypoint']['phase']
    if args.step < 1 or phase not in ('approach', 'grasp'):
        raise RuntimeError('This runner only approaches; closing/lifting require fresh grasp evidence')
    folder = args.run_dir/f'step-{args.step}-{time.time_ns()}'
    folder.mkdir()
    arm = Arm(obs['arm'])
    report = {'candidate': str(args.candidate.resolve()), 'candidate_sha256': sha(args.candidate),
              'observation_sha256': sha(args.run_dir/'observation.json'), 'step': args.step,
              'model_waypoint': waypoint['model_waypoint'], 'metric_waypoint': waypoint,
              'dispatch_attempted': False, 'before': arm.state(), 'public_api': 'Arm.move_to(passes=1)'}
    if args.target_mask_review is not None:
        report['target_mask_review'] = str(args.target_mask_review.resolve())
    guard = None
    geometry_ignore = ['culture_flask', obs['object']]
    if args.include_gripper_fingers:
        geometry_ignore.append('gripper_finger')
        report['additional_robot_self_label'] = 'gripper_finger'
    if support_options:
        report['support_selection'] = {'raw_normalized_table_point': support_options['table_point'],
            'note': 'Measured support selection for geometry only; route, target observations and live guards unchanged.'}
    try:
        report['target_before'] = observe_target(arm, obs['camera'], obs, folder, args.target_point, args.target_negative_point, args.target_mask_review)
        if not report['target_before']['ok']:
            raise RuntimeError('Target moved beyond available jaw tolerance or became uncertain; regenerate route')
        jaw_now = np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
        previous_jaw = np.asarray(candidate['waypoints'][args.step-1]['robot_jaw_xyz_m'])
        report['previous_waypoint_error_m'] = float(np.linalg.norm(jaw_now-previous_jaw))
        if args.resume_report is not None:
            prior = json.loads(args.resume_report.read_text())
            legacy_path = Path(prior['candidate']) if not prior.get('observation_sha256') else None
            legacy = json.loads(legacy_path.read_text()) if legacy_path else None
            validation = validate_resume(prior, step=args.step, arm=obs['arm'], current_q=arm.q(),
                waypoint=waypoint, axis=requested_axis, observation_sha256=report['observation_sha256'],
                legacy_candidate=legacy)
            report['explicit_partial_execution_resume'] = {'report': str(args.resume_report.resolve()),
                'sha256': sha(args.resume_report), **validation}
            if legacy_path:
                report['explicit_partial_execution_resume']['legacy_candidate_sha256_at_review'] = sha(legacy_path)
        elif report['previous_waypoint_error_m'] > .008:
            raise RuntimeError('Measured starting jaw differs from prior route waypoint; regenerate route')
        jaw = np.asarray(waypoint['robot_jaw_xyz_m'])
        if args.axis is None:
            target = clearance.grasp_target(arm, jaw)
            goal, axis = np.asarray(target['ee_target_m']), None
        else:
            axis = requested_axis
            offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
            if np.linalg.norm(offset[:2]) > 1e-9:
                raise RuntimeError('Non-axial jaw offset requires candidate full rotation')
            goal = jaw-axis*offset[2]
        report['ee_goal_m'] = goal.tolist()
        report['tool_axis'] = None if axis is None else axis.tolist()
        report['pose'] = plan_pose(arm, goal, axis)
        endpoint_tolerance = .002 if phase == 'grasp' else .008
        report['task_pose_acceptance'] = task_pose_acceptance(report['pose'], phase,
            float(np.linalg.norm(arm.profile['tool']['jaw_point_link6_m'])), endpoint_tolerance)
        if not report['task_pose_acceptance']['ok']:
            raise RuntimeError('Public Cartesian pose preflight failed')
        report['path'] = clearance.check_path(arm, [goal], camera=obs['camera'],
            final_ignore=geometry_ignore, allow_table_contact=True, **support_options)
        if not report['path']['ok']:
            raise RuntimeError('Hub geometric path refused; review linked predicted animation')
        report['sweep'] = audit_sweep(arm, report['pose'], camera=obs['camera'],
            allow_table_contact=True, ignore_labels=geometry_ignore, output_dir=folder,
            task_acceptance=report['task_pose_acceptance'], **support_options)
        if not report['sweep']['ok']:
            raise RuntimeError('Rotating nominal tool sweep refused; review linked predicted animation')
        if args.execute:
            if np.max(abs(arm.q()-np.asarray(report['before']['q_rad']))) > .0015:
                raise RuntimeError('Robot changed during planning')
            if args.target_mask_review is not None:
                from reviewed_mask import validate_review
                report['mask_review_at_dispatch'] = validate_review(args.target_mask_review,
                    arm=obs['arm'], camera=obs['camera'], q_rad=arm.q(),
                    positive_point=args.target_point, negative_point=args.target_negative_point)['evidence']
            report['dispatch_attempted'] = True
            with arm.tabletop_contact('descend' if phase == 'grasp' else 'approach') as guard:
                report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.0015, passes=1)
            report['jaw_after'] = clearance.jaw_point(arm)
            report['jaw_endpoint_error_m'] = float(np.linalg.norm(np.asarray(report['jaw_after']['jaw_point_m'])-jaw))
            report['target_after'] = observe_target(arm, obs['camera'], obs, folder)
            endpoint_tolerance = .002 if phase == 'grasp' else .008
            if report['jaw_endpoint_error_m'] > endpoint_tolerance or not report['target_after']['ok']:
                raise RuntimeError('Endpoint or target changed; hold and replan from fresh observation')
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
        if report['dispatch_attempted']:
            try:
                from finish_grasp import capture
                report['jaw_after'] = clearance.jaw_point(arm)
                report['image_after'] = capture(obs['camera'], folder, 'partial-motion-after')
            except Exception as evidence_error:
                report['after_evidence_error'] = str(evidence_error)
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        report['after'] = arm.state()
        report['measured_joint_change_rad'] = float(np.max(abs(np.asarray(report['after']['q_rad'])-report['before']['q_rad'])))
        (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(folder/'report.json'),
            'error': report.get('error'), 'step': args.step,
            'dispatch_attempted': report['dispatch_attempted'],
            'pose_valid': report.get('pose', {}).get('valid'),
            'pose_reasons': report.get('pose', {}).get('reasons'),
            'path': report.get('path'), 'sweep': report.get('sweep'),
            'motion': report.get('motion'), 'jaw_after': report.get('jaw_after'),
            'jaw_endpoint_error_m': report.get('jaw_endpoint_error_m'),
            'target_before': report.get('target_before'),
            'target_after': report.get('target_after'),
            'contact_load': report.get('contact_load'), 'after': report['after']}, indent=2))
    if 'error' in report:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
