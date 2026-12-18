"""Read-only two-frame cap/jaw assessment, created 2026-10-11.

Run only while stationary. Loads observation.json, checks its calibration, then
captures two distinct fresh named-cap observations and publishes annotated frames
and the hub gripper overlay. No movement or finger commands exist here. Reported
gap is encoder-derived CAD travel, NOT independently measured pad separation;
23.1 mm diameter is a product prior. The saved cap-height hypothesis is usable
as an explicit prior; geometric readiness under that prior is reported apart
from unverified metrology. This advisory creates no automatic closure gate and
does not require opaque-object depth for a transparent target.
Optional --candidate/--step binds an explicit jaw endpoint to the observation;
its endpoint error is reported separately from the measured cap center. Existing
cap-centered advisory flags remain unchanged; no close-dispatch policy is added.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image, ImageDraw


def fresh_point_hit(rgb, raw_fractions, segment_call, negative_raw_fractions=None, reviewed_mask=None):
    """Isolate a cap from a fresh raw-image point using the runner's SAM rules.

    The point is valid only for this stationary invocation, never after motion.
    An injected segment callable keeps validation tests hardware/GPU independent.
    """
    point = np.asarray(raw_fractions, float)
    if point.shape != (2,) or not np.isfinite(point).all() or np.any(point < 0) or np.any(point >= 1):
        raise ValueError('Fresh point must be two finite raw analysis fractions in [0, 1)')
    height, width = rgb.shape[:2]
    uv = point*[width, height]
    options = {'points': [uv.tolist()], 'part': True}
    negative_uv = None
    if negative_raw_fractions is not None:
        negative = np.asarray(negative_raw_fractions, float)
        if negative.shape != (2,) or not np.isfinite(negative).all() or np.any(negative < 0) or np.any(negative >= 1):
            raise ValueError('Fresh negative point must be two finite raw analysis fractions in [0, 1)')
        negative_uv = negative*[width, height]
        if np.linalg.norm(negative_uv-uv) < 1:
            raise ValueError('Positive and negative image points must be distinct by at least one pixel')
        options['points'].append(negative_uv.tolist())
        options['labels'] = [1, 0]
    segmented = segment_call(rgb, **options)
    if not len(segmented['masks']) or not len(segmented['scores']) or not np.isfinite(segmented['scores'][0]):
        raise RuntimeError('Fresh cap point segmentation is uncertain: empty or non-finite result')
    score = float(segmented['scores'][0])
    if reviewed_mask is None and score < .85:
        raise RuntimeError(f'Fresh cap point segmentation is uncertain: score={score:.6f}')
    mask = np.asarray(segmented['masks'][0], bool)
    if mask.shape != (height, width):
        raise RuntimeError('SAM mask shape differs from raw analysis frame')
    rows, cols = np.nonzero(mask)
    if not len(cols) or len(cols) > .01*width*height:
        raise RuntimeError('Fresh point does not isolate a cap-sized region')
    acceptance = {'score': score, 'original_threshold': .85,
                  'original_threshold_pass': score >= .85, 'review_exception_used': False}
    if reviewed_mask is not None:
        from reviewed_mask import reviewed_agreement
        iou = reviewed_agreement(mask, reviewed_mask)
        fresh_center = np.array([cols.mean(), rows.mean()])
        reference_rows, reference_cols = np.nonzero(reviewed_mask['mask'])
        centroid_shift = float(np.linalg.norm(fresh_center-np.array([
            reference_cols.mean(), reference_rows.mean()])))
        acceptance.update({'review_iou': iou, 'review_minimum_iou': .85,
                           'review_centroid_shift_px': centroid_shift,
                           'review_maximum_centroid_shift_px': 2.,
                           'review_score_role': 'advisory; semantic review plus fresh contour and center agreement',
                           'review': reviewed_mask['evidence']})
        if iou < .85 or centroid_shift > 2.:
            raise RuntimeError('Fresh cap mask differs from reviewed stationary reference')
        acceptance['review_exception_used'] = score < .85
    result = {'_mask': mask, 'box_rgb_xyxy': [int(cols.min()), int(rows.min()), int(cols.max()), int(rows.max())],
            'match': score, 'prompt_uv_raw': uv.tolist(), 'segmentation_acceptance': acceptance}
    if negative_uv is not None:
        result['negative_prompt_uv_raw'] = negative_uv.tolist()
        result['prompt_labels'] = [1, 0]
    return result


def assess_geometry(targets, jaw, rotation, up, opening_ratio, finger_travel_m, cap_diameter_m=.0231):
    """Quantify conditional cap fit; never equate CAD fit with grasp readiness."""
    targets = np.asarray(targets, float)
    deltas = targets-np.asarray(jaw)
    local = deltas @ rotation
    gap = 2*finger_travel_m*opening_ratio
    half_budget = (gap-cap_diameter_m)/2
    errors = np.linalg.norm(deltas, axis=1)
    offsets = np.abs(local[:, 1])
    spread = float(np.linalg.norm(targets[1]-targets[0]))
    inside = bool(np.all(offsets+cap_diameter_m/2 < gap/2))
    # Pair radius about the mean, matching observe_target's convention; adding
    # a full separation to the worst frame would count observed scatter twice.
    repeatable_inside = bool(abs(np.mean(local[:, 1]))+spread/2 < half_budget)
    aligned = bool(np.max(errors) <= .002)
    closing_axis = rotation[:, 1]
    tilt = float(np.degrees(np.arcsin(np.clip(abs(closing_axis @ up), 0, 1))))
    return {'jaw_target_error_m_each_frame': errors.tolist(),
            'target_offset_tool_frame_m_each_frame': local.tolist(),
            'closing_axis_robot': closing_axis.tolist(), 'closing_axis_from_level_deg': tilt,
            'model_gap_m': float(gap), 'cap_product_diameter_prior_m': cap_diameter_m,
            'nominal_lateral_half_budget_m': float(half_budget),
            'cap_closing_axis_offset_m_each_frame': offsets.tolist(),
            'cap_inside_model_gap': inside, 'paired_target_difference_m': spread,
            'pair_radius_repeatability_allowance_m': spread/2,
            'inside_gap_after_repeatability_allowance': repeatable_inside,
            'jaw_error_within_2mm': aligned,
            'geometric_close_candidate': inside and repeatable_inside and aligned,
            'note': 'Conditional on height plane and calibrated CAD; repeatability does not bound systematic error.'}


def pad_span_geometry(targets, jaw, rotation, jaw_point_link6, jaw_tip_link6, cap_diameter_m=.0231):
    """Runtime jaw-middle/tip axial-span proxy shared with endpoint_probe.

    The proximal half is inferred symmetric about the registered jaw point. It
    is not a measured contact patch. Cap diameter supplies an envelope proxy,
    not independently measured cap thickness along the tool axis.
    """
    targets = np.asarray(targets, float)
    offset, tip = np.asarray(jaw_point_link6, float), np.asarray(jaw_tip_link6, float)
    half_span = float(tip[2]-offset[2])
    if half_span <= 0 or np.linalg.norm((tip-offset)[:2]) > 1e-8:
        raise ValueError('Runtime jaw/tip geometry does not support this axial pad-span proxy')
    axial = (targets-np.asarray(jaw)) @ rotation[:, 2]
    pair_radius = float(np.linalg.norm(targets[1]-targets[0])/2)
    overlap = np.maximum(0, np.minimum(half_span, axial+cap_diameter_m/2)-np.maximum(-half_span, axial-cap_diameter_m/2))
    return {'target_axial_offset_from_jaw_m_each_frame': axial.tolist(),
            'inferred_pad_axial_span_about_jaw_m': [-half_span, half_span],
            'cap_centre_inside_inferred_pad_span_with_repeatability': bool(abs(float(axial.mean()))+pair_radius <= half_span),
            'cap_diameter_envelope_pad_axial_overlap_m_each_frame': overlap.tolist(),
            'pad_span_note': 'Symmetric pad span inferred from runtime jaw-middle/tip geometry. Diameter envelope is an overlap proxy, not measured cap axial thickness or verified contact patch.'}


def candidate_jaw_goal(candidate, step, observation_sha256):
    """Resolve one observation-bound grasp row, without executing or altering it."""
    if candidate.get('observation_sha256') != observation_sha256:
        raise ValueError('Candidate belongs to a different observation')
    if not isinstance(step, int) or step < 0 or step >= len(candidate.get('waypoints', [])):
        raise ValueError('Candidate step is outside waypoint list')
    row = candidate['waypoints'][step]
    if row.get('model_waypoint', {}).get('phase') != 'grasp':
        raise ValueError('Intended pregrasp goal must reference a grasp endpoint')
    goal = np.asarray(row.get('robot_jaw_xyz_m'), float)
    if goal.shape != (3,) or not np.isfinite(goal).all():
        raise ValueError('Candidate jaw goal is not a finite robot-frame point')
    return {'robot_m': goal.tolist(), 'step': step, 'metric_point_source': row.get('metric_point_source'),
            'source': 'explicit_observation_bound_candidate_jaw_goal',
            'note': 'This goal is separate from the freshly observed cap center; endpoint overrides are not ER predictions.'}


def intended_goal_metrics(goal, targets, jaw, up, geometry):
    """Keep endpoint accuracy separate from cap-center displacement and pad fit."""
    goal, jaw = np.asarray(goal, float), np.asarray(jaw, float)
    mean = np.mean(np.asarray(targets, float), axis=0)
    relative = goal-mean
    vertical = float(relative @ up)
    error = float(np.linalg.norm(jaw-goal))
    return {'intended_jaw_goal_robot_m': goal.tolist(), 'fresh_cap_center_mean_robot_m': mean.tolist(),
            'actual_jaw_to_intended_goal_error_m': error, 'actual_jaw_within_2mm_of_intended_goal': error <= .002,
            'intended_goal_offset_from_fresh_cap_center_robot_m': relative.tolist(),
            'intended_goal_true_up_offset_from_fresh_cap_center_m': vertical,
            'intended_goal_lateral_offset_from_fresh_cap_center_m': float(np.linalg.norm(relative-up*vertical)),
            'geometric_candidate_at_intended_goal_under_priors': bool(error <= .002
                and geometry['inside_gap_after_repeatability_allowance']
                and geometry['cap_centre_inside_inferred_pad_span_with_repeatability']),
            'advisory_only_no_dispatch_gate': True,
            'note': 'Intentional jaw offset is not an error to cap center. Fit uses measured current pose/opening and height/CAD/product priors; no grip or lift is proven.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--report-folder', type=Path, required=True)
    p.add_argument('--target-point', type=float, nargs=2,
                   help='Fresh raw look fractions for this stationary BEFORE-close assessment only; never reuse after motion')
    p.add_argument('--target-negative-point', type=float, nargs=2,
                   help='Fresh raw-image exclusion point for SAM; requires --target-point and stationary review')
    p.add_argument('--candidate', type=Path, help='Observation-bound candidate with explicit adjusted jaw endpoint')
    p.add_argument('--step', type=int, help='Grasp execution-step index in candidate waypoint list')
    args = p.parse_args()
    if args.target_negative_point is not None and args.target_point is None:
        p.error('--target-negative-point requires --target-point')
    if (args.candidate is None) != (args.step is None):
        p.error('--candidate and --step must be supplied together')
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance, identity, objects, registry, vision
    from hub.motion import Arm
    from validate_pose import plan_pose
    obs = json.loads((args.run_dir/'observation.json').read_text())
    args.report_folder.mkdir(parents=True, exist_ok=True)
    who = identity.current_member()
    published = registry.ROOT/'state/analysis'/who
    published.mkdir(parents=True, exist_ok=True)
    arm = Arm(obs['arm'])
    start = arm.q().copy()
    report = {'kind': 'readonly_pregrasp_assessment', 'robot_motion_executed': False,
              'camera': obs['camera'],
              'close_ready': None, 'close_ready_status': 'unknown', 'frames': [],
              'advisory_only_no_dispatch_gate': True,
              'localization': 'named_finder' if args.target_point is None else 'fresh_raw_point_SAM_before_motion_only',
              'target_point_raw_fractions': args.target_point,
              'target_negative_point_raw_fractions': args.target_negative_point,
              'before': arm.state(), 'observation_source': str((args.run_dir/'observation.json').resolve())}

    def save_image(image, label):
        name = f'pregrasp-{label}-{time.time_ns()}.png'
        image.save(args.report_folder/name)
        image.save(published/name)
        return {'path': str(args.report_folder/name), 'url': f'{registry.MONITOR_URL}/analysis/{who}/{name}',
                'sha256': hashlib.sha256((args.report_folder/name).read_bytes()).hexdigest()}

    try:
        if args.candidate is not None:
            candidate = json.loads(args.candidate.read_text())
            goal_record = candidate_jaw_goal(candidate, args.step, hashlib.sha256((args.run_dir/'observation.json').read_bytes()).hexdigest())
            goal_record.update(candidate_path=str(args.candidate.resolve()), candidate_sha256=hashlib.sha256(args.candidate.read_bytes()).hexdigest())
            report['intended_jaw_goal'] = goal_record
        basis = vision.to_robot(obs['camera'], np.vstack([np.zeros(3), np.eye(3)]))
        camera_rotation, camera_origin = (basis[1:]-basis[0]).T, basis[0]
        if not np.allclose(camera_rotation, obs['camera_to_robot_rotation'], atol=1e-6, rtol=0) or not np.allclose(camera_origin, obs['camera_origin_robot_m'], atol=1e-6, rtol=0):
            raise RuntimeError('Calibration changed since source observation')
        up = np.asarray(arm.profile['frame']['vertical_m'], float)
        up /= np.linalg.norm(up)
        rotation, origin = clearance.link6_pose(arm)
        jaw = origin+rotation @ np.asarray(arm.profile['tool']['jaw_point_link6_m'])
        ratio = float(arm.gripper())
        report.update(jaw_robot_m=jaw.tolist(), opening_ratio=ratio,
                      closing_axis_robot=rotation[:, 1].tolist(),
                      closing_axis_from_level_deg=float(np.degrees(np.arcsin(np.clip(abs(rotation[:, 1] @ up), 0, 1)))),
                      encoder_derived_model_gap_m=2*clearance.FINGER_TRAVEL_M*ratio,
                      empty_closed_ratio_runtime=arm.profile.get('gripper', {}).get('empty_closed_ratio'),
                      empty_baseline_note='Runtime registry baseline; no new empty closure performed',
                      tool_mount_rotation_deg=arm.profile['tool'].get('mount_rotation_deg'),
                      height_hypothesis_m=obs['height_hypothesis_m'])
        plane = dict(obs['table_camera'])
        plane['offset_m'] -= obs['height_hypothesis_m']*float(np.asarray(plane['normal']) @ (camera_rotation.T @ up))
        targets, previous = [], -float('inf')
        for index in range(2):
            if np.max(np.abs(arm.q()-start)) > .0015:
                raise RuntimeError('Arm changed; fresh point cannot be reused after motion')
            frame = vision.snapshot(obs['camera'])
            if not 0 <= frame.age_s < 2 or frame.unix_s <= previous:
                raise RuntimeError('Two fresh distinct frames required')
            previous = frame.unix_s
            record = {'frame_unix_s': frame.unix_s, 'capture_age_s': frame.age_s,
                      'visible_cap': False, 'raw_image': save_image(Image.fromarray(frame.rgb), f'raw-{index}')}
            report['frames'].append(record)
            image = Image.fromarray(frame.rgb.copy())
            try:
                if args.target_point is None:
                    hits = [hit for hit in objects.find(obs['object'], frame, obs['table_camera'])['found'] if hit['accepted']]
                else:
                    from hub import segment
                    hits = [fresh_point_hit(frame.rgb, args.target_point, segment.segment, args.target_negative_point)]
                    record['prompt_uv_raw'] = hits[0]['prompt_uv_raw']
                    record['negative_prompt_uv_raw'] = hits[0].get('negative_prompt_uv_raw')
                record['accepted_cap_count'] = len(hits)
                if len(hits) == 1:
                    hit = hits[0]
                    rows, cols = np.nonzero(hit['_mask'])
                    if len(rows):
                        target_camera_point = vision.ray_to_plane(frame, plane, float(cols.mean()), float(rows.mean()))
                        if target_camera_point is not None:
                            target = vision.to_robot(obs['camera'], np.asarray([target_camera_point]))[0]
                            targets.append(target)
                            record.update(visible_cap=True, target_robot_m=target.tolist(),
                                          target_uv_raw=[float(cols.mean()), float(rows.mean())],
                                          box_raw_xyxy=hit['box_rgb_xyxy'], match=hit.get('match'))
                            ImageDraw.Draw(image).rectangle(hit['box_rgb_xyxy'], outline='magenta', width=3)
            except Exception as exc:
                record['detection_error'] = f'{type(exc).__name__}: {exc}'
            if obs.get('display_rotation_cw'):
                image = image.rotate(-obs['display_rotation_cw'], expand=True)
            record['annotated_image'] = save_image(image, f'cap-{index}')
        report['visible_cap_in_both_frames'] = len(targets) == 2
        if len(targets) == 2:
            geometry = assess_geometry(targets, jaw, rotation, up, ratio, clearance.FINGER_TRAVEL_M)
            geometry.update(pad_span_geometry(targets, jaw, rotation, arm.profile['tool']['jaw_point_link6_m'],
                                             arm.profile['tool']['jaw_tip_link6_m']))
            report['geometry'] = geometry
            report['close_ready_under_saved_height_and_CAD_priors'] = geometry['geometric_close_candidate']
            target = np.mean(targets, axis=0)
            intended_jaw = np.asarray(report['intended_jaw_goal']['robot_m']) if args.candidate is not None else target
            if args.candidate is None:
                report['intended_jaw_goal'] = {'robot_m': target.tolist(), 'source': 'fresh_cap_center_no_explicit_jaw_offset'}
            report['intended_goal_assessment'] = intended_goal_metrics(intended_jaw, targets, jaw, up, geometry)
            goal = intended_jaw-rotation @ np.asarray(arm.profile['tool']['jaw_point_link6_m'])
            report['endpoint_public_API_plan'] = plan_pose(arm, goal)
            report['endpoint_public_API_goal_source'] = report['intended_jaw_goal']['source']
            report['endpoint_note'] = 'Pose-only numerical correction assessment; no path checked. Below-10mm correction may be refused.'
            if not geometry['geometric_close_candidate']:
                report.update(close_ready=False, close_ready_status='geometric_conditions_not_met')
        else:
            report['visibility_note'] = 'Cap missing, ambiguous or occluded; no stale target substituted.'
        report['unresolved_metrology'] = {
            'target_height_uncertainty_m': None, 'calibration_systematic_uncertainty_m': None,
            'actual_pad_separation_error_m': None, 'pad_overlap_m': None,
            'note': 'Height is an explicit hypothesis, not a measured cap center. Unknowns qualify physical confidence; this report does not automatically block supervised load-guarded closure.'}
        overlay_start = time.time()
        overlay = clearance.overlay(arm, camera=obs['camera'])
        report['gripper_overlay'] = save_image(Image.fromarray(overlay), 'tool-overlay')
        report['gripper_overlay']['separate_snapshot_between_unix_s'] = [overlay_start, time.time()]
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        arm.ik.update_configuration(start)
        report['after'] = arm.state()
        report['measured_joint_change_rad'] = float(np.max(np.abs(arm.q()-start)))
        if report['measured_joint_change_rad'] > .0015:
            report.update(close_ready=None, close_ready_status='arm_changed_during_assessment')
            report['close_ready_under_saved_height_and_CAD_priors'] = None
            if 'intended_goal_assessment' in report:
                report['intended_goal_assessment']['geometric_candidate_at_intended_goal_under_priors'] = None
        report['page_url'] = f'{registry.MONITOR_URL}/analysis/{who}'
        path = args.report_folder/'pregrasp_assessment.json'
        path.write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(path), **report}, indent=2))


if __name__ == '__main__':
    main()
