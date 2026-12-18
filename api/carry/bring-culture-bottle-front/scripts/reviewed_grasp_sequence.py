"""Compose move_and_plan_grasp entries and a reviewed vertical continuation.

Added 2026-10-24; robot-free qualification only until a live trial is recorded.
One durable result spans start and resume. Actual image interpretation remains
explicit: a completed controller command does not prove a grasp or clearance.
"""
import argparse
import fcntl
import hashlib
import inspect
import json
import math
from pathlib import Path
import sys
import time

from move_and_plan_grasp import (
    _images, capture_plan_and_approach, move_and_plan_grasp, plan_landmark_and_move,
)


def _vertical_api(config):
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'cap/cap_rotation'))
    from reviewed_vertical_move import reviewed_vertical_move
    return reviewed_vertical_move


def _state(config):
    sys.path.insert(0, str(config['hub_root']))
    from hub.motion import Arm
    return Arm(config['arm']).state()


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _save(result):
    result['images'] = _images(result['stages'])
    result['updated_s'] = time.time()
    path = Path(result['receipt'])
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(result, indent=2)+'\n')
    temporary.replace(path)


def _first_api(options):
    sources = [key for key in ('measurement', 'selections', 'points')
               if options.get(key) is not None]
    if len(sources) != 1:
        raise ValueError('Exactly one measurement, selections or points source required')
    return {'measurement': plan_landmark_and_move,
            'selections': capture_plan_and_approach, 'points': move_and_plan_grasp}[sources[0]]


def _settled_move(report):
    """Find the physical receipt, never a planner's hypothetical end state."""
    if report.get('motion_commanded') and report.get('hold_completed_s') and report.get('after'):
        return report
    for stage in report.get('stages', {}).values():
        found = _settled_move(stage.get('report', {}))
        if found:
            return found
    return None


def _check_state(reference, current, *, max_pose_change_rad, max_gripper_change):
    if reference.get('arm') != current.get('arm'):
        raise ValueError('Reviewed arm identity changed')
    for key, tolerance in (('q_rad', max_pose_change_rad),
                           ('gripper_ratio', max_gripper_change)):
        a, b = reference[key], current[key]
        if key == 'gripper_ratio':
            a, b = [a], [b]
        if not a or len(a) != len(b) or not all(math.isfinite(v) for v in [*a, *b]):
            raise ValueError('Missing or nonfinite measured state')
        if max(abs(x-y) for x, y in zip(a, b)) > tolerance:
            raise ValueError('Reviewed pose or gripper changed; re-observe before continuing')


def _start(config, output, first, execute):
    if not isinstance(first, dict):
        raise ValueError('First-stage arguments required')
    if {'session', 'output', 'execute'} & first.keys():
        raise ValueError('Session, output and execute belong to the combined API')
    api = _first_api(first)
    # Catch invalid options before creating an irreversible dispatch marker.
    inspect.signature(api).bind(session=config, output=output/'first', execute=execute, **first)
    output.mkdir(parents=True, exist_ok=False)
    result = dict(kind='reviewed_grasp_sequence', config=config, status='first_running',
                  execute=execute, motion_outcome_unknown=execute, motion_commanded=False,
                  receipt=str(output/'result.json'), stages={})
    _save(result)
    tick = time.monotonic()
    try:
        report = api(session=config, output=output/'first', execute=execute, **first)
        result['stages']['first'] = dict(report=report, elapsed_s=time.monotonic()-tick)
        result['motion_commanded'] = bool(report.get('motion_commanded'))
        result['motion_outcome_unknown'] = bool(report.get('motion_outcome_unknown', False))
        result['status'] = report['status']
        moved = _settled_move(report)
        if execute and report['status'] in ('needs_image_review', 'goal_unconfirmed', 'candidates_ready'):
            if not moved or moved.get('error') or result['motion_outcome_unknown']:
                result['status'] = 'first_outcome_unresolved'
                result['motion_outcome_unknown'] = True
            elif not (_images(moved.get('multiview', {})) or _images(moved.get('observation', {}))):
                result['status'] = 'first_images_missing'
            else:
                result.update(status='awaiting_image_review',
                              review_token=_digest(report),
                              review_state=moved['after'],
                              review_after_s=moved['hold_completed_s'])
    except Exception as exc:
        result.update(status='first_error', error=f'{type(exc).__name__}: {exc}')
        lower = output/'first/result.json'
        if lower.exists():
            try:
                report = json.loads(lower.read_text())
                result['stages']['first'] = dict(report=report)
                result['motion_commanded'] |= bool(report.get('motion_commanded'))
            except (OSError, ValueError) as error:
                result['receipt_error'] = str(error)
        # An exception after dispatch intent never authorizes an automatic retry.
    finally:
        _save(result)
    return result


def _continue(result, vertical, scene_review, review_token, *, max_review_age_s,
              max_pose_change_rad, max_gripper_change):
    if result['status'] != 'awaiting_image_review':
        raise ValueError('Continuation requires a settled, image-reviewable first stage')
    if not scene_review or not scene_review.strip():
        raise ValueError('Review the actual object, both fingers and intended swept path')
    if review_token != result.get('review_token') or review_token != _digest(result['stages']['first']['report']):
        raise ValueError('Review token does not match this first-stage evidence')
    moved = _settled_move(result['stages']['first']['report'])
    if not moved or moved.get('error'):
        raise ValueError('Missing settled movement evidence')
    age = time.time()-moved['hold_completed_s']
    if not math.isfinite(age) or not 0 <= age <= max_review_age_s:
        raise ValueError('First-stage image evidence is stale; re-observe before continuing')
    allowed = {'distance_m', 'lateral_delta', 'toward_down_deg', 'yaw_deg',
               'motion_phase', 'planning_margin_m', 'contact_label'}
    if not isinstance(vertical, dict) or set(vertical)-allowed:
        raise ValueError('Only vertical motion parameters may change on continuation')
    if not {'distance_m', 'motion_phase'} <= vertical.keys():
        raise ValueError('Current vertical distance and phase required')
    config = result['config']
    current = _state(config)
    _check_state(moved['after'], current, max_pose_change_rad=max_pose_change_rad,
                 max_gripper_change=max_gripper_change)
    api = _vertical_api(config)
    output = Path(result['receipt']).parent/'vertical'
    result.update(status='vertical_running', motion_outcome_unknown=True,
                  review=dict(text=scene_review, token=review_token, state=current,
                              age_s=age, thresholds=dict(max_review_age_s=max_review_age_s,
                              max_pose_change_rad=max_pose_change_rad,
                              max_gripper_change=max_gripper_change)))
    _save(result)  # Crash/concurrent resume cannot repeat the second dispatch.
    tick = time.monotonic()
    try:
        report = api(hub_root=config['hub_root'], arm=config['arm'],
                     camera=config.get('vertical_camera', 'head'), output=output,
                     scene_review=scene_review, execute=True, **vertical)
        result['stages']['vertical'] = dict(report=report, elapsed_s=time.monotonic()-tick)
        result['status'] = report['status']
        result['motion_commanded'] |= bool(report.get('motion_commanded'))
        result['motion_outcome_unknown'] = bool(report.get('motion_outcome_unknown', False))
    except Exception as exc:
        result.update(status='vertical_error', error=f'{type(exc).__name__}: {exc}')
        lower = output/'report.json'
        if lower.exists():
            try:
                report = json.loads(lower.read_text())
                result['stages']['vertical'] = dict(report=report)
                result['motion_commanded'] |= bool(report.get('motion_commanded'))
            except (OSError, ValueError) as error:
                result['receipt_error'] = str(error)
    finally:
        _save(result)
    return result


def reviewed_grasp_sequence(*, output, session=None, first=None, execute=False,
                            resume=False, vertical=None, scene_review=None,
                            review_token=None, max_review_age_s=120.,
                            max_pose_change_rad=.0015, max_gripper_change=.01):
    """Start or continue one measured approach/vertical sequence without replay.

    Start uses the existing first-stage function and returns images for review.
    Resume reuses that receipt, checks evidence age/current pose/aperture, then
    imports reviewed_vertical_move. No closure or success claim is implied.
    """
    for value in (max_review_age_s, max_pose_change_rad, max_gripper_change):
        if not math.isfinite(value) or value <= 0:
            raise ValueError('Finite positive review thresholds required')
    output = Path(output).resolve()
    if resume:
        if first is not None or session is not None or not execute:
            raise ValueError('Resume uses saved setup and requires execute=True')
        with (output/'sequence.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = json.loads((output/'result.json').read_text())
            if result.get('kind') != 'reviewed_grasp_sequence' or Path(result['receipt']) != output/'result.json':
                raise ValueError('Wrong composition receipt')
            return _continue(result, vertical, scene_review, review_token,
                max_review_age_s=max_review_age_s, max_pose_change_rad=max_pose_change_rad,
                max_gripper_change=max_gripper_change)
    if vertical is not None or scene_review is not None or review_token is not None:
        raise ValueError('Review second-stage parameters after seeing first-stage images')
    config = dict(session) if isinstance(session, dict) else json.loads(Path(session).read_text())
    config.setdefault('arm', 'arm1')
    return _start(config, output, first, execute)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--session', type=Path)
    parser.add_argument('--first', type=Path, help='JSON of existing first-stage keyword arguments')
    parser.add_argument('--vertical', type=Path, help='JSON of reviewed continuation parameters')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--scene-review')
    parser.add_argument('--review-token')
    parser.add_argument('--max-review-age-s', type=float, default=120.)
    parser.add_argument('--max-pose-change-rad', type=float, default=.0015)
    parser.add_argument('--max-gripper-change', type=float, default=.01)
    args = vars(parser.parse_args())
    for key in ('first', 'vertical'):
        if args[key] is not None:
            args[key] = json.loads(args[key].read_text())
    result = reviewed_grasp_sequence(**args)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
