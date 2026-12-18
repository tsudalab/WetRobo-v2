"""Execute one measured target pose with explicitly authorized contact objects.

Created 2026-10-19 for bottle retrieval: adjacent box movement is authorized.
Only named, image-reviewed contact objects enter native ignore lists. Geometry
checks honor site policy; public load/tracking/workspace/lease guards remain.
This is not grasp or placement certification. Fresh image review follows.

Reuse audit 2026-10-24: read reach-reviewed-fixture-pose (revisit a recorded
fixture pose), review-grasp-contact (per-finger evidence before closure), and
review-empty-upward-retreat (empty-tool escape). This existing adapter remains
their lower public-motion composition; its added path entry handles a currently
held payload through several Cartesian goals without a recorded fixture pose.
It imports check_path and the existing Arm executor and snapshot_all, and does
not reproduce any contact reviewer, escape planner, or camera implementation.

Reuse audit2026-10-28: find_api found public_level_closing_path and inspect_route.
Forward an explicit pointing objective together with level closing to that
existing public planner/executor; no solver or execution code is duplicated.
"""
import argparse
import json
import sys
import time
import subprocess
import fcntl
from contextlib import nullcontext
from pathlib import Path
import numpy as np

from types import SimpleNamespace

def _path_apis(hub_root, arm_name, execute=True):
    """Resolve public APIs; read-only planning neither requires nor renews a lease."""
    sys.path.insert(0, str(hub_root))
    from hub.motion import Arm
    from hub import clearance, identity, leases
    from hub.multiview import snapshot_all
    token = identity.load_token(arm_name) if execute else None
    if execute:
        leases.renew(arm_name, token)
    return Arm(arm_name, token=token), clearance.check_path, snapshot_all


def _write_receipt(output, report):
    temporary = output/'report.json.tmp'
    temporary.write_text(json.dumps(report, indent=2)+'\n')
    temporary.replace(output/'report.json')


def _resolve_grip_arguments(robot, options):
    """Resolve a release opening from the aperture measured at this call.

    Reuse audit2026-10-25: find_api found clearance and existing supported
    release adapters, but no relative-opening path composition. Reuse Arm.state
    and Arm.grip here. open_remaining_fraction is a caller's opening hypothesis,
    not a grasp/support verdict or a new motion threshold. No run width is saved
    as a default; the ordinary absolute ratio interface remains unchanged.
    """
    resolved = dict(options)
    if 'open_remaining_fraction' not in resolved:
        return resolved, None
    fraction = resolved.pop('open_remaining_fraction')
    measured = robot.state()
    current = measured['gripper_ratio']
    resolved['ratio'] = current + fraction * (1.0-current)
    return resolved, measured


def _path_grip(robot, options, *, stage, report, output):
    """Call public grip once and persist dispatch intent and measured feedback."""
    resolved, measured = _resolve_grip_arguments(robot, options)
    record = dict(options=options, status='inflight', started_s=time.time())
    if measured is not None:
        record.update(measured_before=measured, resolved_options=resolved)
    report['stages'][stage] = record
    report['gripper_commanded'] = True
    _write_receipt(output, report)
    tick = time.monotonic()
    try:
        record.update(result=robot.grip(**resolved), status='returned')
    except BaseException as exc:
        record.update(status='outcome_unknown', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        record['elapsed_s'] = time.monotonic()-tick
        _write_receipt(output, report)


def _event_api(hub_root):
    """Use the same backend as MCP mark_event, including original event time."""
    sys.path.insert(0, str(hub_root))
    from hub import clips, identity
    return clips.request, clips.KINDS, identity.current_member()


def _review_event(report, review, hub_root, output, agent):
    """Record an actual post-motion judgment; never infer an event from IK."""
    moved = report['stages']['move_capture']['report']
    source = moved.get('stages', {}).get('capture', {}).get('report', {}).get('snapshot', {}).get('source')
    if not source or review.get('views') != source:
        raise ValueError('Event review must identify this exact captured views receipt')
    if not isinstance(review.get('note'), str) or not review['note'].strip():
        raise ValueError('Actual observation evidence required')
    request, kinds, member = _event_api(hub_root)
    kind = review.get('kind')
    if kind is not None and kind not in kinds:
        raise ValueError('Use a native event kind, or null for no event')
    observed = review.get('observed_at_s')
    if observed is not None and (not np.isfinite(observed) or observed <= 0):
        raise ValueError('Finite positive observed event timestamp required')
    event = dict(status='not_needed' if kind is None else 'inflight', review=review)
    report['stages']['event'] = event
    report['status'] = 'reviewed' if kind is None else 'event_inflight'
    _write_receipt(output, report)
    if kind is None:
        return
    tick = time.monotonic()
    try:
        event['result'] = request(kind, review['note'], by=agent or member,
            arm=moved['before']['arm'], source='mark', task=review.get('task', ''), at=observed)
        event['status'] = 'recorded'
        report['status'] = 'reviewed'
    except Exception as exc:
        # The backend may have written a request before failing to return.
        event.update(status='outcome_unknown', error=f'{type(exc).__name__}: {exc}')
        report['status'] = 'event_outcome_unknown'
    finally:
        event['elapsed_s'] = time.monotonic()-tick
        _write_receipt(output, report)


def _capture_review_views(*, hub_root, output, arm, cameras=None, query=None,
                          limit=7, regions=None):
    """Reuse the current-state capture/search API without dispatching movement."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from capture_views import capture_views, capture_and_find_api
    options = dict(hub_root=hub_root, output=output, arm=arm, cameras=cameras, regions=regions)
    if query is None:
        views = capture_views(**options)
        stages = dict(capture=dict(report=views))
    else:
        combined = capture_and_find_api(**options, query=query, limit=limit, search_first=True)
        stages = combined['stages']
        views = stages['capture'].get('report')
        if views is None:
            raise RuntimeError('Capture failed; search/capture receipt retained')
    return dict(before=views['before'], stages=stages, motion_commanded=False,
                snapshot=views['snapshot'])


def move_capture_and_mark_event(*, hub_root, output, reviewer=None, review=None,
                                resume=False, agent=None, capture_only=False, **move_options):
    """Move/capture once, then mark the event actually reviewed in those images.

    find_api(calls=['move_reviewed','mark_event']) returned no composition on
    2026-10-24. Reviewed-vertical-move, reach-reviewed-fixture-pose and
    carry-reviewed-payload do not record observed events. Extend this existing
    adapter by calling move_path_and_capture and hub.clips.request (the backend
    of MCP mark_event), without copying either implementation.

    reviewer(combined_report) runs AFTER capture and may return an actual review
    or None. None pauses; resume=True with review continues only event recording.
    Review schema: views (returned snapshot.source), kind (native kind or null),
    note (observed evidence), optional task and observed_at_s. A recorded event
    never changes the lower motion verdict into success. Interrupted motion or
    uncertain event delivery is retained, never automatically repeated. An old
    event timestamp may have no remaining video buffer; no clip guarantee.

    2026-10-25 reuse audit: find_api(calls=['capture_views','mark_event']) found
    no standalone composition. capture_only extends this existing durable event
    handoff using capture_views/capture_and_find_api, not another event backend.
    It measures current arm/aperture and images without acquiring or moving an arm.
    """
    if review is not None and not resume:
        raise ValueError('Use a post-capture reviewer or resume with actual review')
    if resume and move_options:
        raise ValueError('Resume accepts event review only; no movement arguments')
    output = Path(output).resolve()
    if not resume:
        output.mkdir(parents=True, exist_ok=False)
    with (output/'event-cycle.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if resume:
            report = json.loads((output/'report.json').read_text())
            if report.get('stages', {}).get('event', {}).get('status') in ('inflight', 'recorded', 'outcome_unknown', 'not_needed'):
                return report
            if report['status'] in ('motion_inflight', 'capture_inflight'):
                report['status'] = 'capture_outcome_unknown' if report['status'] == 'capture_inflight' else 'motion_outcome_unknown'
                _write_receipt(output, report)
                return report
            if report['status'] not in ('needs_event_review', 'review_error'):
                return report
        else:
            report = dict(kind='capture_and_mark_event' if capture_only else 'move_capture_and_mark_event',
                          status='capture_inflight' if capture_only else 'motion_inflight',
                          started_s=time.time(), stages={})
            _write_receipt(output, report)
            tick = time.monotonic()
            try:
                action = _capture_review_views if capture_only else move_path_and_capture
                moved = action(hub_root=hub_root, output=output/'move', **move_options)
            except Exception as exc:
                report.update(status='capture_error' if capture_only else 'motion_outcome_unknown', error=f'{type(exc).__name__}: {exc}')
                partial = output/'move/report.json'
                if partial.is_file():
                    report['stages']['move_capture'] = dict(report=json.loads(partial.read_text()))
                _write_receipt(output, report)
                return report
            report['stages']['move_capture'] = dict(report=moved, elapsed_s=time.monotonic()-tick)
            report['status'] = 'needs_event_review' if capture_only or moved.get('motion_commanded') or moved.get('gripper_commanded') else 'no_motion'
            _write_receipt(output, report)
        if report['status'] == 'no_motion':
            return report
        try:
            actual = review if review is not None else reviewer(report) if reviewer else None
            if actual is not None:
                _review_event(report, actual, hub_root, output, agent)
        except Exception as exc:
            report.update(status='review_error', review_error=f'{type(exc).__name__}: {exc}')
        finally:
            report['elapsed_s'] = time.time()-report['started_s']
            _write_receipt(output, report)
        return report


def _describe_fixture_tool(robot, specification, report, name, *, plan=None):
    """Attach model/whole-tool dimensions; failure is reported, never a new gate.

    Reuse audit 2026-10-29: call model_scene's native-geometry adapter alongside
    this existing native path API. No collision engine or motion policy added.
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'microscope/microscope_free_space'))
        from model_scene import tool_height_description
        report['stages'][name] = tool_height_description(robot, plan=plan, **specification)
    except Exception as exc:
        report['stages'][name] = dict(status='description_error', error=str(exc), motion_gate=False)


def move_path_and_capture(*, hub_root, output, arm, camera, authorization,
                          duration_s, waypoint_deltas=None, execute=False,
                          motion_phase='payload', cameras=None, tool_axis=None,
                          preserve_rotation=False, vertical_distance_m=None,
                          lateral_delta=(0.,0.,0.), toward_down_deg=0., yaw_deg=0.,
                          grip_before=None, grip_after=None, point_down=False,
                          level_closing=None, fixture_model=None,
                          waypoint_targets=None, tool_rotations=None,
                          stop_on_contact=False):
    """Current-state Cartesian route, public execution, shared camera receipt.

    Each delta is relative to the measured initial flange, not the previous knot.
    Reuse audit 2026-10-24: find_api found check_path, carry-reviewed-payload and
    reach-reviewed-fixture-pose; existing move_reviewed handles only one goal.
    Extend that adapter and call Arm.plan_path/move_path plus snapshot_all.
    No controller/camera implementation is copied here. Joint-space interpolation
    is not a straight Cartesian sweep; review the full carried object route.
    The returned image requires actual review and does not certify placement.
    Reuse audit2026-11-10: find_api found hub.contact_load and contact_seek.
    Explicit stop_on_contact reuses the former's measured load-rise warning as
    an immediate stop, requested by the operator for withdrawal. Default remains
    warning-only. Payload aperture monitoring stays active; no retry is added.
    An optional tool_axis exposes the existing public pointing argument; omitted
    it preserves the measured axis. This permits reviewed upward withdrawal
    with a small pointing correction, without replaying an old joint pose.
    preserve_rotation forwards the measured full-rotation objective to the same
    public path API; its residual is evidence, not a guarantee between knots.
    waypoint_targets and tool_rotations accept an explicitly registered measured
    Cartesian route. IK always starts at the current state; no saved joints are
    executed. Targets are absolute in this arm's frame and mutually exclusive
    with relative deltas. This is used by reach-reviewed-fixture-pose.

    Reuse audit2026-10-25 found no composition of plan_vertical_translation and
    move_path_and_capture. vertical_distance_m imports the former's extracted
    translation_target; public plan_path/move_path still do all IK/execution.
    This makes explicit pointing hypotheses runtime-relative, without copied
    geometry, joint commands or fixed pose inputs.

    Optional grip_before/grip_after mappings are current trial arguments to
    public Arm.grip (ratio, settle_s, duration_s, expect). No gripper action is
    inferred or inherited. Callers review current finger placement and the
    complete support-to-support route before requesting a combined transfer.
    Instead of ratio, open_remaining_fraction opens that fraction of currently
    available travel: zero retains the measured opening and one requests fully
    open. The aperture is sampled immediately before this grip action, after
    travel for grip_after. The result retains both source state and resolved
    public arguments. Actual images must establish release and support.
    grip_after runs only after the native path returns needs_image_review;
    an interrupted path never opens automatically. This status means executed,
    not verified support. Both grasp and placement still require actual images.
    elapsed_s includes planning, grip, travel, hold and final capture; the
    manipulation timer also includes grip actions, never just trajectory time.
    Reuse audit2026-10-25: find_api found flask-cycles, flask-grasp-and-lift and
    measured_flask_transfer_regrasp. The first restricts its placement to the
    same support height; the others separate carry/release. Extend this native
    route adapter by calling Arm.grip, not copying their controllers/reviewers.
    """
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    report = dict(kind='move_path_and_capture', authorization=authorization,
                  motion_phase=motion_phase, motion_commanded=False, stages={})
    robot, check_path, capture = _path_apis(hub_root, arm, execute)
    stage = 'plan'
    try:
        if point_down and vertical_distance_m is None:
            raise ValueError('point_down requires vertical_distance_m (zero keeps jaw position)')
        for name, options in (('grip_before', grip_before), ('grip_after', grip_after)):
            if options is not None:
                if not isinstance(options, dict) or ('ratio' in options) == ('open_remaining_fraction' in options):
                    raise ValueError(name+' requires ratio or open_remaining_fraction')
                if set(options)-{'ratio', 'open_remaining_fraction', 'settle_s', 'duration_s', 'expect'}:
                    raise ValueError(name+' contains unknown public grip arguments')
                report[name] = dict(options)
        before = robot.state()
        if waypoint_targets is not None and (waypoint_deltas is not None or vertical_distance_m is not None):
            raise ValueError('Choose absolute targets or a relative translation')
        if vertical_distance_m is not None:
            if waypoint_deltas is not None or tool_axis is not None:
                raise ValueError('Choose runtime vertical translation or explicit waypoints/axis')
            if preserve_rotation and (toward_down_deg or yaw_deg or point_down):
                raise ValueError('Choose preserved rotation or a pointing change')
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'cap/cap_rotation'))
            from plan_vertical_translation import translation_target
            target = translation_target(robot, distance_m=vertical_distance_m,
                lateral_delta=lateral_delta, toward_down_deg=toward_down_deg, yaw_deg=yaw_deg,
                point_down=point_down)
            report['translation_target'] = target
            waypoint_deltas = [target['delta_m']]
            if not preserve_rotation:tool_axis = target['tool_axis']
        if level_closing is not None and (preserve_rotation or vertical_distance_m is not None):
            raise ValueError('Level closing takes explicit tool-point waypoints')
        if preserve_rotation and tool_axis is not None:
            raise ValueError('Choose current full rotation or explicit tool axis')
        origin = np.asarray(before['ee_xyz_m'], float)
        if level_closing is not None:
            from hub.pointing import level_closing_settings
            level_closing = level_closing_settings(robot, level_closing)
            if 'point_offset_site_m' in level_closing:
                site = np.asarray(robot._fk_pose(np.asarray(before['q_rad'])).rotation().as_matrix())
                origin += site @ np.asarray(level_closing['point_offset_site_m'])
        points = (np.asarray(waypoint_targets, float) if waypoint_targets is not None
                  else origin+np.asarray(waypoint_deltas, float))
        axis = robot.tool_axis().tolist() if tool_axis is None else np.asarray(tool_axis, float).tolist()
        report.update(before=before, waypoint_deltas_m=waypoint_deltas,
                      waypoints_m=points.tolist(), tool_axis=axis,
                      preserve_rotation=preserve_rotation)
        path_options = ({'level_closing': level_closing} if level_closing is not None else
                        ({'preserve_rotation': True} if preserve_rotation else {'tool_axes': axis}))
        if level_closing is not None and tool_axis is not None:
            path_options['tool_axes'] = axis
        if tool_rotations is not None:
            if preserve_rotation or level_closing is not None or tool_axis is not None:
                raise ValueError('Choose explicit rotations or another orientation objective')
            path_options = {'tool_rotations':tool_rotations}
            report['tool_rotations'] = np.asarray(tool_rotations).tolist()
        report['level_closing'] = level_closing
        tick = time.monotonic()
        plan = robot.plan_path(points, **path_options)
        flange_points = ([stage['flange_m'] for stage in plan['stages']]
                         if level_closing is not None else points.tolist())
        path = check_path(robot, flange_points, camera=camera) if plan['valid'] else {'ok':False}
        report['stages'][stage] = dict(plan=plan, path=path, elapsed_s=time.monotonic()-tick)
        if fixture_model is not None:
            planned_fixture = dict(fixture_model)
            if grip_before is not None:
                resolved_grip, _ = _resolve_grip_arguments(robot, grip_before)
                planned_fixture['opening_ratio'] = resolved_grip['ratio']
            _describe_fixture_tool(robot, planned_fixture, report, 'planned_tool_height', plan=plan)
        report['status'] = 'planned' if plan['valid'] and path['ok'] else 'plan_unavailable'
        _write_receipt(output, report)
        if execute and report['status'] == 'planned':
            manipulation_tick = time.monotonic()
            report.update(manipulation_started_s=time.time(),
                          grasp_confirmed=False, placement_confirmed=False)
            if grip_before is not None:
                stage = 'grip_before'
                _path_grip(robot, grip_before, stage=stage, report=report, output=output)
                if (motion_phase == 'payload' and
                        report['stages'][stage]['result'].get('grasp') == 'closed on nothing'):
                    # Reuse the public grasp verdict, not another width limit.
                    # An approach can intentionally close an empty hand as a
                    # pushing face. Only a payload phase requires attachment.
                    # Restore this call's measured opening and capture the moved
                    # target for a new approach instead of carrying empty.
                    stage = 'empty_grip_reopen'
                    reopen = dict(grip_before, ratio=before['gripper_ratio'])
                    reopen.pop('open_remaining_fraction', None)
                    reopen.pop('expect', None)
                    _path_grip(robot, reopen, stage=stage, report=report, output=output)
                    report.update(status='needs_regrasp',
                        recovery='Empty grip reopened to measured initial aperture; fresh final views require relocalization')
                    return report
            stage = 'motion'
            tick = time.monotonic()
            report.update(motion_commanded=True, started_s=time.time())
            _write_receipt(output, report)
            contact_context = (robot.tabletop_contact(motion_phase, stop_on_contact=True)
                if stop_on_contact else
                robot.tabletop_contact('approach') if motion_phase=='approach' else nullcontext())
            with contact_context as load:
                with (robot.attached_payload() if motion_phase=='payload' else nullcontext()) as attachment:
                    try:
                        moved = robot.move_path(points, duration_s=duration_s, **path_options)
                        report['stages'][stage] = dict(result=moved, elapsed_s=time.monotonic()-tick)
                        report['status'] = moved['status']
                    finally:
                        if attachment is not None: report['attachment_guard'] = attachment.report()
                        if load is not None: report['contact_load'] = load.report()
            if grip_after is not None:
                stage = 'grip_after'
                if moved['status'] == 'needs_image_review':
                    _path_grip(robot, grip_after, stage=stage, report=report, output=output)
                else:
                    report['stages'][stage] = dict(status='not_dispatched',
                        reason='Native path did not complete normally', path_status=moved['status'])
    except Exception as exc:
        report['status'] = stage+'_error'
        report['stages'].setdefault(stage, {}).update(error=f'{type(exc).__name__}: {exc}',
            partial_result=getattr(exc, 'motion_report', None))
    finally:
        if report['motion_commanded'] or report.get('gripper_commanded'):
            try:
                robot.hold()
                report['hold_completed_s'] = time.time()
                report['after'] = robot.state()
                if fixture_model is not None:
                    _describe_fixture_tool(robot, fixture_model, report, 'measured_tool_height')
            except Exception as exc:
                report['hold_error'] = str(exc)
            _write_receipt(output, report)
            tick = time.monotonic()
            try:
                views = capture(arm=arm, cameras=cameras, output=output/'views')
                report['stages']['capture'] = dict(report=views, elapsed_s=time.monotonic()-tick)
            except Exception as exc:
                report['stages']['capture'] = dict(error=str(exc), elapsed_s=time.monotonic()-tick)
        report['elapsed_s'] = time.monotonic()-started
        if 'manipulation_started_s' in report:
            report['manipulation_through_capture_s'] = time.monotonic()-manipulation_tick
        _write_receipt(output, report)
    return report


def move_reviewed(*, hub_root, candidate, output, arm, camera, authorization,
                  contact_label=None, execute=False, self_review=None, duration_s=None,
                  start_recovery_tolerance_deg=.5, planning_margin_m=None,
                  motion_phase='approach', review_empty_escape=False,
                  review_native_contact_box=None):
    """Replan a candidate, optionally move once, and return settled observations."""
    a=SimpleNamespace(**locals())
    for key in ["hub_root","candidate","output","self_review"]:
        value=getattr(a,key)
        if value is not None:setattr(a,key,Path(value))
    a.contact_label=list(a.contact_label or [])
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
    from hub.motion import Arm
    from hub import clearance,identity,leases
    from validate_pose import plan_reviewed_approach as plan_pose,audit_sweep
    from empirical_motion import save_observation
    from settling import wait_capture
    from reviewed_self import reviewed_self
    margin=clearance.DEFAULT_MARGIN_M if a.planning_margin_m is None else a.planning_margin_m
    if not np.isfinite(margin) or margin<=0:raise ValueError('Finite positive planning margin required')
    if a.planning_margin_m is not None and not a.authorization.strip():raise ValueError('Planning-margin review required')
    token=identity.load_token(a.arm);leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    candidate=json.loads(a.candidate.read_text())
    solver=candidate['plan'].get('solver','legacy')
    goal=np.array(candidate['plan']['goal']);axis=candidate.get('tool_axis',candidate['plan']['tool_axis'])
    a.output.mkdir(parents=True,exist_ok=False)
    before=arm.state();plan=plan_pose(arm,goal,axis,duration_s=a.duration_s,solver=solver,
        start_settle_tolerance_rad=np.radians(a.start_recovery_tolerance_deg))
    # Empty_free is the caller's actual-image judgment. Partial supported
    # release leaves an empty hand below 95% opening (trial 834/837); aperture
    # alone cannot classify a payload. Retain measured aperture in before.
    with reviewed_self(arm,a.camera,a.self_review,a.output/'self_review') if a.self_review and clearance.path_check_enabled() else nullcontext():
        path=clearance.check_path(arm,[goal],camera=a.camera,ignore=a.contact_label,margin_m=margin) if plan['valid'] else {'ok':False}
        audit=audit_sweep(arm,plan,a.camera,False,a.contact_label,a.output/'sweep',margin_m=margin) if plan['valid'] else {'ok':False}
    r=dict(before=before,plan=plan,path=path,audit=audit,contact_labels=a.contact_label,
           authorization=a.authorization,motion_commanded=False,runtime_guards_unchanged=True,
           planning_margin_m=margin,default_planning_margin_m=clearance.DEFAULT_MARGIN_M)
    escape_review=False
    if a.review_empty_escape and clearance.path_check_enabled() and plan['valid'] and before['gripper_ratio']>=.95:
        from clearance_retreat import clears_occupied_margin
        if np.linalg.norm(goal-np.array(plan['start_m']))>.08:raise RuntimeError('Escape exceeds 80 mm')
        if set(audit.get('reasons',[]))-{'tool_obstacle_clearance'}:raise RuntimeError('Non-proximity refusal')
        if path['ok']:native_escape=True
        else:
            evidence=Path(path['refusal_evidence']['arrays_path'])
            samples=json.loads(evidence.with_suffix('.json').read_text())['samples']
            native_escape=clears_occupied_margin([s['clearance_m'] for s in samples],path['margin_m'])
        sweep=np.load(audit['evidence']['arrays_path'])
        articulated_escape=audit['ok'] or clears_occupied_margin(sweep['distances'],audit['margin_m']+audit['sampling_allowance_m'])
        escape_review=native_escape and articulated_escape and all(s['inside_workspace'] for s in path['segments'])
        r['empty_escape_review']=dict(native=bool(native_escape),articulated=bool(articulated_escape),accepted=bool(escape_review),
            criterion='Positive initial clearance increases until ordinary margin, then remains clear; no obstacle/cloud/actuator guards changed')
    native_contact_review=False
    if a.review_native_contact_box and not path['ok'] and audit['ok']:
        evidence=Path(path['refusal_evidence']['arrays_path'])
        arrays=np.load(evidence);meta=json.loads(evidence.with_suffix('.json').read_text())
        transform=arrays['transform'];fx,fy,cx,cy=meta['intrinsics']
        x0,y0,x1,y1=a.review_native_contact_box
        reviewed=[]
        for sample in meta['samples']:
            if sample['clearance_m']>=path['margin_m']:continue
            point=(np.array(sample['obstacle_m'])-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
            u,v=point[:2]/point[2]*[fx,fy]+[cx,cy]
            x,y=arrays['rgb'].shape[0]-1-v,u
            if not x0<=x<=x1 or not y0<=y<=y1:raise RuntimeError('Unreviewed native contact point')
            reviewed.append([float(x),float(y)])
        native_contact_review=bool(reviewed) and all(s['inside_workspace'] for s in path['segments'])
        r['native_target_contact_review']=dict(box=a.review_native_contact_box,points=reviewed,
            accepted=native_contact_review,authorization=a.authorization)
    def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    save()
    if plan['valid'] and not audit['ok'] and audit.get('evidence',{}).get('arrays_path'):
        # Keep failure localization in the same workflow; never retry motion here.
        helper=Path(__file__).parents[2]/'see/molmo_er_grasp/inspect_sweep_blockers.py'
        inspection=subprocess.run([sys.executable,str(helper),'--hub-root',str(a.hub_root),
            '--report',str(a.output/'report.json')],capture_output=True,text=True)
        r['blocker_inspection']={'exit_code':inspection.returncode,
            'report':str(a.output/'blockers.json')}
        if inspection.returncode:r['blocker_inspection']['error']=inspection.stderr[-2000:]
        save()
    if a.execute and plan['valid'] and (((path['ok'] or native_contact_review) and audit['ok']) or escape_review):
        if np.max(abs(arm.q()-np.array(plan['start_q'])))>.0015:raise RuntimeError('Pose changed')
        if abs(arm.gripper()-plan['opening_ratio'])>.002:raise RuntimeError('Aperture changed')
        try:
            with (arm.tabletop_contact('approach') if a.motion_phase=='approach' else nullcontext()) as guard:
                try:
                    r['motion_commanded']=True;r['started_s']=time.time();save()
                    with arm.attached_payload() if a.motion_phase=='payload' else nullcontext() as attachment_guard:
                        try:
                            r['result']=arm.move_to(goal,passes=1,tool_axis=axis,duration_s=a.duration_s,solver=solver)
                        finally:
                            if attachment_guard is not None:r['attachment_guard']=attachment_guard.report()
                finally:
                    r['motion_phase']=a.motion_phase
                    r['contact_load']=guard.report() if guard is not None else {'mode':'standard public torque/tracking/workspace/lease guards','motion_phase':a.motion_phase,'review':a.authorization}
        except Exception as exc:r['error']=str(exc)
        finally:
            arm.hold();r['hold_completed_s']=time.time();save()
            pre=arm.state();f,gate=wait_capture(arm,a.camera,after_s=r['hold_completed_s'])
            r['after']=arm.state();r['observation']=save_observation(arm,a.camera,a.output/'observation',a.hub_root,f,gate,pre,r['after'])
            save()
            from hub.multiview import snapshot_all
            try:r['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
            except Exception as exc:r['multiview_error']=str(exc)
            save()
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','output'):p.add_argument('--'+k,type=Path,required=True)
    targets=p.add_mutually_exclusive_group(required=True)
    targets.add_argument('--candidate',type=Path)
    targets.add_argument('--waypoint-deltas',type=Path,help='JSON list of Cartesian offsets relative to current flange')
    p.add_argument('--cameras',nargs='+',help='Required post-path camera set')
    p.add_argument('--tool-axis',type=float,nargs=3,help='Optional reviewed pointing direction for the Cartesian path; default retains measured direction')
    p.add_argument('--preserve-rotation',action='store_true',help='Use current full rotation as the path IK objective; report actual rotation residual')
    p.add_argument('--level-config',type=Path,help='Runtime level-closing path settings; allows pointing to vary and configured joints to stay measured')
    p.add_argument('--record-event',action='store_true',help='Compose path/capture then pause for actual event review; resume via event-review subcommand')
    p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
    p.add_argument('--contact-label',action='append',default=[])
    p.add_argument('--authorization',required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--self-review',type=Path)
    p.add_argument('--duration-s',type=float)
    p.add_argument('--start-recovery-tolerance-deg',type=float,default=.5,
                   help='Reviewed measured start overshoot only; monotonic recovery and in-range target required, maximum2degrees')
    p.add_argument('--planning-margin-m',type=float,
                   help='Explicit reviewed planning buffer, used consistently by native and articulated checks; default is the hub buffer')
    p.add_argument('--motion-phase',choices=['approach','payload','empty_free'],default='approach',help='Payload or visually reviewed empty free-space motion uses standard public guards; contact-search baseline-rise monitor applies only to approach')
    p.add_argument('--review-empty-escape',action='store_true',help='Accept only initially occupied margins with increasing clearance to a clear endpoint; open empty gripper required')
    p.add_argument('--review-native-contact-box',type=float,nargs=4,
                   help='Visually reviewed CW90 target contact region; every native below-margin sample must lie inside it')
    args=vars(p.parse_args())
    deltas=args.pop('waypoint_deltas');cameras=args.pop('cameras');record_event=args.pop('record_event');tool_axis=args.pop('tool_axis')
    preserve_rotation=args.pop('preserve_rotation')
    level_config=args.pop('level_config')
    if deltas is not None:
        if args['duration_s'] is None:p.error('--waypoint-deltas requires --duration-s')
        keys=('hub_root','output','arm','camera','authorization','duration_s','execute','motion_phase')
        function=move_capture_and_mark_event if record_event else move_path_and_capture
        result=function(**{k:args[k] for k in keys},
            waypoint_deltas=json.loads(deltas.read_text()),cameras=cameras,tool_axis=tool_axis,
            preserve_rotation=preserve_rotation,
            **({'level_closing':json.loads(level_config.read_text())} if level_config is not None else {}))
    else:
        if record_event:p.error('--record-event currently requires --waypoint-deltas')
        if tool_axis is not None:p.error('--tool-axis applies to --waypoint-deltas; candidates already include an axis')
        if preserve_rotation:p.error('--preserve-rotation applies to --waypoint-deltas')
        if level_config:p.error('--level-config applies to --waypoint-deltas')
        result=move_reviewed(**args)
    print(json.dumps(result,indent=2))

def event_review_main():
    p=argparse.ArgumentParser(description='Resume event review only; never dispatch movement')
    p.add_argument('--hub-root',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--review',required=True,type=Path)
    a=p.parse_args(sys.argv[2:])
    result=move_capture_and_mark_event(hub_root=a.hub_root,output=a.output,
        resume=True,review=json.loads(a.review.read_text()))
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='event-review':event_review_main()
    else:main()
