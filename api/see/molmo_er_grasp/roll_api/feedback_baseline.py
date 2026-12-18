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
    limits = np.asarray(model.jnt_range[ids], float).copy()
    declared = arm.profile.get('limits', {})
    if 'tool_roll_joint_rad' in declared:
        bound = np.asarray(declared['tool_roll_joint_rad'],float)
        if (bound.shape != (2,) or not np.isfinite(bound).all() or bound[0]>=bound[1]
                or not declared.get('tool_roll_limit_source')):
            _refuse('Invalid verified tool_roll_joint_rad or missing tool_roll_limit_source')
        limits[5,0] = max(limits[5,0],bound[0]); limits[5,1] = min(limits[5,1],bound[1])
    else:
        command = np.asarray(declared.get('joint_position_rad'), float)
        if (command.shape != (6, 2) or not np.isfinite(command).all()
                or np.any(command[:, 0] >= command[:, 1]) or not declared.get('joint_position_source')):
            _refuse('Roll requires verified runtime limits.tool_roll_joint_rad and '
                    'tool_roll_limit_source (or full joint_position_rad/source); '
                    'IK model limits alone are not command limits')
        limits[:, 0] = np.maximum(limits[:, 0], command[:, 0])
        limits[:, 1] = np.minimum(limits[:, 1], command[:, 1])
    if np.any(limits[:, 0] >= limits[:, 1]):
        _refuse('Runtime command and FK joint limits have no valid intersection')
    return offset, limits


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
    actual = np.asarray(arm.q(), float)
    if actual.shape != (6,) or not np.isfinite(actual).all() or np.max(abs(actual-q)) > tolerance:
        _refuse('Arm start state changed after roll planning; replan required')
    measured_ratio = float(arm.gripper())
    if not np.isfinite(measured_ratio) or not 0 <= measured_ratio <= 1 or abs(measured_ratio-ratio) > .01:
        _refuse('Gripper opening changed after roll planning; replan required')
    return actual


def _geometry(arm, angle_deg):
    offset, limits = _capability(arm)
    if not np.isfinite(angle_deg) or not .02 <= abs(np.radians(angle_deg)) <= math.pi:
        raise ValueError('Roll must be finite, at least .02 rad and at most 180 degrees')
    q = np.asarray(arm.q(), float).copy()
    if q.shape != (6,) or not np.isfinite(q).all():
        _refuse('Invalid measured joint state')
    limited = np.asarray(arm.ik.model.jnt_limited)[arm.ik.dof_ids].astype(bool)
    if np.any(q[limited] < limits[limited, 0]) or np.any(q[limited] > limits[limited, 1]):
        _refuse('Measured start lies outside runtime joint limits')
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
    sign = float(np.sign(rotvec[2])); target = q.copy()
    target[5] += np.radians(angle_deg)/sign
    if not limits[5, 0] <= target[5] <= limits[5, 1]:
        _refuse('Requested roll exceeds the runtime sixth-hinge limits')
    desired = r0 @ Rotation.from_euler('z', angle_deg, degrees=True).as_matrix()
    return q, target, r0, desired, jaw, sign


def _sweep(arm, qs, ratio, camera, margin_m, ignore, allow_table_contact, table_point):
    from scipy.spatial import cKDTree
    from hub import clearance, vision
    frame = vision.snapshot(camera)
    if not np.isfinite(frame.unix_s) or not 0 <= frame.age_s < 2:
        _refuse('Roll obstacle frame must be under two seconds old at capture')
    base = clearance.obstacles(arm, camera, ignore, frame=frame, opening_ratio=ratio,
                              allow_table_contact=allow_table_contact, table_point=table_point)
    cloud = np.asarray(base['points'])
    if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud) or not np.isfinite(cloud).all():
        _refuse('No finite obstacle cloud available for roll preflight')
    # Preserve all original surface vertices, with the measured finger opening.
    local = np.vstack(clearance.tool_parts(ratio)); tree = cKDTree(cloud)
    samples, models, origins = [], [], []
    for i, q in enumerate(qs):
        r, origin, _ = _pose(arm, q); world = local @ r.T + origin
        dist, idx = tree.query(world); j = int(np.argmin(dist))
        inside = bool(np.all(origin >= arm.wmin) and np.all(origin <= arm.wmax))
        # Sampling allowance covers rotation between checked orientations; the
        # caller's 20 mm margin remains in addition to this allowance.
        ok = bool(dist[j] >= margin_m + .001 and inside)
        samples.append({'segment': i, 'fraction': i/max(1,len(qs)-1), 'origin_m': origin.tolist(),
                        'min_clearance_m': float(dist[j]), 'closest_obstacle_m': cloud[idx[j]].tolist(),
                        'tool_point_m': world[j].tolist(), 'inside_workspace': inside, 'ok': ok})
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


def _plan_tool_roll(arm, angle_deg, camera, *, margin_m=.02, ignore=None,
                    allow_table_contact=False, table_point=None):
    """Plan positive right-hand mounted-z roll; never dispatches actuator targets."""
    from hub import clearance
    q, target, r0, desired, jaw, sign = _geometry(arm, float(angle_deg))
    if not np.isfinite(margin_m) or margin_m < clearance.DEFAULT_MARGIN_M:
        raise ValueError('Roll margin cannot be smaller than the hub default')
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
    sweep = _sweep(arm, qs, ratio, camera, margin_m, ignore, allow_table_contact, table_point)
    _fresh_start(arm, q, ratio)
    return {'ok': sweep['ok'], 'kind': 'mounted_tool_roll_plan', 'angle_deg': float(angle_deg),
            'start_q_rad': q.tolist(), 'target_q_rad': target.tolist(), 'joint6_roll_sign': sign,
            'jaw_target_m': jaw.tolist(), 'start_rotation': r0.tolist(), 'target_rotation': desired.tolist(),
            'gripper_ratio': ratio, 'sample_count': count, 'sweep': sweep,
            'created_monotonic_s': time.monotonic(), 'hardware_motion': False}


def plan_tool_roll(arm, angle_deg, camera, **options):
    """Plan only; restore the shared FK configuration even after refusal."""
    _capability(arm)  # Disabled arm returns before camera/FK/state work.
    try:
        return _plan_tool_roll(arm, angle_deg, camera, **options)
    finally:
        arm._fk_pose(arm.q())


def roll_tool(arm, angle_deg, camera, *, margin_m=.02, ignore=None,
              allow_table_contact=False, table_point=None, duration_s=2.0):
    """Fresh preflight then guarded <=.14 rad segments; no tracking-stop bypass."""
    if not np.isfinite(duration_s) or duration_s < 1:
        raise ValueError('Segment duration must be finite and at least one second')
    plan = plan_tool_roll(arm, angle_deg, camera, margin_m=margin_m, ignore=ignore,
                          allow_table_contact=allow_table_contact, table_point=table_point)
    if not plan['ok']:
        _refuse('Mounted-tool rotational sweep refused before motion', plan)
    if allow_table_contact and getattr(arm, '_contact_load_guard', None) is None:
        _refuse('Roll with support contact requires active arm.tabletop_contact phase', plan)
    scene_age = time.time()-plan['sweep']['frame_unix_s']
    if not np.isfinite(scene_age) or not 0 <= scene_age <= 15:
        _refuse('Roll scene aged beyond 15 seconds during planning; no dispatch', plan)
    q0 = np.array(plan['start_q_rad']); target = np.array(plan['target_q_rad'])
    jaw = np.array(plan['jaw_target_m']); r0 = np.array(plan['start_rotation'])
    actual = _fresh_start(arm, q0, plan['gripper_ratio']); details=[]
    runtime_step = float(arm.profile.get('limits', {}).get('max_segment_rad', .14))
    if not np.isfinite(runtime_step) or runtime_step < .02:
        _refuse('Runtime segment limit is incompatible with roll tracking', plan)
    max_step = min(.14, runtime_step)
    for _ in range(int(np.ceil(abs(target[5]-q0[5])/.02))+2):
        # Keep q1..q5 targets at the original measured pose, never accumulate drift.
        if np.max(abs(actual[:5]-q0[:5])) > .003:
            _refuse('Held joints changed during tool roll', {'plan': plan, 'segments': details})
        ratio = float(arm.gripper())
        if not np.isfinite(ratio) or not 0 <= ratio <= 1 or abs(ratio-plan['gripper_ratio']) > .01:
            _refuse('Measured finger opening changed during tool roll', {'plan': plan,'segments': details})
        remaining = target[5]-actual[5]
        if abs(remaining) <= JOINT6_ENDPOINT_TOLERANCE_RAD:
            break
        if abs(remaining) < .02:
            _refuse('Roll residual exceeds tolerance but is below tracking deadband', {'plan': plan,'segments': details})
        # Balanced chunks avoid a valid .15 rad roll leaving a deadband .01 rad tail.
        count = max(1, int(np.ceil(abs(remaining)/max_step)))
        command = q0.copy(); command[5] = actual[5]+remaining/count
        before = actual.copy()
        stream = arm._stream(command, duration_s)  # Existing lease, torque and 30 Hz tracking guards.
        actual = np.asarray(arm.q(),float)
        if actual.shape != (6,) or not np.isfinite(actual).all():
            _refuse('Invalid measured feedback during tool roll', {'plan':plan,'segments':details})
        r, _, point = _pose(arm, actual)
        expected = r0 @ Rotation.from_euler('z', plan['joint6_roll_sign']*(command[5]-q0[5])).as_matrix()
        record = {'commanded_q_rad':command.tolist(), 'measured_q_rad':actual.tolist(),
                  'joint6_response_rad':float(actual[5]-before[5]), 'joint6_residual_rad':float(command[5]-actual[5]),
                  'full_orientation_error_deg':_angle(r,expected), 'jaw_error_m':float(np.linalg.norm(point-jaw)),
                  'held_joint_max_error_rad':float(np.max(abs(actual[:5]-q0[:5]))), 'stream':stream}
        record['tolerances'] = {'joint6_endpoint_rad':JOINT6_ENDPOINT_TOLERANCE_RAD,
                                'full_orientation_deg':ORIENTATION_TOLERANCE_DEG,
                                'jaw_position_m':.002,'held_joint_rad':.003}
        record['failed_criteria'] = [name for name, failed in (
            ('joint6_no_response_or_wrong_direction',record['joint6_response_rad']*(command[5]-before[5]) <= 0),
            ('joint6_endpoint_residual',abs(record['joint6_residual_rad']) > JOINT6_ENDPOINT_TOLERANCE_RAD),
            ('full_orientation_residual',record['full_orientation_error_deg'] > ORIENTATION_TOLERANCE_DEG),
            ('jaw_position_residual',record['jaw_error_m'] > .002),
            ('held_joint_drift',record['held_joint_max_error_rad'] > .003)) if failed]
        details.append(record)
        if record['failed_criteria']:
            _refuse('Measured tool roll failed: '+', '.join(record['failed_criteria']),
                    {'plan':plan,'segments':details,'failed_criteria':record['failed_criteria']})
    else:
        _refuse('Roll segment budget exhausted', {'plan':plan,'segments':details})
    r, _, point = _pose(arm, actual)
    final_failed = [name for name, failed in (
        ('final_full_orientation_residual',_angle(r,np.array(plan['target_rotation'])) > ORIENTATION_TOLERANCE_DEG),
        ('final_jaw_position_residual',np.linalg.norm(point-jaw) > .002)) if failed]
    if final_failed:
        _refuse('Final roll failed: '+', '.join(final_failed), {'plan':plan,'segments':details,'failed_criteria':final_failed})
    return {'ok':True,'plan':plan,'segments':details,'final_q_rad':actual.tolist(),
            'final_orientation_error_deg':_angle(r,np.array(plan['target_rotation'])),
            'final_jaw_error_m':float(np.linalg.norm(point-jaw)),'hardware_motion':bool(details)}
