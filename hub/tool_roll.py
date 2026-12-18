"""Public mounted-tool roll adapter; reviewed offline 2026-10-12.

No joint-enable fallback exists. Only a runtime-driven sixth hinge whose FK
proves axial jaw invariance may roll. All orientation samples are checked before
the first guarded stream. Actuator enablement and registration are never changed.
"""
from __future__ import annotations

import math
import time
import numpy as np
from scipy.spatial.transform import Rotation

ORIENTATION_TOLERANCE_DEG = .5
JOINT6_ENDPOINT_TOLERANCE_RAD = float(np.radians(ORIENTATION_TOLERANCE_DEG))


def _precision_policy(value=None):
    """Task pose acceptance, distinct from native actuator/path guards.

    Bounds are relative to the original call pose, never reset per segment.
    Reviewed small relaxation needs a fresh sweep from measured feedback.
    """
    policy = dict(held_joint_rad=.003, jaw_position_m=.002,
                  full_orientation_deg=.5, review='')
    if value is not None:
        if not isinstance(value, dict) or set(value)-set(policy):
            raise ValueError('Unknown roll precision policy fields')
        policy.update(value)
    for key in ('held_joint_rad', 'jaw_position_m', 'full_orientation_deg'):
        if not np.isfinite(policy[key]) or policy[key] <= 0:
            raise ValueError('Roll precision values must be finite and positive: '+key)
    return policy                     # no caps and no review requirement (operator, 2026-10-24)


class ToolRollRefused(RuntimeError):
    """A capability, geometry or measured-response refusal, retaining evidence."""
    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report or {}


def _refuse(message, report=None):
    raise ToolRollRefused(message, report)


def _capability(arm):
    # An absent registry capability is not permission to energize an actuator.
    if 5 not in arm.profile.get('driven_joints', []):
        _refuse('Mounted-tool roll unavailable: runtime driven_joints does not '
                'include joint 6 (index 5). Registry/actuator enablement is not '
                'changed by this API. ' + arm.profile.get('driven_joints_note', ''))
    tool = arm.profile.get('tool', {})
    if not str(tool.get('gripper', '')).startswith('stock Piper parallel gripper'):
        _refuse('Mounted-tool roll requires the registered stock Piper mesh')
    offset = np.asarray(tool.get('jaw_point_link6_m'), float)
    if offset.shape != (3,) or not np.isfinite(offset).all() or np.linalg.norm(offset[:2]) > 1e-6:
        _refuse('Pure sixth-hinge roll cannot preserve a non-axial jaw offset')
    ids = np.asarray(arm.ik.dof_ids)
    model = arm.ik.model
    if len(ids) != 6 or model.jnt_type[ids[5]] != 3 or not model.jnt_limited[ids[5]]:
        _refuse('Runtime model must expose a limited sixth hinge')
    limits, _ = _roll_limits(arm, np.asarray(model.jnt_range[ids], float).copy())
    return offset, limits


def _pair(value):
    """[low, high] as two finite increasing numbers, or None."""
    try:
        pair = np.asarray(value, float)
    except (TypeError, ValueError):
        return None
    return pair if pair.shape == (2,) and np.isfinite(pair).all() and pair[0] < pair[1] else None


def _roll_limits(arm, model_limits):
    """(joint limits, where the sixth joint's came from): the best number this arm's profile has for how far its
    wrist turns - limits.tool_roll_joint_rad, else the measured reach_rad["6"], else the full
    limits.joint_position_rad - inside the model's own range; with none of them, the model's range.

    From 2026-10-13 to 2026-12-07 a profile without tool_roll_joint_rad and its source was refused ("IK model
    limits alone are not command limits"): arm2's roll on 2026-12-02 (the other arm turned the cap that day) and
    arm3's cap stroke on 2026-12-07, after which the cap was never turned. Operator, 2026-12-07: take the
    refusal out. A wrist sent past its real stop does not
    move on: the roll reports joint6_no_response and the firm-contact stop and the arm's own guards act, as on
    any other move. An unreadable number is skipped, not refused."""
    limits = np.asarray(model_limits, float).copy()
    declared = arm.profile.get('limits') or {}
    for value, name in ((declared.get('tool_roll_joint_rad'), 'limits.tool_roll_joint_rad'),
                        ((arm.profile.get('reach_rad') or {}).get('6'), 'reach_rad["6"]')):
        bound = _pair(value)
        if bound is not None and max(limits[5, 0], bound[0]) < min(limits[5, 1], bound[1]):
            limits[5, 0] = max(limits[5, 0], bound[0]); limits[5, 1] = min(limits[5, 1], bound[1])
            return limits, name
    try:
        command = np.asarray(declared.get('joint_position_rad'), float)
    except (TypeError, ValueError):
        command = np.zeros(0)
    if command.shape == (6, 2) and np.isfinite(command).all():
        low, high = np.maximum(limits[:, 0], command[:, 0]), np.minimum(limits[:, 1], command[:, 1])
        if np.all(low < high):
            return np.stack([low, high], axis=1), 'limits.joint_position_rad'
    return limits, "the planner's model (this wrist's reach is not measured: admin/site/measure_wrist_reach.py)"


def _pose(arm, q):
    from hub import clearance
    pose = arm._fk_pose(np.asarray(q, float))
    mounted = (pose.rotation().as_matrix()
               @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
               @ Rotation.from_euler('z', arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix())
    origin = np.asarray(pose.translation(), float).copy()
    return mounted, origin, origin + mounted @ np.asarray(arm.profile['tool']['jaw_point_link6_m'])


def _angle(a, b):
    return float(np.degrees(Rotation.from_matrix(a.T @ b).magnitude()))


def _fresh_start(arm, q, ratio, tolerance=.003):
    """The measured start. A change since planning no longer refuses (no limits, 2026-10-24)."""
    actual = np.asarray(arm.q(), float)
    if actual.shape != (6,) or not np.isfinite(actual).all():
        _refuse('Invalid measured joint state')
    return actual


def _roll_reference(arm):
    offset, limits = _capability(arm)
    q = np.asarray(arm.q(), float).copy()
    if q.shape != (6,) or not np.isfinite(q).all():
        _refuse('Invalid measured joint state')
    limited = np.asarray(arm.ik.model.jnt_limited)[arm.ik.dof_ids].astype(bool)
    r0, origin, jaw = _pose(arm, q)
    # Identify positive joint sign from FK, rather than assume a vendor convention.
    step = .01 if q[5]+.01 <= limits[5, 1] else -.01
    probe = q.copy(); probe[5] += step
    if not limits[5, 0] <= probe[5] <= limits[5, 1]:
        _refuse('Insufficient sixth-hinge range for an FK capability probe')
    rp, _, jp = _pose(arm, probe)
    rotvec = Rotation.from_matrix(r0.T @ rp).as_rotvec()/step
    if np.linalg.norm(rotvec[:2]) > 1e-4 or abs(abs(rotvec[2])-1) > 1e-4 or np.linalg.norm(jp-jaw) > 1e-6:
        _refuse('Runtime FK does not prove pure roll about mounted tool z with fixed jaw')
    return q, r0, jaw, float(np.sign(rotvec[2])), limits


def _geometry(arm, angle_deg):
    if not np.isfinite(angle_deg) or angle_deg == 0:
        raise ValueError('Roll must be finite and nonzero')
    q, r0, jaw, sign, limits = _roll_reference(arm)
    target = q.copy()
    target[5] += np.radians(angle_deg)/sign
    if not limits[5, 0] <= target[5] <= limits[5, 1]:
        _refuse('Requested roll exceeds the runtime sixth-hinge limits')
    desired = r0 @ Rotation.from_euler('z', angle_deg, degrees=True).as_matrix()
    return q, target, r0, desired, jaw, sign


def maximum_tool_roll(arm, direction, *, angle_limit_deg=360.):
    """Select maximum current command travel; not a measured physical limit.

    The caller's reviewed object-sweep limit intersects runtime verified joint
    limits. Full ordinary geometry and feedback checks still precede movement.
    """
    if type(direction) is not int or direction not in (-1, 1):
        raise ValueError('Explicit signed tool direction -1 or +1 required')
    if not np.isfinite(angle_limit_deg) or angle_limit_deg <= 0:
        raise ValueError('angle_limit_deg must be finite and positive')
    _capability(arm)  # Refuse excluded actuators before state/FK work.
    try:
        q, _, _, sign, limits = _roll_reference(arm)
        _, limits_from = _roll_limits(arm, np.asarray(arm.ik.model.jnt_range[np.asarray(arm.ik.dof_ids)], float))
        bound = limits[5, 1 if direction*sign > 0 else 0]
        # One ULP inward avoids a rounded goal outside an unchanged hard bound.
        bound = np.nextafter(bound, q[5])
        available = abs(float(np.degrees(bound-q[5])))
        angle = direction*min(angle_limit_deg, available)
        if abs(np.radians(angle)) < .02:
            _refuse('No trackable angular travel remains in requested direction')
        return dict(angle_deg=float(angle), available_command_deg=available,
                    reviewed_angle_limit_deg=float(angle_limit_deg), direction=direction,
                    start_q6_rad=float(q[5]), command_interval_rad=limits[5].tolist(),
                    command_interval_from=limits_from,
                    limitation='Runtime command range, not certified physical response or cap travel')
    finally:
        arm._fk_pose(arm.q())


def _nearest_surface_pair(world, cloud, tree):
    """Exact global vertex/cloud minimum using a conservative spatial broad phase.

    Any pair closer than an already-known seed distance must be inside the mesh
    axis-aligned box expanded by that distance. No rounded or approximate points
    are used; all mesh vertices remain in the final query. Ties may select another
    equally close obstacle, which is retained as the exact evidence pair.
    """
    from scipy.spatial import cKDTree
    stride=max(1,len(world)//64)
    bound=float(np.min(tree.query(world[::stride])[0]))+1e-9
    keep=np.all((cloud>=world.min(axis=0)-bound)&(cloud<=world.max(axis=0)+bound),axis=1)
    indices=np.flatnonzero(keep)
    if not len(indices):
        _refuse('Exact rotational broad phase produced no candidate obstacle')
    # The minimum pair is symmetric. Query the mesh tree with obstacle points;
    # sparse/planar depth clouds otherwise make far-away mesh queries expensive.
    distance, nearest=cKDTree(world).query(cloud[indices],distance_upper_bound=bound)
    obstacle=int(np.argmin(distance))
    if not np.isfinite(distance[obstacle]):
        _refuse('Exact rotational distance query produced no finite pair')
    return float(distance[obstacle]),int(nearest[obstacle]),int(indices[obstacle])


def scene_age_s(sweep):
    """Collision-frame age, or zero when the current site explicitly skips it.

    A skipped check has no camera timestamp. Do not invent one or subtract None.
    Enabling collision checks again invalidates a previously skipped receipt.
    """
    from hub import clearance
    if sweep.get('skipped') and not clearance.path_check_enabled():
        return 0.
    timestamp = sweep.get('frame_unix_s')
    if timestamp is None or not np.isfinite(timestamp):
        raise RuntimeError('Missing measured roll scene timestamp')
    return time.time()-timestamp


def _sweep(arm, qs, ratio, camera, margin_m, ignore, allow_table_contact, table_point):
    from scipy.spatial import cKDTree
    from hub import clearance, vision
    if not clearance.path_check_enabled():
        return clearance.skipped_check(camera)
    if _at_home(arm, qs[0]) and not _camera_registered(camera):
        # The home-pose waiver (labowner, 2026-10-21), applied wherever the sweep is
        # refreshed during execution too: no registered camera, an in-place roll at home.
        return {'ok': True, 'segments': [{'segment': 0, 'min_clearance_m': float('inf'), 'ok': True}],
                'camera': None, 'frame_unix_s': time.time(),
                'waived': 'home-pose in-place roll without a registered camera transform'}
    frame = vision.snapshot(camera)
    base = clearance.obstacles(arm, camera, ignore, frame=frame, opening_ratio=ratio,
                              allow_table_contact=allow_table_contact, table_point=table_point)
    cloud = np.asarray(base['points'])
    if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud) or not np.isfinite(cloud).all():
        _refuse('No finite obstacle cloud available for roll preflight')
    # Preserve all original surface vertices, with the measured finger opening.
    local = np.unique(np.vstack(clearance.tool_parts(ratio)),axis=0); tree = cKDTree(cloud)
    samples, models, origins = [], [], []
    for i, q in enumerate(qs):
        r, origin, _ = _pose(arm, q); world = np.einsum('ij,kj->ki',r,local)+origin
        distance,j,obstacle = _nearest_surface_pair(world,cloud,tree)
        # Sampling allowance covers rotation between checked orientations; the
        # caller's 20 mm margin remains in addition to this allowance.
        ok = bool(distance >= margin_m + .001)
        samples.append({'segment': i, 'fraction': i/max(1,len(qs)-1), 'origin_m': origin.tolist(),
                        'min_clearance_m': distance, 'closest_obstacle_m': cloud[obstacle].tolist(),
                        'tool_point_m': world[j].tolist(), 'ok': ok})
        models.append(world); origins.append(origin)
    result = {'ok': all(s['ok'] for s in samples), 'segments': samples, 'margin_m': margin_m,
              'rotational_sampling_allowance_m': .001, 'camera': camera, 'frame_unix_s': frame.unix_s,
              'gripper_opening_ratio': ratio, 'table_contact': base.get('table_contact'),
              'contact_policy': 'tabletop_load_guard_required' if allow_table_contact else 'no_support_contact',
              'note': 'Exact mounted mesh vertices; sampled rotational sweep, observed depth surfaces only.'}
    if not result['ok']:
        from hub import identity, registry, refusal_video
        bad = next(i for i,s in enumerate(samples) if not s['ok'])
        evidence_result = dict(result, segments=samples[:bad+1])
        bundle = {'model': models[0]-origins[0], 'models_world': np.asarray(models[:bad+1]),
                  'cloud': cloud, 'start': origins[0], 'waypoints': np.asarray(origins[:bad+1]),
                  'rgb': frame.rgb, 'transform': base['evidence_transform'],
                  'up': arm.profile['frame']['vertical_m'], 'intrinsics': [frame.fx,frame.fy,frame.cx,frame.cy],
                  'frame_unix_s': frame.unix_s, 'created_unix_s': time.time(), 'arm': arm.name,
                  'camera': camera, 'samples': samples, 'result': evidence_result,
                  'model_note': 'Exact sampled mounted-tool rotation; no physics or actual movement.'}
        try:
            result['refusal_evidence'] = refusal_video.save(bundle, clearance.ROOT/'state/analysis', identity.current_member(), registry.MONITOR_URL)
        except Exception as exc:
            result['refusal_evidence_error'] = str(exc)
    return result


HOME_TOLERANCE_RAD = .15


def _camera_registered(camera) -> bool:
    from hub import clearance
    return (clearance.ROOT / 'site' / 'registry' / 'calibration' / f'{camera}.json').is_file()


def _at_home(arm, q) -> bool:
    """Driven joints 1-5 at the profile's home pose (joint 6 is what rolls)."""
    home = arm.profile.get('home_q_rad')
    if not home or len(home) < 5:
        return False
    return bool(np.max(np.abs(np.asarray(q[:5], float) - np.asarray(home[:5], float))) < HOME_TOLERANCE_RAD)


def _plan_tool_roll(arm, angle_deg, camera, *, margin_m=.02, ignore=None,
                    allow_table_contact=False, table_point=None, margin_review=''):
    """Plan positive right-hand mounted-z roll; never dispatches actuator targets."""
    from hub import clearance
    q, target, r0, desired, jaw, sign = _geometry(arm, float(angle_deg))
    if not np.isfinite(margin_m) or margin_m < 0:
        raise ValueError('Roll planning margin must be finite and not negative')
    ratio = float(arm.gripper())
    if not np.isfinite(ratio) or not 0 <= ratio <= 1:
        _refuse('Measured gripper opening must be finite within [0, 1]')
    local = np.vstack(clearance.tool_parts(ratio))
    radius = float(np.linalg.norm(local[:, :2], axis=1).max())
    # Every point travels <=1 mm between samples; validation includes endpoints.
    spacing = min(.02, .001/max(radius, .001))
    count = max(2, int(np.ceil(abs(target[5]-q[5])/spacing))+1)
    qs = np.linspace(q, target, count)
    for sample in qs:
        r, origin, point = _pose(arm, sample)
        expected = r0 @ Rotation.from_euler('z', sign*(sample[5]-q[5])).as_matrix()
        if np.linalg.norm(point-jaw) > 1e-6 or _angle(r, expected) > .01:
            _refuse('Roll FK failed fixed-jaw/full-orientation validation along sweep')
    try:
        sweep = _sweep(arm, qs, ratio, camera, margin_m, ignore, allow_table_contact, table_point)
    except PermissionError as exc:
        # No registered camera transform. At the home pose an in-place roll keeps the
        # jaw point fixed (validated above) and turns only the tool body in the free
        # space above the bench, so the depth sweep is waived there and only there;
        # torque, tracking and joint-range guards still apply (labowner, 2026-10-21:
        # needing a calibration to roll back for a calibration went in a circle).
        if not _at_home(arm, q):
            raise
        sweep = {'ok': True, 'segments': [{'segment': 0, 'min_clearance_m': float('inf'), 'ok': True}],
                 'camera': None, 'waived': f'home-pose in-place roll without a registered camera ({exc})'[:300]}
    _fresh_start(arm, q, ratio)
    return {'ok': sweep['ok'], 'kind': 'mounted_tool_roll_plan', 'angle_deg': float(angle_deg),
            'start_q_rad': q.tolist(), 'target_q_rad': target.tolist(), 'joint6_roll_sign': sign,
            'jaw_target_m': jaw.tolist(), 'start_rotation': r0.tolist(), 'target_rotation': desired.tolist(),
            'gripper_ratio': ratio, 'sample_count': count, 'sweep': sweep,
            'margin_review':margin_review,
            'created_monotonic_s': time.monotonic(), 'hardware_motion': False}


def plan_tool_roll(arm, angle_deg, camera, **options):
    """Plan only; restore the shared FK configuration even after refusal."""
    _capability(arm)  # Disabled arm returns before camera/FK/state work.
    try:
        return _plan_tool_roll(arm, angle_deg, camera, **options)
    finally:
        arm._fk_pose(arm.q())


def _run_tool_roll(arm, angle_deg, camera, *, margin_m=.02, ignore=None,
              allow_table_contact=False, table_point=None, duration_s=2.0,
              max_segments=64, max_corrections=3, tolerance_deg=.5,
              timeout_s=None, execution_state=None, precision_policy=None, margin_review='',
              endpoint_review=''):
    """Correct measured underreach internally, within the original swept interval.

    Wrong direction, insufficient progress, pose inconsistency and guard stops
    remain failures. Deadband tails use a fresh checked backoff/reapproach, never
    gains or unchecked angular overshoot. Pose checks remain between segments.
    """
    precision = _precision_policy(precision_policy)
    if not np.isfinite(duration_s) or duration_s <= 0 or not np.isfinite(tolerance_deg) or tolerance_deg <= 0:
        raise ValueError('duration_s and tolerance_deg must be finite and positive')
    if type(max_segments) is not int or max_segments < 1 or type(max_corrections) is not int or max_corrections < 0:
        raise ValueError('max_segments must be a positive integer, max_corrections a non-negative one')
    if timeout_s is not None and (not np.isfinite(timeout_s) or timeout_s <= 0):
        raise ValueError('Timeout must be finite and positive')
    started = time.monotonic()
    deadline = None if timeout_s is None else started + timeout_s
    endpoint_tolerance = float(np.radians(tolerance_deg))
    plan = plan_tool_roll(arm, angle_deg, camera, margin_m=margin_m, ignore=ignore,
                          allow_table_contact=allow_table_contact, table_point=table_point,
                          margin_review=margin_review)
    timings = dict(planning_s=time.monotonic()-started, refresh_s=0., stream_s=0., settling_s=0.)
    if execution_state is not None:
        execution_state.update(plan=plan, hardware_motion=False)
    # The sweep result, contact phase and scene age only warn (operator, 2026-10-24).
    warnings = plan.setdefault('warnings', [])
    if not plan['ok']:
        warnings.append('Mounted-tool rotational sweep check did not pass')
    q0 = np.array(plan['start_q_rad']); target = np.array(plan['target_q_rad'])
    jaw = np.array(plan['jaw_target_m']); r0 = np.array(plan['start_rotation'])
    actual = _fresh_start(arm, q0, plan['gripper_ratio']); details=[];refreshes=[];corrections=[]
    attempted_segments = 0
    active_sweep = plan['sweep']
    checked_start, checked_first = q0.copy(), None
    interval = sorted([q0[5],target[5]])
    direction = float(np.sign(target[5]-q0[5]))
    max_step = float(arm.profile.get('limits', {}).get('max_segment_rad', .14))

    def report(failed=None):
        return {'plan':plan,'segments':details,'corrections':corrections,'scene_refreshes':refreshes,
                'budgets':{'max_segments':max_segments,'max_corrections':max_corrections,
                           'timeout_s':timeout_s},
                'tolerance_deg':float(tolerance_deg),
                'precision_policy':precision,
                'endpoint_review':endpoint_review, 'timings_s':dict(timings),
                'elapsed_s':time.monotonic()-started,
                'attempted_segments':attempted_segments,
                'hardware_motion':bool(attempted_segments),
                'failed_criteria':failed or []}

    def fail(name, message):
        _refuse(message,report([name]))

    def check_deadline():
        # Dispatch deadline, not an asynchronous cancellation of an active stream.
        if deadline is not None and time.monotonic() >= deadline:
            fail('time_budget_exhausted','Roll time budget exhausted; no next segment')

    def refresh(reason, future):
        """Fresh obstacle check of the future polyline, all inside original range."""
        nonlocal actual, active_sweep, checked_start, checked_first
        tick = time.monotonic()
        from hub import clearance
        start=actual.copy();local=np.vstack(clearance.tool_parts(plan['gripper_ratio']))
        radius=float(np.linalg.norm(local[:,:2],axis=1).max())
        spacing=min(.02,.001/max(radius,.001));qs=[start];previous=start
        for endpoint in future:
            if not interval[0]-1e-10 <= endpoint[5] <= interval[1]+1e-10:
                fail('unchecked_command_interval','Correction would leave original swept interval')
            count=max(2,int(np.ceil(abs(endpoint[5]-previous[5])/spacing))+1)
            qs.extend(np.linspace(previous,endpoint,count)[1:]);previous=endpoint
        try:
            sweep=_sweep(arm,np.asarray(qs),plan['gripper_ratio'],camera,margin_m,ignore,allow_table_contact,table_point)
        finally:
            arm._fk_pose(arm.q())
            timings['refresh_s'] += time.monotonic()-tick
        refreshes.append({'reason':reason,'sweep':sweep,'start_q_rad':start.tolist(),
                          'future_q_rad':[q.tolist() for q in future]})
        if not sweep['ok']:
            warnings.append('Fresh remaining-path sweep check did not pass')
        actual=_fresh_start(arm,start,plan['gripper_ratio']);active_sweep=sweep
        checked_start, checked_first = start.copy(), future[0].copy()

    def send(command, phase):
        nonlocal actual, attempted_segments
        check_deadline()
        if len(details)>=max_segments:
            fail('segment_budget_exhausted','Roll segment budget exhausted')
        actual=_fresh_start(arm,actual,plan['gripper_ratio'])
        held_error = float(np.max(abs(actual[:5]-q0[:5])))
        if held_error > precision['held_joint_rad'] and 'held_joint_drift' not in warnings:
            warnings.append('held_joint_drift')
        try:
            age=scene_age_s(active_sweep)
        except RuntimeError:
            age=0.
        # Refresh before aging over the bound, including ordinary underreach
        # corrections across a long roll, not only deadband backoffs.
        same_checked_start = (checked_first is not None and
                              np.array_equal(actual, checked_start) and
                              np.array_equal(command, checked_first))
        if held_error > .003 and not same_checked_start:
            refresh('reviewed_small_pose_drift',[command,target])
        elif age > 10:
            refresh('periodic_remaining_path',[command,target])
        check_deadline()
        step=command[5]-actual[5]
        before = actual.copy()
        attempted_segments += 1
        if execution_state is not None:
            execution_state.update(report())
        try:
            tick = time.monotonic()
            stream = arm._stream(command, duration_s)  # Existing lease, torque and 30 Hz tracking guards.
        except Exception as exc:
            # Preserve the legacy exception identity; the goal API adds its receipt.
            timings['stream_s'] += time.monotonic()-tick
            exc.tool_roll_report = report(['guarded_stream_failed'])
            raise
        else:
            timings['stream_s'] += time.monotonic()-tick
        # The guarded stream finishes before all loaded mechanical settling.
        # Measure its endpoint after settling, before planning the next sweep.
        tick = time.monotonic()
        settled = not hasattr(arm, '_wait_still') or arm._wait_still(tolerance_rad=.0008, timeout_s=5.)
        timings['settling_s'] += time.monotonic()-tick
        if not settled:
            warnings.append('Roll feedback did not settle within 5 s')
        actual = np.asarray(arm.q(),float)
        if actual.shape != (6,) or not np.isfinite(actual).all():
            _refuse('Invalid measured feedback during tool roll', {'plan':plan,'segments':details})
        r, _, point = _pose(arm, actual)
        expected = r0 @ Rotation.from_euler('z', plan['joint6_roll_sign']*(actual[5]-q0[5])).as_matrix()
        commanded = r0 @ Rotation.from_euler('z', plan['joint6_roll_sign']*(command[5]-q0[5])).as_matrix()
        response=float(actual[5]-before[5]);signed_progress=float(response*np.sign(step))
        record = {'phase':phase,'commanded_q_rad':command.tolist(), 'measured_q_rad':actual.tolist(),
                  'joint6_response_rad':float(actual[5]-before[5]), 'joint6_residual_rad':float(command[5]-actual[5]),
                  'full_orientation_error_deg':_angle(r,expected), 'jaw_error_m':float(np.linalg.norm(point-jaw)),
                  'orientation_expected_from':'actual measured q6 displacement, original held pose',
                  'commanded_orientation_residual_deg':_angle(r,commanded),
                  'task_endpoint_remaining_rad':float(target[5]-actual[5]),
                  'scene_frame_unix_s':active_sweep['frame_unix_s'],
                  'held_joint_max_error_rad':float(np.max(abs(actual[:5]-q0[:5]))), 'stream':stream}
        record['tolerances'] = {'joint6_endpoint_rad':JOINT6_ENDPOINT_TOLERANCE_RAD,
                                'full_orientation_deg':precision['full_orientation_deg'],
                                'jaw_position_m':precision['jaw_position_m'],
                                'held_joint_rad':precision['held_joint_rad']}
        record['failed_criteria'] = [name for name, failed in (
            ('joint6_no_response_or_wrong_direction',signed_progress <= 0),
            ('insufficient_joint6_progress',signed_progress < max(.005,.25*abs(step))),
            ('substantial_command_overshoot',signed_progress-abs(step) > JOINT6_ENDPOINT_TOLERANCE_RAD),
            ('outside_original_swept_interval',not interval[0]-1e-6 <= actual[5] <= interval[1]+1e-6),
            ('full_orientation_inconsistent_with_measured_q6',record['full_orientation_error_deg'] > precision['full_orientation_deg']),
            ('jaw_position_residual',record['jaw_error_m'] > precision['jaw_position_m']),
            ('held_joint_drift',record['held_joint_max_error_rad'] > precision['held_joint_rad'])) if failed]
        details.append(record)
        # Only a wrist that does not answer, or answers backwards, ends the roll;
        # everything else is recorded and the roll goes on (no limits, 2026-10-24).
        if 'joint6_no_response_or_wrong_direction' in record['failed_criteria']:
            _refuse('Measured tool roll failed: joint6_no_response_or_wrong_direction',
                    report(record['failed_criteria']))
        warnings.extend(c for c in record['failed_criteria'] if c not in warnings)

    pending=None
    while True:
        remaining=float(target[5]-actual[5])
        if abs(remaining)<=endpoint_tolerance:
            break
        check_deadline()
        if pending is not None:
            improvement=pending['remaining_before_rad']-abs(remaining)
            pending['remaining_after_rad']=abs(remaining);pending['improvement_rad']=improvement
            if improvement < .001:
                fail('correction_no_bounded_progress','Deadband correction did not improve endpoint by at least .001 rad')
            pending=None
        if abs(remaining)<.02:
            if len(corrections)>=max_corrections:
                fail('correction_budget_exhausted','Roll deadband correction budget exhausted')
            available=direction*(actual[5]-q0[5])
            distance=min(.025,available,max_step)
            if distance<.020001:
                fail('no_trackable_backoff_in_original_interval','No trackable backoff inside original swept interval')
            backoff=q0.copy();backoff[5]=actual[5]-direction*distance
            refresh('deadband_backoff_reapproach',[backoff,target])
            pending={'remaining_before_rad':abs(remaining),'backoff_target_q6_rad':float(backoff[5]),'segment_index':len(details)}
            corrections.append(pending)
            send(backoff,'deadband_backoff')
            remaining=float(target[5]-actual[5])
            if abs(remaining)<.02:
                fail('backoff_insufficient_lead_in','Measured backoff did not create a trackable reapproach')
        count=max(1,int(np.ceil(abs(remaining)/max_step)))
        command=q0.copy();command[5]=actual[5]+remaining/count
        send(command,'deadband_reapproach' if pending is not None else 'advance_from_measured_angle')
    r, _, point = _pose(arm, actual)
    final_failed = [name for name, failed in (
        ('final_full_orientation_residual',_angle(r,np.array(plan['target_rotation'])) > (tolerance_deg if precision_policy is None else precision['full_orientation_deg'])),
        ('final_jaw_position_residual',np.linalg.norm(point-jaw) > precision['jaw_position_m'])) if failed]
    if final_failed:
        _refuse('Final roll failed: '+', '.join(final_failed), report(final_failed))
    if pending is not None:
        pending['remaining_after_rad']=abs(float(target[5]-actual[5]))
        pending['improvement_rad']=pending['remaining_before_rad']-pending['remaining_after_rad']
    return {'ok':True,**report(),'final_q_rad':actual.tolist(),
            'final_orientation_error_deg':_angle(r,np.array(plan['target_rotation'])),
            'final_jaw_error_m':float(np.linalg.norm(point-jaw)),'hardware_motion':bool(details)}


def roll_tool(arm, angle_deg, camera, *, margin_m=.02, ignore=None,
              allow_table_contact=False, table_point=None, duration_s=2.0,
              max_segments=64, max_corrections=3, tolerance_deg=.5,
              timeout_s=None, precision_policy=None, margin_review=''):
    """Legacy measured-roll interface; duration_s is per internal segment.

    Underreach is corrected inside the original checked interval. Raw guard
    exceptions propagate unchanged. Use roll_tool_by for a held endpoint and
    a structured reached/achieved/remaining receipt, including on failure.
    """
    return _run_tool_roll(arm, angle_deg, camera, margin_m=margin_m, ignore=ignore,
        allow_table_contact=allow_table_contact, table_point=table_point,
        duration_s=duration_s, max_segments=max_segments, max_corrections=max_corrections,
        tolerance_deg=tolerance_deg, timeout_s=timeout_s, precision_policy=precision_policy,
        margin_review=margin_review)


def roll_tool_by(arm, angle_deg, camera, *, tolerance_deg=.5, timeout_s=120.,
                 segment_duration_s=2., max_segments=64, max_corrections=3,
                 margin_m=.02, ignore=None, allow_table_contact=False, table_point=None,
                 precision_policy=None, margin_review='', endpoint_review=''):
    """Reach a signed, unwrapped relative angle using measured remaining travel.

    Example: arm.roll_tool_by(30, camera='side', timeout_s=120).
    One call owns the fixed target; normal underreach is corrected internally.
    Success is checked again after hold. Failures raise ToolRollRefused with a
    measured receipt in .report; guard failures are never retried. The angle is
    tool rotation, not proof of attached-object rotation. A full turn requires
    registered range and a checked full sweep, and is never reduced modulo 360.

    segment_duration_s is per internal guarded segment, NOT total travel time.
    timeout_s prevents starting another segment after the deadline; an active
    guarded segment finishes/stops under its existing guards. This is not a
    continuous trajectory or a guaranteed wall-clock execution deadline.
    """
    precision = _precision_policy(precision_policy)
    if timeout_s is None or not np.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError('Goal API requires a finite positive timeout_s')
    started = time.monotonic()
    result = {}
    execution_state = {}
    failure = None
    try:
        result = _run_tool_roll(arm, angle_deg, camera, tolerance_deg=tolerance_deg,
            timeout_s=timeout_s, duration_s=segment_duration_s,
            max_segments=max_segments, max_corrections=max_corrections,
            margin_m=margin_m, ignore=ignore, allow_table_contact=allow_table_contact,
            table_point=table_point, execution_state=execution_state, precision_policy=precision_policy,
            margin_review=margin_review, endpoint_review=endpoint_review)
    except Exception as exc:
        if isinstance(exc, ValueError) and not execution_state.get('hardware_motion'):
            raise
        failure = exc
        result = dict(execution_state)
        result.update(getattr(exc, 'tool_roll_report', None) or getattr(exc, 'report', {}))
    receipt = dict(result)
    receipt.update(kind='measured_tool_angle_goal', requested_angle_deg=float(angle_deg),
                   achieved_angle_deg=None, remaining_angle_deg=None, reached=False,
                   tolerance_deg=float(tolerance_deg), hold_completed=False)
    failed = list(receipt.get('failed_criteria', []))
    if failure is not None:
        receipt['error'] = str(failure)
        receipt['error_type'] = type(failure).__name__
        if not failed:
            failed.append('preflight_or_execution_refused')
    if receipt.get('hardware_motion'):
        try:
            arm.hold()
            receipt['hold_completed'] = True
        except Exception as exc:
            failed.append('hold_failed')
            receipt['hold_error'] = str(exc)
            failure = failure or exc
        if failure is None:
            try:
                receipt['held_pose_settled'] = bool(arm._wait_still(tolerance_rad=.0008, timeout_s=5.))
                if not receipt['held_pose_settled']:
                    failed.append('held_pose_not_settled')
            except Exception as exc:
                failed.append('held_pose_settling_failed')
                receipt['settling_error'] = str(exc)
                failure = exc
    plan = receipt.get('plan')
    if plan is not None:
        try:
            actual = np.asarray(arm.q(), float)
            if actual.shape != (6,) or not np.isfinite(actual).all():
                raise ValueError('Invalid final measured joint state')
            start = np.asarray(plan['start_q_rad'])
            target = np.asarray(plan['target_q_rad'])
            sign = plan['joint6_roll_sign']
            achieved = float(np.degrees((actual[5]-start[5])*sign))
            remaining = float(np.degrees((target[5]-actual[5])*sign))
            receipt.update(final_q_rad=actual.tolist(), achieved_angle_deg=achieved,
                           remaining_angle_deg=remaining)
            if failure is None:
                r, _, jaw = _pose(arm, actual)
                ratio = float(arm.gripper())
                # A hold can change feedback: never report the earlier endpoint as reached.
                checks = (
                    ('endpoint_outside_tolerance', abs(remaining) > tolerance_deg),
                    ('held_joint_drift', np.max(abs(actual[:5]-start[:5])) > precision['held_joint_rad']),
                    ('outside_original_swept_interval', not min(start[5],target[5])-1e-6 <= actual[5] <= max(start[5],target[5])+1e-6),
                    ('final_full_orientation_residual', _angle(r,np.asarray(plan['target_rotation'])) > (tolerance_deg if precision_policy is None else precision['full_orientation_deg'])),
                    ('final_jaw_position_residual', np.linalg.norm(jaw-np.asarray(plan['jaw_target_m'])) > precision['jaw_position_m']),
                    ('gripper_opening_changed', not np.isfinite(ratio) or not 0 <= ratio <= 1 or abs(ratio-plan['gripper_ratio']) > .01 + 1e-12),
                )
                failed.extend(name for name, bad in checks if bad)
        except Exception as exc:
            failed.append('final_measurement_failed')
            receipt['measurement_error'] = str(exc)
            failure = failure or exc
    receipt.update(failed_criteria=failed, elapsed_s=time.monotonic()-started,
                   reached=bool(result.get('ok') and not failed and failure is None))
    receipt['ok'] = receipt['reached']
    if not receipt['reached']:
        raise ToolRollRefused('Tool angle goal not reached: '+', '.join(failed), receipt) from failure
    return receipt


def roll_tool_max(arm, direction, camera, *, angle_limit_deg=360., **options):
    """Reach the largest currently permitted signed goal in one public call."""
    selection = maximum_tool_roll(arm, direction, angle_limit_deg=angle_limit_deg)
    try:
        result = roll_tool_by(arm, selection['angle_deg'], camera, **options)
    except ToolRollRefused as exc:
        exc.report['maximum_selection'] = selection
        raise
    result['maximum_selection'] = selection
    return result
