"""Plan and execute one reviewed vertical/pointing move, with one evidence result.

Created 2026-10-22. Reuses public planners, native guards and all-camera capture.
An optional session stores common policy; every call still needs an actual scene
review. No automatic retries, image approval, stored poses or raw joint commands.

Reuse audit2026-11-07: find_api returned this adapter and reach-reviewed-fixture-pose.
The latter qualifies an empty fixture revisit. For a held return to a measured
initial position, expose move_reviewed's existing waypoint_targets argument;
the caller supplies current-run absolute points and the lower API plans from
fresh feedback. No target, IK, controller or replay loop is copied here.
The optional tool-axes JSON forwards the same lower API's per-waypoint axes,
allowing translation to a clear location before changing pointing in one path.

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

Reuse audit2026-10-24: find_api(measure_scene) found this adapter and TopGrasp.
Extend this adapter with measured reference-to-target displacement, importing
measure_scene.relative_point_delta. Model jaw localization does not replace
observed fingertip references. No saved coordinates are used.

Reuse audit2026-10-28 (directive135): snapshot_all -> move_reviewed is already
the waypoint branch here. reviewed-vertical-move, reach-reviewed-fixture-pose,
carry-reviewed-payload and fitted-reviewed-move-and-capture were searched.
Forward optional level_closing settings to the existing native path adapter;
do not duplicate capture, geometry or movement. Live no_head17 used this branch
for a 50 mm empty rise: 0.58 mm endpoint residual and 0.385 deg maximum model
closing tilt. Later near-fixture attempts failed; this is not grasp qualification.

Reuse audit2026-10-28 (directive136): find_api queried previous event followed
by reviewed movement. Its calls=['mark_event'] index returned no exact entry,
but this adapter already implements that sequence via previous_event_output and
previous_event_review. It imports move_capture_and_mark_event, whose event-only
resume calls hub.clips.request, the MCP mark_event backend. Reuse those options
instead of introducing another event or motion implementation. Existing offline
test_previous_review_then_capture_and_new_attempt verifies the order; a new
event-plus-recovery live success has not yet qualified a promotion.

Reuse audit2026-11-07 (mark_event -> find_api): exact calls search returned no
entry, but this existing waypoint composition already orders previous_event
resume before _capture_path_start's find_api_before_query. Supply the prior
image-bound event receipt/review and current search query on the next attempt;
no new event/search backend or duplicate event is needed. Event-only resume
retains an already recorded or uncertain event without dispatching it again.

Reuse audit2026-10-29 (directive155): find_api for grasp_target followed by
reviewed_vertical_move found no combined entry. Reuse hub.clearance.jaw_point,
the existing grasp_target backend, inside this adapter before planning. Report
current kinematic jaw/tip geometry alongside current images and gripper state;
this is evidence, not another motion gate or a contact-certification test.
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


def attach_review_detail(result, *, camera, box=None, scale=4, output):
    """Reuse TopGrasp's raw-pixel detail renderer on this move's own snapshot.

    find_api(calls=['reviewed_vertical_move','audit_calibration_depth']) found
    no composition2026-10-25. TopGrasp already imports the existing face detail
    and pixel_zoom APIs; call its renderer rather than copying image logic.
    No capture or motion. Preserve the move verdict on missing/failed evidence.
    """
    try:
        if result.get('motion_commanded') and result.get('snapshot_stage') != 'after':
            raise ValueError('No post-motion snapshot; pre-motion pixels are not current evidence')
        source = result['snapshot']['source']
        if result.get('hub_root'):
            sys.path.insert(0, str(result['hub_root']))
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'grasp/grasp-from-above/scripts'))
        from grasp_from_above import render_review_detail
        result['review_detail'] = dict(render_review_detail(read(source), camera=camera,
            box=box, scale=scale, output=output), source_stage=result.get('snapshot_stage'),
            source_receipt=source)
    except Exception as exc:
        result['review_detail'] = dict(status='error', error=f'{type(exc).__name__}: {exc}')
    return result


def _attach_requested_detail(result, options):
    if options.get('detail_camera'):
        attach_review_detail(result, camera=options['detail_camera'],
            box=options.get('detail_box'), scale=options.get('detail_scale', 4),
            output=Path(options['output'])/'review-details')


def _waypoint_mode(options):
    return bool(options.get('native_path')) or any(options.get(k) is not None for k in
        ('waypoint_deltas', 'waypoint_targets', 'measurement_relative_target'))


def validate(options):
    if any(options.get(k) is not None for k in ('grip_before', 'grip_after')) and not _waypoint_mode(options):
        raise ValueError('Gripper composition uses the native waypoint path')
    if options.get('preserve_rotation') and not _waypoint_mode(options):
        raise ValueError('preserve_rotation applies to waypoint or measured-relative paths')
    if _waypoint_mode(options):
        for key in ('hub_root', 'arm', 'camera', 'motion_phase', 'scene_review', 'duration_s'):
            if options.get(key) is None:
                raise ValueError('Required current option: ' + key)
        if options.get('native_path'):
            if options.get('distance_m') is None or any(options.get(k) is not None for k in ('waypoint_deltas', 'waypoint_targets', 'measurement_relative_target')):
                raise ValueError('native_path requires distance_m, without another translation source')
        elif options.get('distance_m') is not None:
            raise ValueError('Choose waypoint_deltas or distance_m')
        if options.get('measurement_relative_target') is not None:
            if options.get('waypoint_deltas') is not None or options.get('waypoint_targets') is not None:
                raise ValueError('Choose explicit waypoints or measured-relative target')
            if not all(options.get(k) for k in ('measurement_camera', 'measurement_points')) or not (options.get('measurement_reference_points') or options.get('measurement_reference_tool')):
                raise ValueError('Measured-relative target requires current camera, selections and reference names')
            if options.get('measurement_reference_points') and options.get('measurement_reference_tool'):
                raise ValueError('Choose observed reference points or current tool reference')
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
    experiments = Path(__file__).resolve().parents[2]
    for folder in ('see/molmo_er_grasp', 'carry/bottle_to_front', 'cap/cap_rotation'):
        sys.path.insert(0, str(experiments/folder))
    from capture_views import capture_views
    from plan_vertical_translation import plan_vertical_translation
    from move_reviewed import move_reviewed
    return dict(capture_before=capture_views, plan=plan_vertical_translation, move=move_reviewed)


def _measurement_api():
    """Import the existing named-point measurement without a subprocess."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    from measure_scene import measure_scene
    return measure_scene


def runtime_tool_geometry(robot):
    """Use native jaw geometry and the runtime profile's registered jaw offset.

    The native level-closing adapter already resolves site/link6 mounting. Reuse
    it so a replacement gripper's registered jaw does not inherit stock length.
    This is kinematic geometry, not visual confirmation of contact.
    """
    import numpy as np
    from hub.clearance import jaw_point
    geometry = jaw_point(robot)
    tool = getattr(robot, 'profile', {}).get('tool', {})
    if 'jaw_point_site_m' in tool or 'jaw_point_link6_m' in tool:
        from hub.pointing import level_closing_settings
        settings = level_closing_settings(robot, {'target_point': 'jaw'})
        pose = robot._fk_pose(np.asarray(robot.q()))
        offset = np.asarray(settings['point_offset_site_m'])
        geometry['jaw_point_m'] = (np.asarray(pose.translation()) +
            np.asarray(pose.rotation().as_matrix()) @ offset).tolist()
        geometry['jaw_source'] = 'runtime_profile_via_native_level_closing_settings'
    return geometry


def approach_fixture(**options):
    """Portable fixture-centre composition; see this skill's portability.md.

    Implemented in a small helper to keep this existing motion entry maintainable.
    The helper calls capture_and_measure and reviewed_vertical_move here; it
    does not replace their native planner, execution, event or lease handling.
    """
    from fixture_entry import fixture_entry
    return fixture_entry(**options)


def register_fixture_success(**options):
    """Save a reviewed actual success for approach_fixture(reference=...)."""
    scripts = Path(__file__).resolve().parents[2]/'move/reach-reviewed-fixture-pose/scripts'
    sys.path.insert(0,str(scripts))
    from reach_reference import register_fixture_success as register
    return register(**options)


def retreat_fixture(**options):
    """Compose current-jaw withdrawal using this attempt's measured entrance."""
    from fixture_entry import retreat_from_fixture
    return retreat_from_fixture(**options)


def _current_tool_geometry(options):
    """Read current arm feedback through the public grasp-target backend."""
    sys.path.insert(0, str(options['hub_root']))
    from hub.motion import Arm
    return runtime_tool_geometry(Arm(options['arm']))


def _record_tool_geometry(result, options):
    """Attach measured-current model geometry without adding a motion gate."""
    started = time.monotonic()
    stage = dict(interpretation='Runtime kinematic geometry; contact remains image-reviewed')
    try:
        stage.update(status='returned', result=_current_tool_geometry(options))
    except Exception as exc:
        stage.update(status='error', error=f'{type(exc).__name__}: {exc}')
    stage['elapsed_s'] = time.monotonic() - started
    result['stages']['tool_geometry'] = stage
    return stage


def _capture_event_api():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from capture_views import capture_and_mark_event
    return capture_and_mark_event


def capture_and_measure(*, hub_root, output, camera=None, points=None, selector=None,
                        reviewer=None, arm='arm1', cameras=None, query=None, limit=7,
                        measurement_output=None, table_point=None, window_px=2,
                        target_frame='robot', measurement_reviewer=None,
                        max_selection_rounds=1):
    """Capture/review, then measure selected points in that exact RGB-D exposure.

    Reuse audit2026-10-25: find_api(calls=['capture_views','measure_scene']) found
    this module and TopGrasp. Extend this module's measurement composition with
    an observation-only mode; TopGrasp includes grasp-specific motion/reviews.
    Imports capture_and_mark_event and measure_scene, including their existing
    search, camera, event and geometry implementations. No arm acquisition/motion.
    selector(capture_result) may return current named points after inspecting the
    images; with camera=None it returns {camera, points, ...review evidence}.
    This lets a caller select a currently usable camera without bench names.
    points may instead be a JSON path. All results and failures persist.
    Current arm/grasp feedback comes from the capture; no grasp is inferred.
    An optional measurement_reviewer(measured, selection, captured) inspects the
    annotated result and returns {accepted, selection?}. Corrections remeasure
    the same retained frames, never repeat motion or fabricate new evidence.
    """
    if (points is None) == (selector is None):
        raise ValueError('Supply points or a current-image selector')
    if max_selection_rounds < 1:
        raise ValueError('max_selection_rounds must be positive')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    receipt = output/'report.json'
    result = dict(kind='capture_and_measure', status='capturing',
                  motion_commanded=False, stages={}, receipt=str(receipt))
    started = time.monotonic()
    stage = 'capture_review'
    try:
        tick = time.monotonic()
        captured = _capture_event_api()(hub_root=hub_root, output=output/'capture',
            arm=arm, cameras=cameras, query=query, limit=limit, reviewer=reviewer)
        result['stages'][stage] = dict(result=captured, elapsed_s=time.monotonic()-tick)
        save(receipt, result)
        lower = captured.get('stages', {}).get('move_capture', {}).get('report', {})
        views = lower.get('stages', {}).get('capture', {}).get('report')
        if not views:
            result['status'] = 'capture_error'
            return result
        result.update(before=views.get('before'), snapshot=views.get('snapshot'),
                      event_status=captured['status'])
        stage = 'selection'
        tick = time.monotonic()
        selected = selector(captured) if selector else read(points)
        selection = selected if camera is None else dict(camera=camera, points=selected)
        for attempt in range(max_selection_rounds):
            camera, selected = selection['camera'], selection['points']
            result['selection'] = selection
            selected_file = output/('measurement-points.json' if attempt == 0 else f'measurement-points-{attempt}.json')
            save(selected_file, selected)
            result['stages']['selection'] = dict(camera=camera, points=selected, elapsed_s=time.monotonic()-tick)
            stage = 'measurement'
            frame = next(frame for frame in views['frames'] if frame['camera'] == camera)
            tick = time.monotonic()
            destination = Path(measurement_output or output/'measurement')
            if attempt:
                destination = destination.with_name(destination.name+f'-{attempt}')
            measured = _measurement_api()(hub_root=hub_root, camera=camera,
                points=selected_file, output=destination,
                target_frame=target_frame, table_point=table_point, window_px=window_px,
                observation=frame['observation'])
            result['stages'][stage] = dict(result=measured, elapsed_s=time.monotonic()-tick)
            if measurement_reviewer is None:
                result['status'] = 'measured'
                break
            stage = 'measurement_review'
            review = measurement_reviewer(measured, selection, captured)
            result.setdefault('measurement_reviews', []).append(dict(
                measurement=measured, selection=selection, review=review))
            save(receipt, result)
            if review.get('accepted') is True:
                result['status'] = 'measured'
                break
            result['status'] = 'needs_selection_review'
            if not review.get('selection'):
                break
            selection = review['selection']
    except Exception as exc:
        result.update(status=stage+'_error', error=f'{type(exc).__name__}: {exc}')
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    return result


def _measurement_options(options, output, before=None):
    """Reuse this call's retained camera exposure when it is available.

    measure_scene already supports observation=; avoid a second camera read
    and bind the numbers to the image returned by this composition. Older
    capture adapters without retained frames keep the live measurement path.
    """
    values = dict(camera=options['measurement_camera'], points=options['measurement_points'],
                output=options.get('measurement_output') or output/'measurement',
                target_frame=options.get('measurement_target_frame', 'robot'),
                table_point=options.get('measurement_table_point'),
                window_px=options.get('measurement_window_px', 2))
    frame = next((f for f in (before or {}).get('frames', [])
                  if f['camera'] == options['measurement_camera']), {})
    if frame.get('observation'):
        values['observation'] = frame['observation']
    return values


def _measurement_delta(options, measured):
    """Read runtime geometry and delegate point arithmetic to the measurement API.

    Reuse audit 2026-10-27: find_api(grasp_target, measure_scene) found no
    composition. Extend this entry with clearance.jaw_point, the public tool
    geometry backend, when black pad depth returns background (trial840).
    Tool references are model geometry from current feedback, not independently
    observed contact. Retain that provenance alongside the image measurement.
    Trial842 displaced the microscope during approach; this reference mode is
    experimental, not a physically validated grasp or fixture-clearance method.
    """
    sys.path.insert(0, str(options['hub_root']))
    from hub.motion import Arm
    from measure_scene import relative_point_delta
    robot = Arm(options['arm'])
    references = options.get('measurement_reference_points')
    tool = options.get('measurement_reference_tool')
    geometry = None
    if tool is not None:
        geometry = runtime_tool_geometry(robot)
        key = {'jaw': 'jaw_point_m', 'tip': 'jaw_tip_m'}[tool]
        references = ['current_tool_' + tool]
        points = dict(measured['selections'])
        points[references[0]] = dict(point_robot_m=geometry[key],
            method='public_current_tool_geometry', geometry=geometry)
        measured = dict(measured, selections=points)
    result = relative_point_delta(measured, target=options['measurement_relative_target'],
        references=references, up=-robot.down_axis(),
        target_offset_m=options.get('measurement_target_offset_m', 0.),
        fraction=options.get('measurement_fraction', 1.),
        vertical_only=options.get('measurement_vertical_only', False))
    if geometry is not None:
        result['tool_reference'] = dict(kind=tool, geometry=geometry,
            interpretation='Runtime kinematic tool reference; image alignment and contact remain separately reviewed')
    return result


def _path_stage_apis():
    """Load existing search/capture and movement/event compositions."""
    experiments = Path(__file__).resolve().parents[2]
    for folder in ('see/molmo_er_grasp', 'carry/bottle_to_front'):
        sys.path.insert(0, str(experiments/folder))
    from capture_views import capture_views, capture_and_find_api
    from move_reviewed import move_capture_and_mark_event
    return capture_views, capture_and_find_api, move_capture_and_mark_event


def _measurement_waypoints(derived, lift_m=None, *, translate_first=False):
    """Optionally lift along measured up before the measured relative target.

    Reuse audit2026-10-25: this composition already derives current target
    deltas; Arm.hop uses separate moves and does not retain full rotation.
    Supply a route to the existing public move_path adapter instead. Lift is
    an explicit route hypothesis, never a default obstacle-clearance claim.
    A fresh search found this same API for horizontal-then-down placement.
    translate_first inserts the target's horizontal component at current height
    (or at the explicitly requested lift), using the supplied runtime up.
    """
    route = [derived['delta_m']]
    if translate_first:
        up = derived['up']
        vertical = sum(d * u for d, u in zip(derived['delta_m'], up))
        route.insert(0, [d - vertical * u + (lift_m or 0.) * u
                         for d, u in zip(derived['delta_m'], up)])
    if lift_m is not None:
        route.insert(0, [lift_m * value for value in derived['up']])
    return route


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
        hub_root=str(options['hub_root']), arm=options['arm'],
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
        _record_tool_geometry(result, options)
        save(receipt, result)
        if options.get('measurement_camera') is not None:
            tick = time.monotonic()
            measured = _measurement_api()(hub_root=options['hub_root'],
                **_measurement_options(options, output, before))
            result['stages']['measurement'] = dict(result=measured,
                elapsed_s=time.monotonic()-tick)
            save(receipt, result)
        kwargs = {key: options.get(key) for key in ('hub_root', 'arm', 'camera',
            'waypoint_deltas', 'duration_s', 'motion_phase', 'execute')}
        if options.get('waypoint_targets') is not None:
            kwargs['waypoint_targets'] = options['waypoint_targets']
        if options.get('measurement_relative_target') is not None:
            derived = _measurement_delta(options, measured)
            result['stages']['relative_target'] = derived
            kwargs['waypoint_deltas'] = _measurement_waypoints(derived, options.get('measurement_lift_m'),
                translate_first=options.get('measurement_translate_first', False))
        kwargs.update(output=output/'move', authorization=options['scene_review'],
                      cameras=options.get('cameras'), tool_axis=options.get('tool_axis'))
        if options.get('preserve_rotation'):
            kwargs['preserve_rotation'] = True
        if options.get('level_closing') is not None:
            kwargs['level_closing'] = options['level_closing']
        if options.get('stop_on_contact'):
            kwargs['stop_on_contact'] = True
        if options.get('fixture_model') is not None:
            kwargs['fixture_model'] = options['fixture_model']
        for key in ('grip_before', 'grip_after'):
            if options.get(key) is not None:
                kwargs[key] = options[key]
        if options.get('native_path'):
            kwargs.update(vertical_distance_m=options['distance_m'],
                lateral_delta=options.get('lateral_delta', (0.,0.,0.)),
                toward_down_deg=options.get('toward_down_deg', 0.),
                yaw_deg=options.get('yaw_deg', 0.), point_down=options.get('point_down', False))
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
        _attach_requested_detail(result, options)
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    return result


def run(options):
    """Return every plan/path/motion verdict and its existing image links once."""
    a = argparse.Namespace(**options)
    validate(options)
    if _waypoint_mode(options):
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
        _record_tool_geometry(result, options)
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
        _attach_requested_detail(result, options)
        result['elapsed_s'] = time.monotonic() - started
        save(output/'report.json', result)
    return result


@contextmanager
def locked(session):
    with Path(str(session) + '.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _renew_after_motion(result, options, renew_api=None):
    """Retain an own-lease renewal after actual motion without hiding its verdict.

    find_api 2026-10-29 found no reviewed_vertical_move/renew_arm composition.
    move_reviewed already renews before planning; use the same public leases API
    after dispatch as well. No token, pose or member identity is stored here.
    A failed renewal is reported and never reacquires or bypasses ownership.
    """
    if result.get('motion_commanded') is not True:
        return result
    stage = dict(status='running')
    result.setdefault('stages', {})['lease_renewal'] = stage
    try:
        if renew_api is None:
            sys.path.insert(0, str(options['hub_root']))
            from hub import identity, leases
            renewed = leases.renew(options['arm'], identity.load_token(options['arm']))
        else:
            renewed = renew_api(options['arm'])
        stage.update(status='renewed', result={key:renewed[key] for key in
            ('arm','holder','renewed_s','ttl_s') if key in renewed})
    except Exception as exc:
        stage.update(status='error',error=f'{type(exc).__name__}: {exc}')
    save(result['receipt'],result)
    return result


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
        for key in ('waypoint_deltas', 'waypoint_targets', 'tool_axis', 'preserve_rotation', 'native_path', 'point_down', 'find_api_before_query',
                    'previous_event_output', 'previous_event_review', 'event_reviewer',
                    'grip_before', 'grip_after', 'fixture_model'):
            options.pop(key, None)
            if changes.get(key) is not None:
                options[key] = changes[key]
        # Pixel selections and surface identity belong to this call, not a session.
        for key in ('measurement_camera', 'measurement_points', 'measurement_output',
                    'measurement_target_frame', 'measurement_table_point', 'measurement_window_px',
                    'measurement_relative_target', 'measurement_reference_points', 'measurement_reference_tool', 'measurement_target_offset_m',
                    'measurement_lift_m', 'measurement_translate_first', 'measurement_fraction', 'measurement_vertical_only'):
            options.pop(key, None)
            if changes.get(key) is not None:
                options[key] = changes[key]
        options.setdefault('output', str(Path(session).parent/f'move-{time.time_ns()}') if session else None)
        if not options['output']:
            raise ValueError('Output required without a session')
        if options.get('point_down') and not options.get('native_path'):
            raise ValueError('point_down requires native_path and an explicit distance_m')
        validate(options)
        if Path(options['output']).exists():
            raise FileExistsError(options['output'])
        return options
    if session is None:
        options=prepare({})
        return _renew_after_motion(run(options), options)
    session = Path(session)
    with locked(session):
        data = read(session)
        if data.get('inflight'):
            raise RuntimeError('Previous dispatch unresolved; inspect receipt and hardware before recovery')
        options = prepare(data['config'])
        data['inflight'] = dict(output=str(options['output']), started_s=time.time())
        save(session, data)
        result = _renew_after_motion(run(options), options)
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
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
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
        bound_arm = result.get('arm') or move.get('arm') or move.get('move', {}).get('after', {}).get('arm')
        if arm is not None and bound_arm is not None and arm != bound_arm:
            raise ValueError('Capture arm differs from motion arm')
        arm = arm or bound_arm
        hub_root = hub_root or result.get('hub_root') or move.get('hub_root')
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


def reconstruct_and_move(*, output, reconstruction_options=None,
                         reconstruction_receipt=None, select_move=None,
                         reconstruct_api=None, move_api=None, **move_options):
    """Compose object reconstruction and a reviewed current-state public move.

    Reuse audit 2026-10-29: find_api(calls=[reconstruct_object,
    reviewed_vertical_move]) returned no composition. Import both existing
    APIs. select_move(scene) may supply image-reviewed current motion options;
    explicit options also support independent pickup preparation. No geometry,
    motion controller, scene coordinates or object identity is duplicated.
    A saved receipt is an explicit continuation, retaining its capture age and
    readiness flags; it is never presented as a fresh reconstruction. The lower
    mover always measures current arm/aperture and captures current views.
    Display completion does not certify collision clearance or grasp/support.
    """
    if (reconstruction_options is None) == (reconstruction_receipt is None):
        raise ValueError('Supply reconstruction options or an existing scene receipt')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    receipt = output/'report.json'
    result = dict(kind='reconstruct_and_reviewed_move', status='reconstructing',
                  motion_commanded=False, stages={}, receipt=str(receipt))
    save(receipt, result)
    started = time.monotonic()
    dispatched = False
    try:
        if reconstruction_receipt is not None:
            scene = read(reconstruction_receipt)
            source = dict(mode='explicit_scene_continuation',
                          receipt=str(Path(reconstruction_receipt).resolve()))
        else:
            if reconstruct_api is None:
                sys.path.insert(0, str(Path(__file__).resolve().parents[2]/
                    'see/reconstruct-3d-scene/scripts'))
                from reconstruct_object import reconstruct_object
                reconstruct_api = reconstruct_object
            reconstruction = dict(reconstruction_options)
            reconstruction.setdefault('output', output/'scene')
            scene = reconstruct_api(**reconstruction)
            source = dict(mode='reconstructed_in_this_call')
        result['stages']['scene'] = dict(result=scene, **source)
        save(receipt, result)
        if select_move is not None:
            move_options.update(select_move(scene))
        # A session may supply execute when it was omitted here. Persist unknown
        # dispatch outcome until the lower API's actual receipt is available.
        dispatched = move_options.get('execute') is not False
        result.update(status='moving' if dispatched else 'planning',
                      motion_commanded=None if dispatched else False,
                      scene_interpretation='Measured and inferred scene evidence; no automatic clearance certification')
        save(receipt, result)
        moved = (move_api or reviewed_vertical_move)(output=output/'move', **move_options)
        result['stages']['move'] = moved
        result.update(status=moved.get('status'), motion_commanded=moved.get('motion_commanded', False),
                      snapshot=moved.get('snapshot'))
    except Exception as exc:
        result.update(status='composition_error', error=f'{type(exc).__name__}: {exc}')
        if dispatched:
            result.update(motion_commanded=None, motion_outcome_unknown=True)
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(receipt, result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session', type=Path)
    scene_source = p.add_mutually_exclusive_group()
    scene_source.add_argument('--reconstruction-options', type=Path,
                              help='JSON arguments for the existing object reconstruction API before this move')
    scene_source.add_argument('--reconstruction-receipt', type=Path,
                              help='Explicit continuation from a reviewed saved scene; fresh motion state is still measured')
    for key in ('hub-root', 'output'):
        p.add_argument('--'+key, type=Path)
    for key in ('arm', 'camera'):
        p.add_argument('--'+key)
    p.add_argument('--distance-m', type=float)
    p.add_argument('--native-path', action='store_true', default=None,
                   help='Use existing runtime vertical/pointing target calculation with the public native path')
    p.add_argument('--point-down', action='store_true', default=None,
                   help='With native-path, use runtime Arm.down_axis and compensate the jaw offset')
    p.add_argument('--waypoint-deltas', type=Path,
                   help='JSON deltas relative to the measured current flange; uses public move_path')
    p.add_argument('--waypoint-targets', type=Path,
                   help='JSON absolute points for the existing native path; level-config determines flange or jaw reference')
    p.add_argument('--tool-axis', type=float, nargs=3)
    p.add_argument('--tool-axes', type=Path,
                   help='Per-waypoint direction vectors for the existing native path')
    p.add_argument('--detail-camera', help='Return current original-pixel detail using the existing grasp renderer')
    p.add_argument('--detail-box', type=int, nargs=4)
    p.add_argument('--detail-scale', type=int, help='Original pixel enlargement; default4')
    p.add_argument('--resume-detail', type=Path, help='Append detail to an existing receipt without motion or recapture')
    p.add_argument('--preserve-rotation', action='store_true', default=None,
                   help='For waypoint/measured-relative paths, preserve the measured full orientation using the existing public path API')
    p.add_argument('--level-config', type=Path,
                   help='Forward native level-closing settings; runtime axes and jaw geometry come from the lower API')
    p.add_argument('--fixture-model', type=Path,
                   help='JSON completion, scene_report, parts: describe full tool/model heights before and after the native path')
    p.add_argument('--previous-event-output', type=Path,
                   help='Resume only the preceding event review, then make this new attempt')
    p.add_argument('--previous-event-review', type=Path,
                   help='Actual review JSON bound to the preceding returned images')
    p.add_argument('--cameras', nargs='+')
    p.add_argument('--search-first', action='store_true', default=None,
                   help='With waypoint-deltas, search then capture before movement')
    p.add_argument('--duration-s', type=float,
                   help='Existing public motion duration, not total attempt time')
    p.add_argument('--grip-before', type=json.loads,
                   help='Current-trial public Arm.grip arguments as JSON, before native path')
    p.add_argument('--grip-after', type=json.loads,
                   help='Current-trial public Arm.grip arguments as JSON, after normal native path completion')
    p.add_argument('--scene-review', '--authorization', dest='scene_review')
    p.add_argument('--motion-phase', choices=['approach', 'payload', 'empty_free'])
    p.add_argument('--stop-on-contact', action='store_true',
                   help='Explicit operator-requested stop on the existing measured load-rise warning; no retry')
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
    p.add_argument('--measurement-relative-target', help='Use this measured named point instead of explicit waypoint deltas')
    p.add_argument('--measurement-reference-points', nargs='+', help='Measured points whose mean should approach the target')
    p.add_argument('--measurement-reference-tool', choices=['jaw', 'tip'],
                   help='Use public current tool geometry instead of observed depth reference points')
    p.add_argument('--measurement-target-offset-m', type=float, help='Explicit upward offset from target; default0')
    p.add_argument('--measurement-fraction', type=float,
                   help='Fraction of the freshly measured relative displacement; default1, permits intermediate carry observations')
    p.add_argument('--measurement-vertical-only', action='store_true', default=None,
                   help='Use the measured target height while retaining current horizontal tool position')
    p.add_argument('--measurement-lift-m', type=float,
                   help='Optional initial rise along runtime up before the measured relative target, in the same native path')
    p.add_argument('--measurement-translate-first', action='store_true', default=None,
                   help='Reach measured horizontal target before descending; uses runtime up, optional explicit initial lift')
    p.add_argument('--find-api-query', help='After the move, search existing APIs and return one composition receipt')
    p.add_argument('--find-api-limit', type=int, default=7)
    p.add_argument('--resume-find-api', type=Path,
                   help='Append a search to an existing composition receipt without robot access')
    p.add_argument('--resume-capture', type=Path,
                   help='Append fresh capture to an existing move receipt without replaying motion')
    p.add_argument('--capture-output', type=Path)
    p.add_argument('--capture-selections', type=Path)
    p.add_argument('--observe-only', action='store_true',
                   help='Capture/review and measure current points; do not plan or move')
    p.add_argument('--review-event', action='store_true',
                   help='In observe-only mode, request one agent review with event and named points')
    args = vars(p.parse_args())
    tool_axes = args.pop('tool_axes')
    if tool_axes is not None:
        if args['tool_axis'] is not None:
            p.error('Choose tool-axis or tool-axes')
        args['tool_axis'] = read(tool_axes)
    reconstruction_options = args.pop('reconstruction_options')
    reconstruction_receipt = args.pop('reconstruction_receipt')
    level_config = args.pop('level_config')
    if level_config is not None:
        args['level_closing'] = read(level_config)
    fixture_model = args.pop('fixture_model')
    if fixture_model is not None:
        args['fixture_model'] = read(fixture_model)
    detail_receipt = args.pop('resume_detail')
    if detail_receipt is not None:
        if not args['detail_camera']:
            p.error('resume-detail requires detail-camera')
        if args['execute'] or args['session'] or args['distance_m'] is not None or args['waypoint_deltas'] or args['waypoint_targets']:
            p.error('resume-detail excludes movement arguments')
        result = attach_review_detail(read(detail_receipt), camera=args['detail_camera'],
            box=args['detail_box'], scale=4 if args['detail_scale'] is None else args['detail_scale'],
            output=detail_receipt.parent/'review-details')
        save(detail_receipt, result)
        print(json.dumps(result['review_detail']))
        return
    observe_only = args.pop('observe_only')
    review_event = args.pop('review_event')
    if observe_only:
        if args['execute'] or args['session'] or args['distance_m'] is not None or args['waypoint_deltas'] or args['waypoint_targets']:
            p.error('observe-only excludes motion/session arguments')
        if not all(args[k] for k in ('hub_root', 'output', 'measurement_camera')):
            p.error('observe-only requires hub-root, output and measurement-camera')
        review_file = args['output'].resolve()/'observation-review.json'
        def read_review(captured):
            views = captured['stages']['move_capture']['report']['stages']['capture']['report']
            request = dict(review_file=str(review_file), snapshot=views['snapshot'],
                camera=args['measurement_camera'],
                instruction='Inspect actual images. Supply event:{views,kind (native or null),note}, and points:{name: normalized pixel or height hypothesis}. Agent review, not human permission.')
            save(args['output']/'observation-review-request.json', request)
            print(json.dumps(request), flush=True)
            while not review_file.is_file():
                time.sleep(.25)
            return read(review_file)
        def event_reviewer(captured):
            return read_review(captured)['event']
        def point_selector(captured):
            return (read(review_file) if review_file.is_file() else read_review(captured))['points']
        result = capture_and_measure(hub_root=args['hub_root'], output=args['output'],
            camera=args['measurement_camera'], points=args['measurement_points'],
            selector=None if args['measurement_points'] else point_selector,
            reviewer=event_reviewer if review_event else None,
            arm=args['arm'] or 'arm1', cameras=args['cameras'],
            query=args['find_api_query'], limit=args['find_api_limit'],
            measurement_output=args['measurement_output'], table_point=args['measurement_table_point'],
            window_px=2 if args['measurement_window_px'] is None else args['measurement_window_px'],
            target_frame=args['measurement_target_frame'] or 'robot')
        print(json.dumps(result))
        if result['status'] != 'measured':
            raise SystemExit(1)
        return
    if review_event:
        p.error('review-event requires observe-only')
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
    if (args['distance_m'] is None and not _waypoint_mode(args)) or args['scene_review'] is None:
        p.error('A new move requires distance-m, waypoint-deltas or measurement-relative-target, and scene-review')
    if args['waypoint_deltas'] is not None:
        args['waypoint_deltas'] = read(args['waypoint_deltas'])
    if args['waypoint_targets'] is not None:
        args['waypoint_targets'] = read(args['waypoint_targets'])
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
        if not _waypoint_mode(args) or query is None:
            p.error('search-first requires waypoint-deltas and find-api-query')
        args.update(find_api_before_query=query, find_api_limit=limit)
        query = None
    if reconstruction_options is not None or reconstruction_receipt is not None:
        def move_with_optional_search(**options):
            if capture_output is not None:
                return reviewed_move_and_capture(session, capture_output=capture_output,
                    selections=selections, query=query, limit=limit, **options)
            return (reviewed_move_and_find_api(session, query=query, limit=limit, **options)
                    if query is not None else reviewed_vertical_move(session, **options))
        result = reconstruct_and_move(
            reconstruction_options=read(reconstruction_options) if reconstruction_options else None,
            reconstruction_receipt=reconstruction_receipt,
            move_api=move_with_optional_search, **args)
    elif capture_output is not None:
        result = reviewed_move_and_capture(session, capture_output=capture_output,
            selections=selections, query=query, limit=limit, **args)
    else:
        result = (reviewed_move_and_find_api(session, query=query, limit=limit, **args)
                  if query is not None else reviewed_vertical_move(session, **args))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
