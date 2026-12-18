"""Align a current held object's reviewed axis using public tool roll.

2026-10-24. Experimental, not placement certification. Imports existing pose
review, native roll and capture APIs. Requires current whole-object hull and
independent measured support alternatives; rigid attachment remains a hypothesis.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial.transform import Rotation
from fit_move_capture import unit, validate_review, read, save


def alignment_angle(body_axis, tool_axis, up, *, max_angle_deg):
    """Signed bounded rotation about current mounted tool z toward runtime up."""
    if not np.isfinite(max_angle_deg) or not 0 < max_angle_deg <= 45:
        raise ValueError('Review a finite angular bound in (0,45] degrees')
    body, axis, vertical = map(unit, (body_axis, tool_axis, up))
    source = body - axis*(body@axis)
    target = vertical - axis*(vertical@axis)
    if min(np.linalg.norm(source), np.linalg.norm(target)) < 1e-6:
        raise ValueError('Axial roll cannot resolve this axis alignment')
    angle = np.degrees(np.arctan2(axis@np.cross(source, target), source@target))
    command = float(np.clip(angle, -max_angle_deg, max_angle_deg))
    predicted = Rotation.from_rotvec(axis*np.radians(command)).apply(body)
    return dict(angle_deg=command, full_alignment_deg=float(angle),
                before_tilt_deg=float(np.degrees(np.arccos(np.clip(body@vertical, -1, 1)))),
                predicted_tilt_deg=float(np.degrees(np.arccos(np.clip(predicted@vertical, -1, 1)))))


def sweep_gap(vertices, jaw, axis, up, levels, angle_deg, *, max_step_deg=.5):
    """Conservative sampled rigid-hull height above every measured plane."""
    points, jaw, levels = np.asarray(vertices, float), np.asarray(jaw, float), np.asarray(levels, float)
    if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
            or jaw.shape != (3,) or levels.ndim != 1 or not len(levels)
            or not all(np.isfinite(v).all() for v in (points, jaw, levels))
            or not np.isfinite(angle_deg) or not np.isfinite(max_step_deg) or max_step_deg <= 0):
        raise ValueError('Finite current hull, jaw, planes and positive sampling bound required')
    axis, up = unit(axis), unit(up)
    count = max(2, int(np.ceil(abs(angle_deg)/max_step_deg))+1)
    angles = np.linspace(0, np.radians(angle_deg), count)
    relative = points-jaw
    rotations = Rotation.from_rotvec(angles[:, None]*axis).as_matrix()
    swept = np.einsum('aij,vj->avi', rotations, relative)+jaw
    allowance = float(np.linalg.norm(relative, axis=1).max()*abs(angles[1]-angles[0])/2)
    return dict(minimum_gap_m=float((swept@up).min()-levels.max()-allowance),
                sampling_allowance_m=allowance, sample_count=count,
                attachment_is_hypothesis=True)


def run(*, hub_root, arm, camera, hull, body_review, output, scene_review,
        execute=False, max_angle_deg=30., min_clearance_m=.01,
        max_review_age_s=120., max_pose_change_rad=.0015, max_aperture_change=.01):
    """Plan once from reviewed current geometry; optionally roll then capture."""
    if not str(scene_review).strip() or not all(np.isfinite(x) and x > 0 for x in
            (min_clearance_m, max_review_age_s, max_pose_change_rad, max_aperture_change)):
        raise ValueError('Current review and positive finite named bounds required')
    # Validate caller bounds even before opening an arm connection.
    alignment_angle([0,1,0], [1,0,0], [0,0,1], max_angle_deg=max_angle_deg)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    destination = output/'report.json'
    result = dict(status='preflight', motion_commanded=False, motion_outcome_unknown=False,
                  release_authorized=False, scene_review=scene_review, started_s=time.time())
    save(destination, result)
    sys.path.insert(0, str(hub_root))
    from hub.motion import Arm
    from hub.multiview import snapshot_all
    robot = Arm(arm)
    try:
        shape, body = read(hull), read(body_review)
        views = read(shape['capture'])
        body_views = read(Path(body['source'])/'report.json')
        state = robot.state()
        for evidence in (views, body_views):
            validate_review(state, evidence, max_review_age_s=max_review_age_s,
                max_pose_change_rad=max_pose_change_rad, max_aperture_change=max_aperture_change)
        if not robot.profile['gripper']['empty_closed_ratio']+.05 < state['gripper_ratio'] < .95:
            raise ValueError('Reviewed retained grasp required')
        axis, up = unit(robot.tool_axis()), unit(robot.profile['frame']['vertical_m'])
        angle = alignment_angle(body['axis_robot_hypothesis'], axis, up, max_angle_deg=max_angle_deg)
        result.update(before=state, alignment=angle, hull=str(hull), body_review=str(body_review))
        if abs(angle['angle_deg']) < np.degrees(.02):
            result['status'] = 'no_trackable_roll_needed'
            return result
        plan = robot.plan_tool_roll(angle['angle_deg'], camera=camera)
        result['plan'] = plan
        support = shape['support_projection']['alternatives']
        gap = sweep_gap(shape['vertices_robot_m'], plan['jaw_target_m'], axis, up,
            [row['support_height_m'] for row in support], angle['angle_deg'])
        result['payload_sweep'] = gap
        if not plan['ok'] or gap['minimum_gap_m'] < min_clearance_m:
            result['status'] = 'sweep_refused'
            return result
        result['status'] = 'planned'
        if not execute:
            return result
        validate_review(robot.state(), views, max_review_age_s=max_review_age_s,
            max_pose_change_rad=max_pose_change_rad, max_aperture_change=max_aperture_change)
        result.update(status='dispatch_pending', motion_commanded=True, motion_outcome_unknown=True)
        save(destination, result)
        with robot.attached_payload():
            result['roll'] = robot.roll_tool_by(angle['angle_deg'], camera=camera,
                segment_duration_s=1., timeout_s=60.)
        result['status'] = 'needs_image_review' if result['roll']['reached'] else 'angle_unconfirmed'
    except Exception as exc:
        result.update(status='interrupted' if result['motion_commanded'] else 'preflight_error',
                      error=f'{type(exc).__name__}: {exc}', refusal=getattr(exc, 'report', None))
    finally:
        if result['motion_commanded']:
            try:
                robot.hold()
                result['after'] = robot.state()
                result['motion_outcome_unknown'] = False
                result['views'] = snapshot_all(arm=arm, output=output/'views')
            except Exception as exc:
                result['final_observation_error'] = str(exc)
        result['elapsed_s'] = time.time()-result['started_s']
        save(destination, result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','arm','camera','hull','body-review','output','scene-review'):
        p.add_argument('--'+key, required=True)
    p.add_argument('--execute', action='store_true')
    for key, default in [('max-angle-deg',30.), ('min-clearance-m',.01),
                         ('max-review-age-s',120.), ('max-pose-change-rad',.0015),
                         ('max-aperture-change',.01)]:
        p.add_argument('--'+key, type=float, default=default)
    result = run(**vars(p.parse_args()))
    print(json.dumps(result))
    if result['status'] not in ('planned','needs_image_review','no_trackable_roll_needed'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
