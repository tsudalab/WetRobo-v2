"""Plan and execute one reviewed vertical/pointing move, with one evidence result.

Created 2026-10-22. Reuses public planners, native guards and all-camera capture.
An optional session stores common policy; every call still needs an actual scene
review. No automatic retries, image approval, stored poses or raw joint commands.

Reuse audit 2026-10-24: find_api(calls=['measure_scene',
'reviewed_vertical_move']) found TopGrasp and bring-culture-bottle-front.
TopGrasp composes these for an empty-hand grasp; this existing adapter also
carries an already held payload. Its optional measurement stage imports the
same measure_scene API, which uses hub.vision; no measurement logic is copied.

Reuse audit 2026-10-24 (capture_views -> move_reviewed): find_api returned this
adapter, grasp_from_above and reach_reference. Extend this adapter's existing
capture-before-move order with Cartesian waypoint deltas; the other two encode
grasp or fixture-specific workflows. Import capture_and_find_api and
move_capture_and_mark_event, preserving their complete receipts and event-only
resume. No camera, planner, controller or event implementation is copied.
The follow-up find_api search for event review -> next movement found this
skill and grasp/fixture workflows; optional previous_event resumes the existing
event API before this adapter's next attempt, without replaying the old move.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import math
from pathlib import Path
import sys
import time


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def validate(options):
    if options.get('waypoint_deltas') is not None:
        for key in ('hub_root', 'arm', 'camera', 'motion_phase', 'scene_review', 'duration_s'):
            if options.get(key) is None:
                raise ValueError('Required current option: ' + key)
        if options.get('distance_m') is not None:
            raise ValueError('Choose waypoint_deltas or distance_m')
        if options.get('find_api_before_query') is not None:
            _validate_search(options['find_api_before_query'], options.get('find_api_limit', 7))
        if bool(options.get('previous_event_output')) != bool(options.get('previous_event_review')):
            raise ValueError('previous_event_output and previous_event_review belong together')
        return
    for key in ('hub_root', 'arm', 'camera', 'motion_phase', 'distance_m', 'scene_review'):
        if options.get(key) is None:
            raise ValueError('Required current option: ' + key)
    distance, angle = options['distance_m'], options['toward_down_deg']
    yaw = options['yaw_deg']
    if not all(math.isfinite(v) for v in [distance, angle, yaw, options['planning_margin_m'], *options['lateral_delta']]):
        raise ValueError('Finite motion parameters required')
    if abs(yaw) > 20:
        raise ValueError('Reviewed pointing-yaw trial bounded to20degrees about vertical')
    translation = .01 <= abs(distance) <= .08
    lateral_length = math.sqrt(sum(v*v for v in options['lateral_delta']))
    # A substantial oblique move may have a vertical component below 10 mm;
    # the total requested translation still clears the static-friction floor.
    oblique_translation = (abs(distance) <= .08 and 0 < lateral_length <= .08
                           and math.hypot(distance, lateral_length) >= .01)
    pointing_only = (distance == 0 and (2 <= abs(angle) <= 5 or (angle == 0 and 0 < abs(yaw) <= 20))
                     and all(v == 0 for v in options['lateral_delta']))
    if not options['scene_review'].strip() or not (translation or oblique_translation or pointing_only):
        raise ValueError('Reviewed10--80mm translation or fixed-jaw2--5degree correction required')
    if options['motion_phase'] not in ('approach', 'payload', 'empty_free'):
        raise ValueError('Explicit approach, payload or empty_free phase required')
    if bool(options.get('measurement_camera')) != bool(options.get('measurement_points')):
        raise ValueError('measurement_camera and measurement_points belong together')


def _motion_apis():
    """Reuse importable stage APIs, avoiding a Python startup for every stage."""
    experiments = Path(__file__).resolve().parents[1]
    for folder in ('molmo_er_grasp', 'bottle_to_front', 'cap_rotation'):
        sys.path.insert(0, str(experiments/folder))
    from capture_views import capture_views
    from plan_vertical_translation import plan_vertical_translation
    from move_reviewed import move_reviewed
    return dict(capture_before=capture_views, plan=plan_vertical_translation, move=move_reviewed)


def _measurement_api():
    """Import the existing named-point measurement without a subprocess."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'bottle_to_front'))
    from measure_scene import measure_scene
    return measure_scene


def _measurement_options(options, output):
    """Select this call's observation inputs; never turn depth into approval."""
    return dict(camera=options['measurement_camera'], points=options['measurement_points'],
                output=options.get('measurement_output') or output/'measurement',
                target_frame=options.get('measurement_target_frame', 'robot'),
                table_point=options.get('measurement_table_point'),
                window_px=options.get('measurement_window_px', 2))


def _path_stage_apis():
    """Load existing search/capture and movement/event compositions."""
    experiments = Path(__file__).resolve().parents[1]
    for folder in ('molmo_er_grasp', 'bottle_to_front'):
        sys.path.insert(0, str(experiments/folder))
    from capture_views import capture_views, capture_and_find_api
    from move_reviewed import move_capture_and_mark_event
    return capture_views, capture_and_find_api, move_capture_and_mark_event


def _capture_path_start(options, output, apis):
    """Search if requested, then measure current arm, grasp aperture and views."""
    capture, search_capture, _ = apis
    kwargs = dict(hub_root=options['hub_root'], arm=options['arm'],
                  cameras=options.get('cameras'), output=output/'before')
    query = options.get('find_api_before_query')
    if query is None:
        before = capture(**kwargs)
        return dict(status='returned', report=before), before
    searched = search_capture(**kwargs, query=query,
        limit=options.get('find_api_limit', 7), search_first=True)
    return searched, searched['stages']['capture'].get('report')


def _run_waypoint_path(options):
    """Compose fresh capture and current-relative movement; never infer success."""
    output = Path(options['output'])
    output.mkdir(parents=True, exist_ok=False)
    receipt = output/'report.json'
    started = time.monotonic()
    result = dict(kind='reviewed_vertical_move', mode='waypoint_path',
        receipt=str(receipt), status='capturing', motion_commanded=False,
        review=options['scene_review'], stages={})
    save(receipt, result)
    dispatched = False
    try:
        apis = _path_stage_apis()
        if options.get('previous_event_output') is not None:
            tick = time.monotonic()
            prior = apis[2](hub_root=options['hub_root'],
                output=options['previous_event_output'], resume=True,
                review=options['previous_event_review'])
            result['stages']['previous_event'] = dict(report=prior,
                elapsed_s=time.monotonic()-tick)
            save(receipt, result)
        tick = time.monotonic()
        capture_stage, before = _capture_path_start(options, output, apis)
        result['stages']['capture_before'] = dict(result=capture_stage,
            elapsed_s=time.monotonic()-tick)
        if before is None:
            result['status'] = 'capture_error'
            return result
        result.update(snapshot=before.get('snapshot'), snapshot_stage='before')
        save(receipt, result)
        kwargs = {key: options[key] for key in ('hub_root', 'arm', 'camera',
            'waypoint_deltas', 'duration_s', 'motion_phase', 'execute')}
        kwargs.update(output=output/'move', authorization=options['scene_review'],
                      cameras=options.get('cameras'), tool_axis=options.get('tool_axis'))
        if options.get('event_reviewer') is not None:
            kwargs['reviewer'] = options['event_reviewer']
        result['status'] = 'motion_inflight' if options['execute'] else 'planning'
        save(receipt, result)
        dispatched = bool(options['execute'])
        composed = apis[2](**kwargs)
        result['stages']['move_capture_event'] = composed
        moved = composed['stages'].get('move_capture', {}).get('report', {})
        result['move'] = moved
        result['motion_commanded'] = moved.get('motion_commanded', False)
        result['status'] = moved.get('status', composed['status'])
        result['event_status'] = composed['status']
        result['event_receipt'] = str((output/'move/report.json').resolve())
        result['stages'].update(moved.get('stages', {}))
        after = moved.get('stages', {}).get('capture', {}).get('report', {})
        if after.get('snapshot'):
            result.update(snapshot=after['snapshot'], snapshot_stage='after')
        result['motion_outcome_unknown'] = (
            composed['status'] == 'motion_outcome_unknown' or
            (dispatched and not (moved.get('motion_commanded') is False or
                (moved.get('after') and moved.get('hold_completed_s')))))
    except BaseException as exc:
        result.update(status='adapter_error', error=f'{type(exc).__name__}: {exc}',
                      motion_outcome_unknown=dispatched)
        if not isinstance(exc, Exception):
            raise
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    return result


def run(options):
    """Return every plan/path/motion verdict and its existing image links once."""
    a = argparse.Namespace(**options)
    validate(options)
    if options.get('waypoint_deltas') is not None:
        return _run_waypoint_path(options)
    output = Path(a.output)
    output.mkdir(parents=True, exist_ok=False)
    result = dict(review=a.scene_review, motion_commanded=False, stages={}, receipt=str(output/'report.json'),
                  requested_duration_s=options.get('duration_s'))
    started = time.monotonic()

    def call(stage, function, **kwargs):
        tick = time.monotonic()
        result['stages'][stage] = dict(status='running', adapter='imported_api')
        save(output/'report.json', result)
        try:
            value = function(hub_root=a.hub_root, **kwargs)
            result['stages'][stage].update(status='returned')
            return value
        except BaseException as exc:
            result['stages'][stage].update(status='error', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            result['stages'][stage]['elapsed_s'] = time.monotonic() - tick

    try:
        apis = _motion_apis()
        if options.get('measurement_points') is not None:
            measurement = call('measurement', _measurement_api(),
                               **_measurement_options(options, output))
            result['stages']['measurement']['result'] = measurement
            save(output/'report.json', result)
        call('capture_before', apis['capture_before'], arm=a.arm, output=output/'before')
        before = read(output/'before/report.json')
        result.update(before=str(output/'before/report.json'), snapshot=before.get('snapshot'), snapshot_stage='before')
        call('plan', apis['plan'], arm=a.arm, solver='position_axis', distance_m=a.distance_m,
             lateral_delta=a.lateral_delta, toward_down_deg=a.toward_down_deg,
             yaw_deg=a.yaw_deg, duration_s=options.get('duration_s'), output=output/'plan.json')
        plan = read(output/'plan.json')
        result['plan'] = plan
        result['stages']['plan'].update(valid=plan['plan']['valid'], reasons=plan['plan']['reasons'],
                                       residuals=plan['plan'].get('residuals'))
        if not plan['plan']['valid']:
            result['status'] = 'no_valid_plan'
        else:
            result['dispatch_intent'] = bool(a.execute)
            call('move', apis['move'], arm=a.arm, camera=a.camera, candidate=output/'plan.json',
                 output=output/'move', motion_phase=a.motion_phase,
                 planning_margin_m=a.planning_margin_m, authorization=a.scene_review,
                 contact_label=a.contact_label, execute=a.execute,
                 duration_s=options.get('duration_s'))
    except Exception as exc:
        result.update(status='adapter_error', error=str(exc))
    finally:
        receipt = output/'move/report.json'
        if receipt.exists():
            move = read(receipt)
            result['move'] = move
            result['motion_commanded'] = move.get('motion_commanded', False)
            result['stages']['path'] = dict(native=move.get('path'), articulated=move.get('audit'))
            result['stages']['motion'] = dict(attempted=result['motion_commanded'], error=move.get('error'),
                                             measured=move.get('result'), after=move.get('after'))
            capture = move.get('multiview', {})
            result['stages']['capture_after'] = capture
            result['snapshot'] = capture.get('snapshot') or result.get('snapshot')
            if capture.get('snapshot'):
                result['snapshot_stage'] = 'after'
            if result.get('status') != 'adapter_error':
                result['status'] = ('motion_interrupted' if move.get('error') else
                    'goal_unconfirmed' if result['motion_commanded'] and move.get('result', {}).get('within_tolerance') is not True else
                    'needs_image_review' if result['motion_commanded'] else
                    'planned' if move.get('path', {}).get('ok') and move.get('audit', {}).get('ok') else 'path_refused')
        if result.get('dispatch_intent'):
            move = result.get('move', {})
            complete = bool(move.get('after') and move.get('hold_completed_s'))
            result['motion_outcome_unknown'] = not (complete or move.get('motion_commanded') is False)
        result['elapsed_s'] = time.monotonic() - started
        save(output/'report.json', result)
    return result


@contextmanager
def locked(session):
    with Path(str(session) + '.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def reviewed_vertical_move(session=None, **changes):
    """Use saved common policy plus this call's distance, pointing and actual review."""
    defaults = dict(planning_margin_m=.02, toward_down_deg=0., yaw_deg=0., lateral_delta=[0., 0., 0.], contact_label=[], execute=False)
    def prepare(config):
        options = dict(defaults, **config)
        options.update({k: v for k, v in changes.items() if v is not None})
        # Reviews and distances are never inherited from session configuration.
        options['scene_review'] = changes.get('scene_review')
        options['distance_m'] = changes.get('distance_m')
        # A route and its pointing request belong only to the current call.
        for key in ('waypoint_deltas', 'tool_axis', 'find_api_before_query',
                    'previous_event_output', 'previous_event_review', 'event_reviewer'):
            options.pop(key, None)
            if changes.get(key) is not None:
                options[key] = changes[key]
        # Pixel selections and surface identity belong to this call, not a session.
        for key in ('measurement_camera', 'measurement_points', 'measurement_output',
                    'measurement_target_frame', 'measurement_table_point', 'measurement_window_px'):
            options.pop(key, None)
            if changes.get(key) is not None:
                options[key] = changes[key]
        options.setdefault('output', str(Path(session).parent/f'move-{time.time_ns()}') if session else None)
        if not options['output']:
            raise ValueError('Output required without a session')
        validate(options)
        if Path(options['output']).exists():
            raise FileExistsError(options['output'])
        return options
    if session is None:
        return run(prepare({}))
    session = Path(session)
    with locked(session):
        data = read(session)
        if data.get('inflight'):
            raise RuntimeError('Previous dispatch unresolved; inspect receipt and hardware before recovery')
        options = prepare(data['config'])
        data['inflight'] = dict(output=str(options['output']), started_s=time.time())
        save(session, data)
        result = run(options)
        data['last_result'] = result
        if not result.get('motion_outcome_unknown'):
            data.pop('inflight', None)
        save(session, data)
        return result


def _catalog_search(hub_root):
    """Import the same read-only implementation used by the MCP find_api tool."""
    if hub_root:
        root = str(Path(hub_root).resolve())
        if root not in sys.path:
            sys.path.insert(0, root)
    from hub.apis import search
    return search


def _validate_search(query, limit):
    if not isinstance(query, str) or not query.strip():
        raise ValueError('A nonempty current find_api query is required')
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError('find_api limit must be a positive integer')


def _append_search(result, receipt, *, query, limit, hub_root):
    """Persist each read-only search attempt without changing the motion verdict."""
    history = result.setdefault('search_history', [])
    if not history and result['stages'].get('find_api'):
        history.append(result['stages']['find_api'])
    stage = dict(status='running', query=query, limit=limit, started_s=time.time())
    history.append(stage)
    result['stages']['find_api'] = stage
    save(receipt, result)
    tick = time.monotonic()
    try:
        stage.update(result=_catalog_search(hub_root)(query=query, limit=limit), status='returned')
    except Exception as exc:
        stage.update(status='error', error=f'{type(exc).__name__}: {exc}')
    finally:
        stage['elapsed_s'] = time.monotonic() - tick
        save(receipt, result)
    return result


def append_api_search(result, *, query, limit=7, hub_root=None):
    """Append catalog discovery to a caller-owned result without changing verdicts.

    The caller supplies its complete current result and durable receipt. Search
    is read-only; suggestions never dispatch actions or certify earlier stages.
    """
    _validate_search(query, limit)
    receipt = Path(result['receipt']).resolve()
    with locked(receipt):
        return _append_search(result, receipt, query=query, limit=limit, hub_root=hub_root)


def find_api_for_reviewed_move(receipt, *, query, limit=7, hub_root=None):
    """Append discovery after image review to an existing composition; never move.

    Historical images remain historical. Search completion cannot certify their
    freshness, settle an unknown dispatch or change the motion's original status.
    """
    _validate_search(query, limit)
    receipt = Path(receipt).resolve(strict=True)
    with locked(receipt):
        result = read(receipt)
        move = result.get('stages', {}).get('move', {})
        if (not isinstance(move, dict) or not move.get('receipt')
                or 'motion_commanded' not in move or 'status' not in move
                or result.get('status') != move['status']):
            raise ValueError('An existing reviewed move/search composition receipt is required')
        return _append_search(result, receipt, query=query, limit=limit,
                              hub_root=hub_root or result.get('hub_root'))


def reviewed_move_and_find_api(session=None, *, query, limit=7, **changes):
    """Run one reviewed move, then find APIs; persist both without retrying motion.

    Uses current-state measurement and guards in reviewed_vertical_move. Search
    results are suggestions, never dispatched. A returned move still requires
    visual review, even if the catalog search succeeds. Last validated: offline
    tests; physical validation must be recorded separately.
    """
    _validate_search(query, limit)
    config = read(session)['config'] if session else {}
    hub_root = changes.get('hub_root') or config.get('hub_root')
    _catalog_search(hub_root)  # Fail before dispatch if the dependency is absent.
    started = time.monotonic()
    move = reviewed_vertical_move(session, **changes)
    receipt = Path(move['receipt']).with_name('composition.json')
    result = dict(status=move['status'], motion_commanded=move['motion_commanded'],
                  motion_outcome_unknown=move.get('motion_outcome_unknown', False),
                  receipt=str(receipt), hub_root=str(hub_root) if hub_root else None,
                  arm=changes.get('arm') or config.get('arm'),
                  stages=dict(move=move))
    with locked(receipt):
        try:
            _append_search(result, receipt, query=query, limit=limit, hub_root=hub_root)
        finally:
            result['elapsed_s'] = time.monotonic() - started
            save(receipt, result)
    return result


def _capture_api(selections):
    """Reuse the existing current-view and same-frame triangulation APIs."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from capture_views import capture_views, capture_and_triangulate
    return capture_views if selections is None else capture_and_triangulate


def _validate_capture(output, selections):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError('New capture output required')
    if selections is not None and len(read(selections).get('cameras', {})) < 2:
        raise ValueError('At least two reviewed camera selections required')
    return output


def _capture_limits(**limits):
    """Reject invalid measurement limits before any movement is dispatched."""
    if any(isinstance(value, bool) or not math.isfinite(value) or value <= 0
           for value in limits.values()):
        raise ValueError('Capture measurement limits must be finite and positive')
    return limits


def capture_for_reviewed_move(receipt, *, output, hub_root=None, arm=None,
                              selections=None, ray_tolerance_m=.005,
                              max_frame_age_s=5., max_frame_span_s=.5,
                              max_condition_number=100.):
    """Append fresh measured state/images without replaying or certifying motion.

    Accept a reviewed_vertical_move report or its composition. Every refresh is
    historical evidence of its own capture time, not approval of a prior move.
    """
    output = _validate_capture(output, selections)
    limits = _capture_limits(ray_tolerance_m=ray_tolerance_m,
        max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
        max_condition_number=max_condition_number)
    source = Path(receipt).resolve(strict=True)
    receipt = source.with_name('composition.json') if source.name == 'report.json' else source
    with locked(receipt):
        result = read(receipt) if receipt.exists() else None
        if result is None:
            move = read(source)
            if 'status' not in move or 'receipt' not in move or 'motion_commanded' not in move:
                raise ValueError('Reviewed vertical move receipt required')
            result = dict(status=move['status'], motion_commanded=move['motion_commanded'],
                motion_outcome_unknown=move.get('motion_outcome_unknown', False),
                receipt=str(receipt), stages=dict(move=move))
        move = result.get('stages', {}).get('move', {})
        if not move.get('receipt') or 'motion_commanded' not in move or result.get('status') != move.get('status'):
            raise ValueError('Reviewed vertical move composition required')
        if source != receipt and read(source) != move:
            raise ValueError('Composition belongs to a different motion report')
        bound_arm = result.get('arm') or move.get('move', {}).get('after', {}).get('arm')
        if arm is not None and bound_arm is not None and arm != bound_arm:
            raise ValueError('Capture arm differs from motion arm')
        arm = arm or bound_arm
        hub_root = hub_root or result.get('hub_root')
        if not arm or not hub_root:
            raise ValueError('Explicit arm and hub_root required for this historical receipt')
        result['arm'] = arm
        result['hub_root'] = str(hub_root)
        stage = dict(status='running', output=str(output), started_s=time.time(),
                     relation='current observation; does not confirm prior motion or attachment')
        result.setdefault('capture_history', []).append(stage)
        result['stages']['capture_refresh'] = stage
        save(receipt, result)
        tick = time.monotonic()
        try:
            options = dict(hub_root=hub_root, output=output, arm=arm)
            if selections is not None:
                options.update(selections=selections, **limits)
            captured = _capture_api(selections)(**options)
            status = (captured['status'] if selections is not None else
                      'needs_image_review' if captured.get('stationary') else 'capture_unstable')
            stage.update(status=status, report=captured)
        except Exception as exc:
            stage.update(status='error', error=f'{type(exc).__name__}: {exc}')
            partial = output/'report.json'
            if partial.is_file():
                stage['partial_receipt'] = str(partial)
        finally:
            stage['elapsed_s'] = time.monotonic()-tick
            save(receipt, result)
        return result


def find_api_then_capture_for_reviewed_move(receipt, *, query, output, limit=7,
                                           hub_root=None, arm=None, selections=None,
                                           ray_tolerance_m=.005, max_frame_age_s=5.,
                                           max_frame_span_s=.5, max_condition_number=100.):
    """Search then refresh current evidence on a move composition; never move.

    Reuses both existing stage APIs and their durable histories. A catalog error
    remains visible while fresh capture is still attempted. Search suggestions
    are never executed, and the historical movement verdict remains unchanged.
    Last validated: robot-free tests; live evidence belongs in MOVE_AND_CAPTURE.md.
    """
    _validate_search(query, limit)
    output = _validate_capture(output, selections)
    limits = _capture_limits(ray_tolerance_m=ray_tolerance_m,
        max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
        max_condition_number=max_condition_number)
    find_api_for_reviewed_move(receipt, query=query, limit=limit, hub_root=hub_root)
    return capture_for_reviewed_move(receipt, output=output,
        hub_root=hub_root, arm=arm, selections=selections, **limits)


def reviewed_move_and_capture(session=None, *, capture_output, selections=None,
                              query=None, limit=7, ray_tolerance_m=.005,
                              max_frame_age_s=5., max_frame_span_s=.5,
                              max_condition_number=100., **changes):
    """Compose the existing reviewed move and fresh capture, without copied logic."""
    capture_output = _validate_capture(capture_output, selections)
    limits = _capture_limits(ray_tolerance_m=ray_tolerance_m,
        max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
        max_condition_number=max_condition_number)
    config = read(session)['config'] if session else {}
    configured_output = changes.get('output') or config.get('output')
    if configured_output is not None:
        move_output = Path(configured_output).resolve()
        if capture_output == move_output or capture_output in move_output.parents:
            raise ValueError('Capture output must not contain motion output')
    _capture_api(selections)  # Fail before dispatch if the capture dependency is absent.
    hub_root = changes.get('hub_root') or config.get('hub_root')
    arm = changes.get('arm') or config.get('arm')
    result = (reviewed_move_and_find_api(session, query=query, limit=limit, **changes)
              if query is not None else reviewed_vertical_move(session, **changes))
    return capture_for_reviewed_move(result['receipt'], output=capture_output,
        hub_root=hub_root, arm=arm, selections=selections, **limits)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session', type=Path)
    for key in ('hub-root', 'output'):
        p.add_argument('--'+key, type=Path)
    for key in ('arm', 'camera'):
        p.add_argument('--'+key)
    p.add_argument('--distance-m', type=float)
    p.add_argument('--waypoint-deltas', type=Path,
                   help='JSON deltas relative to the measured current flange; uses public move_path')
    p.add_argument('--tool-axis', type=float, nargs=3)
    p.add_argument('--previous-event-output', type=Path,
                   help='Resume only the preceding event review, then make this new attempt')
    p.add_argument('--previous-event-review', type=Path,
                   help='Actual review JSON bound to the preceding returned images')
    p.add_argument('--cameras', nargs='+')
    p.add_argument('--search-first', action='store_true', default=None,
                   help='With waypoint-deltas, search then capture before movement')
    p.add_argument('--duration-s', type=float,
                   help='Existing public motion duration, not total attempt time')
    p.add_argument('--scene-review', '--authorization', dest='scene_review')
    p.add_argument('--motion-phase', choices=['approach', 'payload', 'empty_free'])
    p.add_argument('--planning-margin-m', type=float)
    p.add_argument('--toward-down-deg', type=float)
    p.add_argument('--yaw-deg', type=float)
    p.add_argument('--lateral-delta', type=float, nargs=3)
    p.add_argument('--contact-label', action='append')
    p.add_argument('--execute', action='store_true', default=None)
    p.add_argument('--plan-only', '--dry-run', dest='plan_only', action='store_true')
    p.add_argument('--measurement-camera', help='Fresh named-point measurement before the move')
    p.add_argument('--measurement-points', type=Path, help='Current normalized RGB selections JSON')
    p.add_argument('--measurement-output', type=Path, help='Default: OUTPUT/measurement')
    p.add_argument('--measurement-target-frame', choices=['camera', 'robot'])
    p.add_argument('--measurement-table-point', type=float, nargs=2)
    p.add_argument('--measurement-window-px', type=int)
    p.add_argument('--find-api-query', help='After the move, search existing APIs and return one composition receipt')
    p.add_argument('--find-api-limit', type=int, default=7)
    p.add_argument('--resume-find-api', type=Path,
                   help='Append a search to an existing composition receipt without robot access')
    p.add_argument('--resume-capture', type=Path,
                   help='Append fresh capture to an existing move receipt without replaying motion')
    p.add_argument('--capture-output', type=Path)
    p.add_argument('--capture-selections', type=Path)
    args = vars(p.parse_args())
    receipt = args.pop('resume_find_api')
    capture_receipt = args.pop('resume_capture')
    capture_output = args.pop('capture_output')
    selections = args.pop('capture_selections')
    if selections is not None and capture_output is None:
        p.error('capture-selections requires capture-output')
    if capture_receipt is not None:
        if receipt is not None or capture_output is None:
            p.error('resume-capture requires capture-output and excludes resume-find-api')
        allowed = {'hub_root', 'arm', 'find_api_query', 'find_api_limit'}
        if any(value is not None and value is not False for key, value in args.items() if key not in allowed):
            p.error('resume-capture excludes motion options')
        options = dict(output=capture_output, selections=selections,
                       hub_root=args['hub_root'], arm=args['arm'])
        if args['find_api_query'] is not None:
            result = find_api_then_capture_for_reviewed_move(capture_receipt,
                query=args['find_api_query'], limit=args['find_api_limit'], **options)
        else:
            result = capture_for_reviewed_move(capture_receipt, **options)
        print(json.dumps(result))
        return
    if receipt is not None:
        allowed = {'hub_root', 'find_api_query', 'find_api_limit'}
        if capture_output is not None:
            allowed.add('arm')
        if any(value is not None and value is not False for key, value in args.items() if key not in allowed):
            p.error('resume-find-api accepts only hub-root, find-api-query and find-api-limit')
        try:
            if capture_output is not None:
                result = find_api_then_capture_for_reviewed_move(receipt,
                    query=args['find_api_query'], limit=args['find_api_limit'],
                    output=capture_output, selections=selections,
                    hub_root=args['hub_root'], arm=args['arm'])
            else:
                result = find_api_for_reviewed_move(receipt, query=args['find_api_query'],
                    limit=args['find_api_limit'], hub_root=args['hub_root'])
        except ValueError as exc:
            p.error(str(exc))
        print(json.dumps(result))
        return
    if (args['distance_m'] is None and args['waypoint_deltas'] is None) or args['scene_review'] is None:
        p.error('A new move requires distance-m or waypoint-deltas, and scene-review')
    if args['waypoint_deltas'] is not None:
        args['waypoint_deltas'] = read(args['waypoint_deltas'])
    if args['previous_event_review'] is not None:
        args['previous_event_review'] = read(args['previous_event_review'])
    session = args.pop('session')
    if args.pop('plan_only'):
        if args['execute']:
            p.error('Choose execute or plan-only')
        args['execute'] = False
    query = args.pop('find_api_query')
    limit = args.pop('find_api_limit')
    if args.pop('search_first'):
        if args.get('waypoint_deltas') is None or query is None:
            p.error('search-first requires waypoint-deltas and find-api-query')
        args.update(find_api_before_query=query, find_api_limit=limit)
        query = None
    if capture_output is not None:
        result = reviewed_move_and_capture(session, capture_output=capture_output,
            selections=selections, query=query, limit=limit, **args)
    else:
        result = (reviewed_move_and_find_api(session, query=query, limit=limit, **args)
                  if query is not None else reviewed_vertical_move(session, **args))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
