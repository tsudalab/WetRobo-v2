"""Fit pointing from current feedback, then run reviewed move/capture once.

Created 2026-10-24. Reuses paired_reach and reviewed_vertical_move; nominal
body-normal preservation is a hypothesis, never physical attachment/support.
No joint commands, guard changes, stored target poses or automatic retries.

Reuse audit2026-10-24: level_destination.plan_level_destination already accepts
source_normal and target_normal. Forward the latter through paired_reach to
request a changed object attitude; preserve the existing whole-path review.
No optimizer or controller is reimplemented here.

Reuse audit2026-10-24: find_api(calls=['paired_reach','reviewed_vertical_move'])
returned this fitter. Its optional native_path dispatch imports the existing
reviewed_vertical_move waypoint composition, preserving the fitted flange and
axis directly instead of converting them to segmented pointing commands.
"""
import argparse
import inspect
from pathlib import Path
import sys
import time
import numpy as np
from reviewed_vertical_move import (read, save, locked, reviewed_move_and_capture,
    capture_for_reviewed_move, append_api_search, _validate_search,
    reviewed_vertical_move)


def unit(value):
    value = np.asarray(value, float)
    if value.shape != (3,) or not np.isfinite(value).all() or np.linalg.norm(value) < 1e-8:
        raise ValueError('Finite nonzero 3-vector required')
    return value / np.linalg.norm(value)


def pointing_arguments(initial, target, up):
    """Express a measured-axis target as yaw then inclination toward down."""
    a, b, up = unit(initial), unit(target), unit(up)
    ap, bp = a - (a @ up)*up, b - (b @ up)*up
    if min(np.linalg.norm(ap), np.linalg.norm(bp)) < 1e-8:
        raise ValueError('Vertical-axis yaw is degenerate; use another planner')
    yaw = np.degrees(np.arctan2(up @ np.cross(ap, bp), ap @ bp))
    toward = np.degrees(np.arccos(np.clip(b @ up, -1, 1)) - np.arccos(np.clip(a @ up, -1, 1)))
    return dict(yaw_deg=float(yaw), toward_down_deg=float(toward))


def fitted_displacement(fit, requested, jaw_offset, *, max_adjustment_m, current_jaw=None):
    """Preserve the optimizer's flange position instead of reconstructing its input."""
    stage = fit['stages'][0]
    start = fit['current_jaw_model_m'] if current_jaw is None else current_jaw
    command = (np.asarray(stage['plan']['goal']) + jaw_offset*unit(stage['tool_axis'])
               - np.asarray(start))
    adjustment = float(np.linalg.norm(command-np.asarray(requested)))
    if adjustment > max_adjustment_m:
        raise ValueError('Fitted command exceeds allowed displacement adjustment')
    return command, adjustment


def validate_review(state, views, *, max_review_age_s, max_pose_change_rad,
                    max_aperture_change):
    if views.get('stationary') is not True or views['after']['arm'] != state['arm']:
        raise ValueError('Stationary matching-arm image review required')
    if not views.get('frames') or any(not 0 <= time.time()-f['frame_unix_s'] <= max_review_age_s
                                     for f in views['frames']):
        raise ValueError('Fresh reviewed frames required')
    if np.max(abs(np.asarray(state['q_rad'])-views['after']['q_rad'])) > max_pose_change_rad:
        raise ValueError('Pose changed since image review')
    if abs(state['gripper_ratio']-views['after']['gripper_ratio']) > max_aperture_change:
        raise ValueError('Aperture changed since image review')


def _dependencies(hub_root):
    sys.path.insert(0, str(hub_root))
    base = Path(__file__).resolve().parents[2]
    for folder in ('see/molmo_er_grasp', 'microscope/microscope_stack'):
        sys.path.insert(0, str(base/folder))
    from hub.motion import Arm
    from paired_reach import preview_current_transfer
    return Arm, preview_current_transfer


def fit_move_capture(*, hub_root, arm, camera, delta_m, reviewed_views,
                     scene_review, output, motion_phase='payload', execute=False,
                     max_plane_tilt_deg=10., max_jaw_error_m=.005,
                     max_pose_change_rad=.0015, max_aperture_change=.01,
                     max_review_age_s=120., max_nfev=45, max_command_adjustment_m=.005,
                     query=None, limit=7, source_normal=None, measurement_options=None,
                     duration_s=None, target_normal=None, native_path=False):
    """Fit one current-state waypoint and reuse the guarded motion/capture API."""
    if query is not None:
        _validate_search(query, limit)
    measurement_options = dict(measurement_options or {})
    allowed_measurement = {'measurement_camera', 'measurement_points', 'measurement_output',
        'measurement_target_frame', 'measurement_table_point', 'measurement_window_px'}
    if set(measurement_options) - allowed_measurement:
        raise ValueError('measurement_options only accepts reviewed move measurement arguments')
    source_normal = None if source_normal is None else unit(source_normal).tolist()
    target_normal = None if target_normal is None else unit(target_normal).tolist()
    delta = np.asarray(delta_m, float)
    if delta.shape != (3,) or not np.isfinite(delta).all() or not scene_review.strip():
        raise ValueError('Finite displacement and actual scene review required')
    for value in (max_pose_change_rad, max_aperture_change, max_review_age_s, max_command_adjustment_m):
        if not np.isfinite(value) or value <= 0:
            raise ValueError('Finite positive review thresholds required')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    receipt = output/'composition.json'
    result = dict(status='started', motion_commanded=False, stages={}, receipt=str(receipt),
                  review=scene_review, reviewed_views=str(reviewed_views), delta_m=delta.tolist(),
                  source_normal=source_normal, target_normal=target_normal, requested_duration_s=duration_s,
                  dispatch_mode='native_path' if native_path else 'segmented')
    started = time.monotonic()
    dispatch = False
    try:
        Arm, preview = _dependencies(hub_root)
        robot = Arm(arm)
        views = read(reviewed_views)
        validate_review(robot.state(), views, max_review_age_s=max_review_age_s,
            max_pose_change_rad=max_pose_change_rad, max_aperture_change=max_aperture_change)
        initial = robot.tool_axis()
        up = unit(robot.profile['frame']['vertical_m'])
        fit = preview(robot, [delta], optimize_pointing=True,
            max_plane_tilt_deg=max_plane_tilt_deg, max_jaw_error_m=max_jaw_error_m,
            max_pose_change_rad=max_pose_change_rad, max_nfev=max_nfev,
            source_normal=source_normal, target_normal=target_normal)
        result['stages']['fit'] = fit
        result['status'] = 'fit_rejected'
        save(receipt, result)
        if not (fit['reachable'] and fit['plane_tilt_candidate'] and fit['pose_unchanged']):
            if query is not None:
                append_api_search(result, query=query, limit=limit, hub_root=hub_root)
            return result
        validate_review(robot.state(), views, max_review_age_s=max_review_age_s,
            max_pose_change_rad=max_pose_change_rad, max_aperture_change=max_aperture_change)
        offset = robot.profile['tool']['jaw_point_link6_m'][2]
        # state() rounds EE coordinates for reports. The downstream planner uses
        # full-precision ee(); match that reference, especially near a boundary.
        current_jaw = robot.ee()+offset*np.asarray(initial)
        command, adjustment = fitted_displacement(fit, delta, offset,
            max_adjustment_m=max_command_adjustment_m, current_jaw=current_jaw)
        result.update(command_delta_m=command.tolist(), command_adjustment_m=adjustment)
        rise = float(command @ up)
        if abs(rise) < 1e-8:
            rise = 0.
        if native_path:
            stage = fit['stages'][0]
            result['derived_arguments'] = dict(
                waypoint_deltas=[(np.asarray(stage['plan']['goal'])-robot.ee()).tolist()],
                tool_axis=stage['tool_axis'])
        else:
            angles = pointing_arguments(initial, fit['stages'][0]['tool_axis'], up)
            result['derived_arguments'] = dict(angles, distance_m=rise, lateral_delta=(command-rise*up).tolist())
        result.update(status='dispatch_pending' if execute else 'preview_pending', motion_outcome_unknown=execute)
        save(receipt, result)
        dispatch = execute
        move_api = reviewed_vertical_move if native_path else reviewed_move_and_capture
        capture_options = {} if native_path else dict(capture_output=output/'capture')
        moved = move_api(hub_root=hub_root, arm=arm, camera=camera,
            output=output/'move', **capture_options, scene_review=scene_review,
            motion_phase=motion_phase, execute=execute, duration_s=duration_s, **measurement_options,
            **result['derived_arguments'])
        result['stages']['move_capture'] = moved
        result.update(status=moved['status'], motion_commanded=moved['motion_commanded'],
                      motion_outcome_unknown=moved.get('motion_outcome_unknown', False))
    except Exception as exc:
        result.update(status='error', error=f'{type(exc).__name__}: {exc}', motion_outcome_unknown=dispatch)
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    if query is not None:
        append_api_search(result, query=query, limit=limit, hub_root=hub_root)
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    return result


def _sequence_config(fit_options):
    """Validate the downstream call before allowing the first movement."""
    config = dict(fit_options or {})
    if {'output', 'reviewed_views', 'scene_review', 'execute'} & config.keys():
        raise ValueError('Sequence owns fit output, captured views and review handoff')
    inspect.signature(fit_move_capture).bind(**config, output=None,
        reviewed_views=None, scene_review=None, execute=False)
    delta = np.asarray(config['delta_m'], float)
    if delta.shape != (3,) or not np.isfinite(delta).all():
        raise ValueError('Finite displacement required before first stage')
    if config.get('query') is not None:
        _validate_search(config['query'], config.get('limit', 7))
    if config.get('source_normal') is not None:
        config['source_normal'] = unit(config['source_normal']).tolist()
    if config.get('target_normal') is not None:
        config['target_normal'] = unit(config['target_normal']).tolist()
    return {k: str(v) if isinstance(v, Path) else v for k, v in config.items()}


def _prepare_sequence_stage(result, *, output, first_move, resume_capture,
                            capture_output, selections):
    """Call one existing first-stage API and bind its fresh capture receipt."""
    config = result['fit_options']
    capture_output = Path(capture_output or output/'first_capture').resolve()
    if resume_capture is not None:
        first = capture_for_reviewed_move(resume_capture, output=capture_output,
            hub_root=config['hub_root'], arm=config['arm'], selections=selections)
    else:
        first = reviewed_move_and_capture(hub_root=config['hub_root'], arm=config['arm'],
            camera=config['camera'], output=output/'first_move', capture_output=capture_output,
            selections=selections, **first_move)
        result['motion_commanded'] = first.get('motion_commanded', False)
        result['motion_outcome_unknown'] = first.get('motion_outcome_unknown', False)
    result['stages']['first'] = first
    capture = first['stages']['capture_refresh']
    if result['motion_outcome_unknown'] or capture['status'] != 'needs_image_review':
        result['status'] = 'first_stage_requires_recovery'
    else:
        result.update(status='needs_review', reviewed_views=str(capture_output/'report.json'))


def _continue_sequence(result, *, output, scene_review, execute):
    """Persist dispatch intent, then call the fitter exactly once."""
    receipt = output/'sequence.json'
    result.update(status='fit_pending', scene_review=scene_review, fit_execute=execute,
                  motion_outcome_unknown=execute)
    save(receipt, result)
    try:
        fitted = fit_move_capture(**result['fit_options'], reviewed_views=result['reviewed_views'],
            scene_review=scene_review, execute=execute, output=output/'fit')
        result['stages']['fit_move_capture'] = fitted
        result.update(status=fitted['status'],
            motion_commanded=result['motion_commanded'] or fitted.get('motion_commanded', False),
            motion_outcome_unknown=fitted.get('motion_outcome_unknown', False))
    except Exception as exc:
        result.update(status='fit_error', error=f'{type(exc).__name__}: {exc}',
                      motion_outcome_unknown=execute)
    finally:
        save(receipt, result)
    return result


def reviewed_then_fit_move_capture(*, output, fit_options=None, first_move=None,
                                   resume_capture=None, capture_output=None,
                                   selections=None, reviewer=None, resume=False,
                                   scene_review=None, execute=False):
    """Compose reviewed movement/refresh and fitting with an explicit image review.

    Supply exactly one first-stage operation and current fit arguments. Without
    a reviewer callback, preparation returns needs_review; resume uses the saved
    exact capture and never repeats the first stage. The callback receives the
    complete first-stage result and must actually review its new images.
    Created2026-10-24; no stored poses or automatic visual approval.
    """
    output = Path(output).resolve()
    receipt = output/'sequence.json'
    if resume:
        if any(v is not None for v in (fit_options, first_move, resume_capture,
                                      capture_output, selections, reviewer)):
            raise ValueError('Resume uses saved stage/config; supply only current scene_review and execute')
        if not isinstance(scene_review, str) or not scene_review.strip():
            raise ValueError('Actual review of the prepared images is required')
    else:
        if (first_move is None) == (resume_capture is None):
            raise ValueError('Choose first_move or resume_capture')
        if execute or scene_review is not None:
            raise ValueError('Prepare first; fitted execution needs reviewer callback or reviewed resume')
        config = _sequence_config(fit_options)
        if first_move is not None:
            first_move = dict(first_move)
            if {'hub_root', 'arm', 'camera', 'output', 'capture_output', 'selections'} & first_move.keys():
                raise ValueError('Sequence binds first movement hardware and output')
        if reviewer is not None and not callable(reviewer):
            raise ValueError('reviewer must be callable')
        output.mkdir(parents=True, exist_ok=False)
    with locked(receipt):
        if resume:
            result = read(receipt)
            if result['status'] != 'needs_review':
                raise RuntimeError('Sequence already attempted or first stage unresolved; no automatic replay')
        else:
            result = dict(status='preparing', receipt=str(receipt), stages={}, fit_options=config,
                          motion_commanded=False,
                          motion_outcome_unknown=bool(first_move and first_move.get('execute')))
            save(receipt, result)
            try:
                _prepare_sequence_stage(result, output=output, first_move=first_move,
                    resume_capture=resume_capture, capture_output=capture_output, selections=selections)
            except Exception as exc:
                result.update(status='prepare_error', error=f'{type(exc).__name__}: {exc}',
                    motion_outcome_unknown=bool(first_move and first_move.get('execute')))
            finally:
                save(receipt, result)
        if not resume:
            if reviewer is None or result['status'] != 'needs_review':
                return result
            decision = reviewer(result)
            if not isinstance(decision, dict) or not isinstance(decision.get('scene_review'), str) or not decision['scene_review'].strip():
                raise ValueError('Reviewer must return a current scene_review and explicit execute decision')
            scene_review, execute = decision['scene_review'], decision.get('execute', False)
            if not isinstance(execute, bool):
                raise ValueError('Explicit boolean execution decision required')
        return _continue_sequence(result, output=output, scene_review=scene_review, execute=execute)


def _fitted_move_receipt(source):
    """Resolve a recorded lower API receipt, never guess an internal run path."""
    stages = source.get('stages', {})
    fitted = stages.get('fit_move_capture', stages.get('fit_or_refresh', source))
    lower = fitted.get('stages', {}).get('move_capture', {})
    if lower.get('mode') == 'waypoint_path':
        path = Path(lower['receipt']).resolve(strict=True)
        if read(path) != lower:
            raise ValueError('Stored native path receipt differs from the fitted movement')
        return path
    move = lower.get('stages', {}).get('move', {})
    if not lower.get('receipt') or not move.get('receipt') or 'motion_commanded' not in move:
        raise ValueError('Fit or completed sequence with a reviewed movement receipt required')
    path = Path(lower['receipt']).resolve(strict=True)
    actual = read(path)
    if actual.get('stages', {}).get('move') != move or actual.get('status') != lower.get('status'):
        raise ValueError('Stored lower receipt belongs to a different movement')
    return path


def refresh_fit_capture(receipt, *, output, selections=None, query=None, limit=7,
                        ray_tolerance_m=.005, max_frame_age_s=5.,
                        max_frame_span_s=.5, max_condition_number=100.):
    """Refresh current evidence from a fit/sequence receipt without replaying motion.

    Keep the historical verdict and all measurements alongside the new capture.
    Current-state images still require review; neither capture nor search verifies
    the historical move, object identity, attachment or support. Added2026-10-24.
    """
    source_path = Path(receipt).resolve(strict=True)
    if query is not None:
        _validate_search(query, limit)
    source = read(source_path)
    lower_path = _fitted_move_receipt(source)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    destination = output/'composition.json'
    result = dict(kind='refresh_fit_capture', receipt=str(destination),
        source_receipt=str(source_path), status=source['status'], refresh_status='running',
        motion_commanded=False, motion_outcome_unknown=False,
        historical_motion_commanded=source.get('motion_commanded', False),
        historical_motion_outcome_unknown=source.get('motion_outcome_unknown', False),
        stages=dict(source=source))
    save(destination, result)
    started = time.monotonic()
    try:
        options = dict(output=output/'capture', selections=selections,
            ray_tolerance_m=ray_tolerance_m, max_frame_age_s=max_frame_age_s,
            max_frame_span_s=max_frame_span_s, max_condition_number=max_condition_number)
        refreshed = capture_for_reviewed_move(lower_path, **options)
        result['stages']['refresh'] = refreshed
        result['refresh_status'] = refreshed['stages']['capture_refresh']['status']
    except Exception as exc:
        result.update(refresh_status='error', error=f'{type(exc).__name__}: {exc}')
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(destination, result)
    if query is not None:
        append_api_search(result, query=query, limit=limit, hub_root=read(lower_path).get('hub_root'))
        result['elapsed_s'] = time.monotonic()-started
        save(destination, result)
    return result


def refresh_main():
    """Expose current observation using only the public fit/sequence receipt."""
    import json
    p = argparse.ArgumentParser(description=refresh_fit_capture.__doc__)
    p.add_argument('--receipt', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--selections', type=Path)
    p.add_argument('--find-api-query', dest='query')
    p.add_argument('--find-api-limit', dest='limit', type=int, default=7)
    p.add_argument('--ray-tolerance-m', type=float, default=.005)
    p.add_argument('--max-frame-age-s', type=float, default=5.)
    p.add_argument('--max-frame-span-s', type=float, default=.5)
    p.add_argument('--max-condition-number', type=float, default=100.)
    result = refresh_fit_capture(**vars(p.parse_args(sys.argv[2:])))
    print(json.dumps(result))
    if result['refresh_status'] != 'needs_image_review':
        raise SystemExit(1)


def sequence_main():
    """Prepare or resume the same composition receipt across image review."""
    import json
    p = argparse.ArgumentParser(description=reviewed_then_fit_move_capture.__doc__)
    p.add_argument('--output', required=True)
    p.add_argument('--resume', action='store_true')
    p.add_argument('--fit-options', type=Path, help='JSON arguments for the existing fitter, including hardware and delta')
    p.add_argument('--first-move', type=Path, help='JSON variable arguments for existing reviewed movement')
    p.add_argument('--resume-capture', type=Path)
    p.add_argument('--capture-output', type=Path)
    p.add_argument('--selections', type=Path)
    p.add_argument('--scene-review')
    p.add_argument('--execute', action='store_true')
    args = vars(p.parse_args(sys.argv[2:]))
    for key in ('fit_options', 'first_move'):
        if args[key] is not None:
            args[key] = read(args[key])
    print(json.dumps(reviewed_then_fit_move_capture(**args)))


if __name__ == '__main__' and sys.argv[1:2] == ['sequence']:
    sequence_main()
elif __name__ == '__main__' and sys.argv[1:2] == ['refresh']:
    refresh_main()
elif __name__ == '__main__':
    import json
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root', 'arm', 'camera', 'reviewed-views', 'scene-review', 'output'):
        p.add_argument('--'+key, required=True)
    p.add_argument('--delta-m', type=float, nargs=3, required=True)
    p.add_argument('--motion-phase', choices=['payload', 'approach', 'empty_free'], default='payload')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--duration-s', type=float,
                   help='Forward public movement duration; setup/settling remain additional')
    p.add_argument('--native-path', action='store_true',
                   help='Dispatch fitted flange and axis through existing continuous waypoint API; supply --duration-s')
    p.add_argument('--max-plane-tilt-deg', type=float, default=10.)
    p.add_argument('--max-jaw-error-m', type=float, default=.005)
    p.add_argument('--max-pose-change-rad', type=float, default=.0015)
    p.add_argument('--max-aperture-change', type=float, default=.01)
    p.add_argument('--max-review-age-s', type=float, default=120.)
    p.add_argument('--max-nfev', type=int, default=45)
    p.add_argument('--max-command-adjustment-m', type=float, default=.005)
    p.add_argument('--source-normal', type=float, nargs=3,
                   help='Current visually measured object direction to preserve; default runtime up hypothesis')
    p.add_argument('--target-normal', type=float, nargs=3,
                   help='Desired object direction; omitted preserves the source direction')
    p.add_argument('--find-api-query', dest='query', help='After fit/move/capture, search existing APIs')
    p.add_argument('--find-api-limit', dest='limit', type=int, default=7)
    p.add_argument('--measurement-options', type=read,
                   help='JSON arguments for the imported reviewed-move measurement stage')
    print(json.dumps(fit_move_capture(**vars(p.parse_args()))))
