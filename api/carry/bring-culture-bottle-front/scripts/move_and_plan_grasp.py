"""Plan a translation, execute it, then measure and preview the next grasp.

Created 2026-10-23. Composes the existing three APIs without copying their logic.
Fixed setup belongs in session JSON; results include every stage and image link.
Example: python move_and_plan_grasp.py --session setup.json --points points.json
 --output trial --distance-m .04 --motion-phase empty_free
 --authorization 'Reviewed empty upward move' --execute

Reuse audit2026-10-25: compared api/carry/bring-culture-bottle-front/scripts/
move_and_plan_grasp.py (translation and absolute-landmark composition) and
point-tool-down (public pointing only). This is the existing workspace version
of that shared composition, extended with same-frame relative landmarks and
the existing full-orientation path API; no replacement controller or skill.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def _images(report):
    """Collect original image references without interpreting their contents."""
    found = []
    def visit(value):
        if isinstance(value, dict):
            path = value.get('image', value.get('path'))
            url = value.get('image_url', value.get('url'))
            if isinstance(url, str) and (path or url.endswith(('.png', '.jpg'))):
                item = dict(path=path, url=url)
                if item not in found:
                    found.append(item)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str) and value.endswith(('.png', '.jpg', '.jpeg')):
            item = dict(path=None, url=value) if value.startswith(('http://', 'https://')) else dict(path=value, url=None)
            if not any(item['path'] and item['path'] == x['path'] or item['url'] and item['url'] == x['url'] for x in found):
                found.append(item)
    visit(report)
    return found


def _landmark_apis(config):
    """Load the existing stages lazily, keeping orchestration robot-free."""
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'carry/bottle_to_front'))
    from plan_from_landmark import plan_from_landmark, validate_measurement
    from move_reviewed import move_reviewed
    return plan_from_landmark, move_reviewed, validate_measurement


def _capture_api(config):
    """Reuse capture plus exact-frame triangulation without duplicating either."""
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'see/molmo_er_grasp'))
    from capture_views import capture_and_triangulate
    return capture_and_triangulate


def _tool_measurement_api(config):
    """Reuse the reviewed triangulator on the target's exact saved frames."""
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'cap/cap_rotation'))
    from triangulate_reviewed_point import triangulate_reviewed_point
    return triangulate_reviewed_point


def move_relative_landmarks(config, target, reference, *, output, offset_m,
                            authorization, duration_s, execute):
    """Reuse relative point arithmetic and the full-orientation native path.

    Reuse audit2026-10-25 found capture_plan_and_approach already captures and
    triangulates both object and tool. Its absolute calibrated-tool correction
    is unsuitable when both absolute rays disagree but a relative visual
    correction can be tested. This branch retains those disagreements as
    diagnostics and labels the displacement a hypothesis; it never relabels a
    rejected absolute point as accurate. Fresh post-move images determine the
    next correction. No new motion gate, camera transform or copied controller.
    """
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    sys.path.insert(0, str(work/'carry/bottle_to_front'))
    sys.path.insert(0, str(config['hub_root']))
    from measure_scene import relative_point_delta
    from move_reviewed import move_capture_and_mark_event
    from hub.motion import Arm
    arm = Arm(config['arm'])
    measurement = dict(camera='reviewed_multiview',
        frame_s=max(v['frame_s'] for v in target['views']),
        selections=dict(target=target, reference=reference))
    delta = relative_point_delta(measurement, target='target', references=['reference'],
        up=-arm.down_axis(), target_offset_m=offset_m)
    # Reuse audit2026-10-28: prepare_approach already uses the shared level-closing
    # path. Forward the same optional objective for relative observed landmarks;
    # the existing native adapter reads the current axes and jaw offset.
    level = config.get('level_closing')
    moved = move_capture_and_mark_event(hub_root=config['hub_root'], arm=config['arm'],
        camera=config['camera'], cameras=config.get('cameras'), output=output,
        waypoint_deltas=[delta['delta_m']], preserve_rotation=level is None,
        level_closing=level,
        duration_s=duration_s, motion_phase='approach', execute=execute,
        authorization=authorization)
    return dict(relative_translation=delta, target=target, reference=reference,
        movement=moved,
        interpretation='Observed relative-landmark correction hypothesis; absolute ray disagreement retained. Inspect actual after images before grasping.')


def capture_plan_and_approach(*, session, selections, output, authorization,
                              capture_output=None, lifts=(0.,), tilts=(0., 20., 40.),
                              yaws=(0.,), candidate_index=0, execute=False,
                              max_measurement_age_s=120., ray_tolerance_m=.005,
                              max_frame_age_s=5., max_frame_span_s=.5,
                              max_condition_number=100., tool_selections=None,
                              tool_landmark='jaw_tip', max_tool_correction_m=.06,
                              relative_target_offset_m=None, duration_s=3.):
    """Capture reviewed current landmarks, plan, and optionally approach once.

    Added 2026-10-24. Caller selects the actual object in current images and
    supplies the scene interpretation; ray agreement never proves identity or
    grasp. No closure, automatic retry, visual approval or stored pose replay.
    Physical qualification must be recorded separately from software tests.
    """
    if execute and not authorization.strip():
        raise ValueError('Current scene review required for execution')
    config = json.loads(Path(session).read_text()) if not isinstance(session, dict) else dict(session)
    if relative_target_offset_m is not None and tool_selections is None:
        raise ValueError('Relative landmark mode requires actual tool selections')
    if tool_selections is not None and not config.get('keep_axis', True):
        raise ValueError('Observed tool correction requires unchanged pointing')
    capture = _capture_api(config)
    output = Path(output).resolve()
    capture_output = Path(capture_output).resolve() if capture_output else output/'capture'
    approach_output = output/'approach'
    if output.exists() or capture_output.exists():
        raise FileExistsError('New combined and capture outputs required; never replay a dispatch')
    if (capture_output == output or capture_output in output.parents
            or capture_output == approach_output or capture_output in approach_output.parents
            or approach_output in capture_output.parents):
        raise ValueError('Capture and approach output trees must not overlap')
    output.mkdir(parents=True, exist_ok=False)
    result = dict(kind='capture_plan_and_approach', status='started',
        motion_commanded=False, motion_outcome_unknown=False, stages={}, images=[],
        receipt=str(output/'result.json'))
    started = time.monotonic()

    def save():
        result['elapsed_s'] = time.monotonic()-started
        result['images'] = _images(result['stages'])
        temp = output/'result.json.tmp'
        temp.write_text(json.dumps(result, indent=2)+'\n')
        temp.replace(output/'result.json')

    stage = 'capture_and_triangulate'
    result['stages'][stage] = dict(verdict='running')
    save()
    try:
        captured = capture(hub_root=config['hub_root'], arm=config.get('arm', 'arm1'),
            output=capture_output, selections=selections,
            ray_tolerance_m=ray_tolerance_m, max_frame_age_s=max_frame_age_s,
            max_frame_span_s=max_frame_span_s, max_condition_number=max_condition_number)
        result['stages'][stage] = dict(verdict=captured['status'], report=captured)
        measurement = capture_output/'measurement/report.json'
        usable = captured.get('stages', {}).get('triangulation', {}).get('report', {}).get('usable_candidate')
        if (captured['status'] != 'needs_image_review' or usable is not True) and relative_target_offset_m is None:
            result['status'] = 'measurement_rejected' if captured['status'] == 'needs_image_review' else captured['status']
            return result
        result['handoff'] = dict(measurement=str(measurement))
        tool_options = {}
        if tool_selections is not None:
            stage = 'tool_triangulation'
            result['stages'][stage] = dict(verdict='running')
            save()
            tool_report = _tool_measurement_api(config)(hub_root=config['hub_root'],
                selections=tool_selections, output=capture_output/'tool_measurement',
                capture_report=capture_output/'report.json', ray_tolerance_m=ray_tolerance_m,
                max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
                max_condition_number=max_condition_number)
            result['stages'][stage] = dict(verdict='candidate' if tool_report['usable_candidate'] else 'rejected', report=tool_report)
            if not tool_report['usable_candidate'] and relative_target_offset_m is None:
                result['status'] = 'tool_measurement_rejected'
                return result
            tool_options = dict(tool_measurement=capture_output/'tool_measurement/report.json',
                tool_landmark=tool_landmark, max_tool_correction_m=max_tool_correction_m)
            result['handoff']['tool_measurement'] = str(tool_options['tool_measurement'])
        if relative_target_offset_m is not None:
            stage = 'relative_landmark_movement'
            result['stages'][stage] = dict(verdict='dispatch_pending' if execute else 'preview_pending')
            result['motion_outcome_unknown'] = bool(execute)
            save()
            relative = move_relative_landmarks(config,
                captured['stages']['triangulation']['report'], tool_report,
                output=approach_output, offset_m=relative_target_offset_m,
                authorization=authorization, duration_s=duration_s, execute=execute)
            result['stages'][stage] = dict(verdict=relative['movement']['status'], report=relative)
            lower = relative['movement']['stages'].get('move_capture', {}).get('report', {})
            status = lower.get('status', relative['movement']['status'])
            result.update(status='preview_only' if status == 'planned' else status,
                motion_commanded=lower.get('motion_commanded', False),
                motion_outcome_unknown=relative['movement']['status']=='motion_outcome_unknown')
            return result
        stage = 'approach'
        result['stages'][stage] = dict(verdict='dispatch_pending' if execute else 'preview_pending')
        result['motion_outcome_unknown'] = bool(execute)
        save()
        approached = plan_landmark_and_move(session=config, measurement=measurement,
            output=approach_output, authorization=authorization, motion_phase='approach',
            lifts=lifts, tilts=tilts, yaws=yaws, candidate_index=candidate_index,
            execute=execute, max_measurement_age_s=max_measurement_age_s, **tool_options)
        result['stages'][stage] = dict(verdict=approached['status'], report=approached)
        for key in ('status', 'motion_commanded', 'motion_outcome_unknown'):
            result[key] = approached[key]
    except Exception as exc:
        result['status'] = stage+'_error'
        result['stages'][stage]['error'] = f'{type(exc).__name__}: {exc}'
        lower = approach_output/'result.json' if stage == 'approach' else capture_output/'composition.json'
        if lower.exists():
            try:
                report = json.loads(lower.read_text())
                result['stages'][stage]['report'] = report
                if stage == 'approach':
                    result['motion_commanded'] = report.get('motion_commanded', False)
                    result['motion_outcome_unknown'] = report.get('motion_outcome_unknown', bool(execute))
            except (OSError, ValueError) as receipt_error:
                result['receipt_error'] = str(receipt_error)
    finally:
        save()
    return result


def _movement_verdict(report, execute):
    """Separate dispatch, controller completion and actual goal attainment."""
    if report.get('error'):
        return 'interrupted'
    if not report.get('motion_commanded'):
        if report.get('plan', {}).get('valid') is False or report.get('path', {}).get('ok') is False or report.get('audit', {}).get('ok') is False:
            return 'rejected'
        return 'rejected' if execute else 'preview_only'
    if not report.get('after') or not report.get('hold_completed_s'):
        return 'outcome_unknown'
    if report.get('result', {}).get('within_tolerance') is not True:
        return 'goal_unconfirmed'
    return 'needs_image_review'


def plan_landmark_and_move(*, session, measurement, output, authorization,
                           motion_phase, lifts=(0.,), tilts=(0., 20., 40.),
                           yaws=(0.,), candidate_index=0, execute=False,
                           max_measurement_age_s=120., tool_measurement=None,
                           tool_landmark='jaw_tip', max_tool_correction_m=.06):
    """Plan from a fresh landmark and dispatch one candidate with native guards.

    Measured arm state, aperture and planning checks come from the lower APIs.
    No grasp/placement success is inferred, and interrupted moves never retry.
    """
    if motion_phase not in ('approach', 'payload', 'empty_free'):
        raise ValueError('Unknown motion phase')
    if candidate_index < 0:
        raise ValueError('Nonnegative candidate index required')
    if execute and not authorization.strip():
        raise ValueError('Current scene review required for execution')
    config = json.loads(Path(session).read_text()) if not isinstance(session, dict) else dict(session)
    planner, mover, validate = _landmark_apis(config)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    paths = dict(planning=output/'planning/report.json', movement=output/'movement/report.json')
    result = dict(kind='plan_landmark_and_move', status='started', motion_commanded=False,
                  motion_outcome_unknown=False, images=[], output=str(output),
                  stages={name: dict(verdict='not_run', report_path=str(path))
                          for name, path in paths.items()})
    started_all = time.monotonic()

    def save():
        result['elapsed_s'] = time.monotonic()-started_all
        temp = output/'result.json.tmp'
        temp.write_text(json.dumps(result, indent=2)+'\n')
        temp.replace(output/'result.json')

    def record(stage, report, verdict, started):
        result['stages'][stage].update(report=report, verdict=verdict,
            elapsed_s=time.monotonic()-started, images=_images(report))
        result['images'] = _images(result['stages'])
        save()

    stage, started = 'planning', time.monotonic()
    save()
    try:
        tool_options = {} if tool_measurement is None else dict(tool_measurement=tool_measurement,
            tool_landmark=tool_landmark, max_tool_correction_m=max_tool_correction_m)
        if tool_options and motion_phase != 'approach':
            raise ValueError('Observed empty-tool correction is only for approach')
        planned = planner(hub_root=config['hub_root'], arm=config['arm'],
            measurement=measurement, output=output/'planning', lifts=lifts,
            tilts=tilts, yaws=yaws, keep_axis=config.get('keep_axis', True),
            solver=config.get('solver', 'position_axis'),
            max_measurement_age_s=max_measurement_age_s, **tool_options)
        candidates = planned.get('candidate_paths', [])
        ready = candidate_index < len(candidates)
        record(stage, planned, 'ready' if ready else 'rejected', started)
        if not ready:
            result['status'] = 'candidate_unavailable'
            return result
        candidate = Path(candidates[candidate_index])
        result['handoff'] = dict(candidate=str(candidate), candidate_index=candidate_index)
        # Planning may be slow; never dispatch a landmark that aged out meanwhile.
        validate(planned['measurement'], now_s=time.time(), max_age_s=max_measurement_age_s)
        if tool_options:
            validate(planned['observed_tool_correction']['tool_measurement'],
                now_s=time.time(), max_age_s=max_measurement_age_s)
        stage, started = 'movement', time.monotonic()
        result['stages'][stage]['verdict'] = 'dispatch_pending' if execute else 'preview_pending'
        result['motion_outcome_unknown'] = bool(execute)
        save()
        moved = mover(hub_root=config['hub_root'], arm=config['arm'], camera=config['camera'],
            candidate=candidate, output=output/'movement', authorization=authorization,
            motion_phase=motion_phase, execute=execute)
        result['motion_commanded'] = bool(moved.get('motion_commanded'))
        verdict = _movement_verdict(moved, execute)
        result['motion_outcome_unknown'] = result['motion_commanded'] and not bool(
            moved.get('after') and moved.get('hold_completed_s'))
        record(stage, moved, verdict, started)
        result['status'] = verdict
        return result
    except Exception as exc:
        report = {}
        if paths[stage].exists():
            try:
                report = json.loads(paths[stage].read_text())
            except (ValueError, OSError) as receipt_error:
                result['receipt_error'] = str(receipt_error)
        result['motion_commanded'] |= bool(report.get('motion_commanded'))
        if stage == 'movement' and report:
            result['motion_outcome_unknown'] = bool(report.get('motion_commanded')) and not bool(
                report.get('after') and report.get('hold_completed_s'))
        record(stage, report, 'error', started)
        result['stages'][stage]['error'] = str(exc)
        result['status'] = stage+'_error'
        return result
    finally:
        save()


def move_and_plan_grasp(*, session, points, output, distance_m,
                        authorization, motion_phase, lateral_delta=(0., 0., 0.),
                        yaw_deg=0., toward_down_deg=0., target=None, tilts=(90.,),
                        execute=False):
    """Call lower APIs once in order; stop on rejection or interrupted motion."""
    config = json.loads(Path(session).read_text()) if not isinstance(session, dict) else dict(session)
    work = Path(config.get('workspace_root', Path(__file__).resolve().parents[3]))
    for relative in ('cap/cap_rotation', 'carry/bottle_to_front'):
        sys.path.insert(0, str(work / relative))
    from plan_vertical_translation import plan_vertical_translation
    from move_reviewed import move_reviewed
    from measure_and_plan_grasp import measure_and_plan_grasp

    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    paths = dict(translation=output/'translation.json', movement=output/'movement/report.json',
                 grasp=output/'grasp/result.json')
    result = dict(kind='move_and_plan_grasp', status='started', motion_commanded=False,
                  stages={name: dict(verdict='not_run', report_path=str(path))
                          for name, path in paths.items()}, images=[], output=str(output))
    started_all = time.monotonic()
    def save():
        result['elapsed_s'] = time.monotonic() - started_all
        (output/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    def record(stage, report, verdict, started):
        images = _images(report)
        result['stages'][stage].update(verdict=verdict, report=report, images=images,
                                      elapsed_s=time.monotonic()-started)
        for item in images:
            if item not in result['images']:
                result['images'].append(item)
        save()

    stage = 'translation'
    started = time.monotonic()
    save()
    try:
        planned = plan_vertical_translation(hub_root=config['hub_root'], arm=config['arm'],
            solver=config.get('solver', 'position_axis'), distance_m=distance_m,
            lateral_delta=lateral_delta, yaw_deg=yaw_deg, toward_down_deg=toward_down_deg,
            output=paths['translation'])
        valid = planned['plan']['valid']
        record(stage, planned, 'ready' if valid else 'rejected', started)
        if not valid:
            result['status'] = 'translation_rejected'
            return result

        stage = 'movement'
        started = time.monotonic()
        moved = move_reviewed(hub_root=config['hub_root'], arm=config['arm'],
            camera=config['camera'], candidate=paths['translation'], output=output/'movement',
            authorization=authorization, motion_phase=motion_phase, execute=execute)
        result['motion_commanded'] = bool(moved.get('motion_commanded'))
        if moved.get('error'):
            verdict = 'interrupted'
        elif not moved.get('motion_commanded'):
            verdict = 'not_executed'
        else:
            verdict = 'completed'
        record(stage, moved, verdict, started)
        result['stages'][stage]['goal_reached'] = moved.get('result', {}).get('within_tolerance')
        # A completed single-pass command can underreach. The next stage measures
        # that actual scene; it does not assume the requested pose was attained.
        if verdict != 'completed':
            result['status'] = 'preview_only' if not execute else 'movement_'+verdict
            return result

        stage = 'grasp'
        started = time.monotonic()
        grasp = measure_and_plan_grasp(session=config, points=points, output=output/'grasp',
            target=target, lifts=config.get('grasp_lifts', [0.]),
            yaws=config.get('grasp_yaws', [0.]), tilts=tilts)
        record(stage, grasp, grasp['status'], started)
        result['status'] = grasp['status']
        result['handoff'] = dict(candidate=str(paths['translation']),
            next_candidates=grasp.get('stages', {}).get('planning', {}).get('candidate_paths', []),
            limitation='New candidates need image review; this command does not close or grasp.')
        return result
    except Exception as exc:
        # Lower adapters may have saved actual movement before raising on capture.
        # Keep that evidence; never silently repeat a possibly dispatched move.
        report = json.loads(paths[stage].read_text()) if paths[stage].exists() else {}
        result['motion_commanded'] |= bool(report.get('motion_commanded'))
        record(stage, report, 'error', started)
        result['stages'][stage]['error'] = str(exc)
        result['status'] = stage+'_error'
        return result
    finally:
        save()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('session', 'output'):
        p.add_argument('--'+key, required=True, type=Path)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--points', type=Path)
    source.add_argument('--measurement', type=Path)
    source.add_argument('--selections', type=Path, help='Capture, triangulate and plan/approach in one call')
    p.add_argument('--capture-output', type=Path, help='Optional separate capture directory; default OUTPUT/capture')
    p.add_argument('--tool-selections', type=Path, help='Actual tool landmark in the same images; requires --selections and keep_axis')
    p.add_argument('--tool-landmark', choices=['jaw_tip', 'jaw_point'], default='jaw_tip')
    p.add_argument('--max-tool-correction-m', type=float, default=.06)
    p.add_argument('--relative-target-offset-m', type=float,
                   help='Use observed target-minus-tool translation with this vertical offset, preserving full measured orientation; ray residuals remain diagnostics')
    p.add_argument('--duration-s', type=float, default=3.)
    p.add_argument('--ray-tolerance-m', type=float, default=.005)
    p.add_argument('--max-frame-age-s', type=float, default=5.)
    p.add_argument('--max-frame-span-s', type=float, default=.5)
    p.add_argument('--max-condition-number', type=float, default=100.)
    p.add_argument('--distance-m', type=float)
    p.add_argument('--lateral-delta', type=float, nargs=3, default=[0., 0., 0.])
    p.add_argument('--yaw-deg', type=float, default=0.)
    p.add_argument('--toward-down-deg', type=float, default=0.)
    p.add_argument('--motion-phase', choices=['approach', 'payload', 'empty_free'])
    p.add_argument('--authorization', required=True)
    p.add_argument('--target', type=Path)
    p.add_argument('--tilts', type=float, nargs='+')
    p.add_argument('--lifts', type=float, nargs='+', default=[0.])
    p.add_argument('--yaws', type=float, nargs='+', default=[0.])
    p.add_argument('--candidate-index', type=int, default=0)
    p.add_argument('--max-measurement-age-s', type=float, default=120.)
    p.add_argument('--execute', action='store_true')
    args = vars(p.parse_args())
    if args['selections'] is not None:
        if (args['motion_phase'] not in (None, 'approach') or args['distance_m'] is not None
                or args['target'] is not None or args['yaw_deg'] or args['toward_down_deg']
                or any(args['lateral_delta'])):
            p.error('--selections composes an approach; translation-only options do not apply')
        for key in ('points', 'measurement', 'motion_phase', 'distance_m', 'target',
                    'yaw_deg', 'toward_down_deg', 'lateral_delta'):
            args.pop(key)
        args['tilts'] = args['tilts'] if args['tilts'] is not None else [0., 20., 40.]
        result = capture_plan_and_approach(**args)
        print(json.dumps(result, indent=2))
        if result['status'] not in ('preview_only', 'needs_image_review'):
            raise SystemExit(1)
        return
    if args['capture_output'] is not None:
        p.error('--capture-output requires --selections')
    if args['tool_selections'] is not None:
        p.error('--tool-selections requires --selections')
    for key in ('selections', 'capture_output', 'ray_tolerance_m', 'max_frame_age_s',
                'max_frame_span_s', 'max_condition_number', 'tool_selections',
                'tool_landmark', 'max_tool_correction_m', 'relative_target_offset_m', 'duration_s'):
        args.pop(key)
    if args['motion_phase'] is None:
        p.error('--points/--measurement requires --motion-phase')
    if args['measurement'] is not None:
        if args['distance_m'] is not None or args['target'] is not None or args['yaw_deg'] or args['toward_down_deg'] or any(args['lateral_delta']):
            p.error('Translation-only options cannot be used with --measurement')
        for key in ('points', 'distance_m', 'target', 'yaw_deg', 'toward_down_deg', 'lateral_delta'):
            args.pop(key)
        args['tilts'] = args['tilts'] if args['tilts'] is not None else [0., 20., 40.]
        result = plan_landmark_and_move(**args)
    else:
        if args['distance_m'] is None:
            p.error('--points requires --distance-m')
        for key in ('measurement', 'lifts', 'yaws', 'candidate_index', 'max_measurement_age_s'):
            args.pop(key)
        args['tilts'] = args['tilts'] if args['tilts'] is not None else [90.]
        result = move_and_plan_grasp(**args)
    print(json.dumps(result, indent=2))
    if result['status'] not in ('candidates_ready', 'preview_only', 'needs_image_review'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
