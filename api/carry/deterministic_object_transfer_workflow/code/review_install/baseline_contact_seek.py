"""Bounded public contact-search prototype, first reviewed 2026-10-12.

Stops on a sustained SIGNED torque change, including motor unloading. This is
a load-event detector, NOT a calibrated force sensor or proof of table contact.
Runtime surface geometry and progress qualify a candidate only. Native torque,
tracking, workspace, lease, stop, and finally/hold behavior remain in force.
The existing free-motion envelope is a conservative threshold hypothesis: it
does not compensate gravity/friction and may miss very light contact.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path

import numpy as np


class ContactSeekRefused(RuntimeError):
    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report or {}


class LoadEventStop(RuntimeError):
    """Internal event; caught only after native executor cleanup succeeds."""


def vector(value, size=6):
    value = np.asarray(value, float)
    if value.shape != (size,) or not np.isfinite(value).all():
        raise ValueError(f'Expected finite vector of length {size}')
    return value


class SignedLoadDetector:
    """Two-sided signed residual, same joint/sign sustained for a real dwell.

Host observation timestamps are not independent sensor timestamps. The detector
does not infer force in newtons, identify the touched object, or adapt its
baseline during descent (which could erase a gradual contact).
"""
    def __init__(self, motion_envelope_Nm, dwell_s=.10):
        self.envelope = vector(motion_envelope_Nm)
        if np.any(self.envelope <= 0) or not math.isfinite(dwell_s) or dwell_s < .1:
            raise ValueError('Positive measured envelope and >=100 ms dwell required')
        self.dwell = dwell_s
        self.baseline = []
        self.reference = self.threshold = None
        self.since = np.full(6, np.nan)
        self.sign = np.zeros(6)
        self.last_time = None
        self.event = None
        self.peak = np.zeros(6)
        self.pre_gain_reference = self.pre_gain_threshold = None
        self.motion_baseline = None

    def add_baseline(self, tau):
        if self.reference is not None:
            raise RuntimeError('Baseline already frozen')
        self.baseline.append(vector(tau).copy())

    def freeze(self):
        if len(self.baseline) < 30:
            raise RuntimeError('At least 30 baseline observations required')
        values = np.asarray(self.baseline)
        self.reference = np.median(values, axis=0)
        noise = 1.4826*np.median(abs(values-self.reference), axis=0)
        # A heuristic bound, deliberately NOT advertised as calibrated sensitivity.
        self.threshold = np.maximum(self.envelope, 6*noise)
        self.pre_gain_reference = self.reference.copy()
        self.pre_gain_threshold = self.threshold.copy()

    def use_motion_baseline(self, records):
        """Freeze a second stationary reference before any trajectory sample.

Caller must establish a clear starting pose; this cannot discover or subtract an
unknown existing support load. Never updates a reference while descending.
"""
        if self.reference is None or self.last_time is not None or self.motion_baseline is not None:
            raise RuntimeError('Motion baseline must follow initial baseline and precede all motion observations')
        if len(records) < 30:
            raise RuntimeError('At least 30 guarded motion-gain baseline observations required')
        values = np.asarray([vector(r['torque_Nm']) for r in records])
        reference = np.median(values,axis=0)
        noise = 1.4826*np.median(abs(values-reference),axis=0)
        elapsed = records[-1]['monotonic_s']-records[0]['monotonic_s']
        if not np.isfinite(elapsed) or elapsed < .9:
            raise RuntimeError('Motion baseline needs at least 0.9 seconds of host observations')
        self.reference = reference
        # Retain previous thresholds; measured added noise may only increase them.
        self.threshold = np.maximum(self.pre_gain_threshold,6*noise)
        self.motion_baseline = {'samples':len(records),'host_span_s':float(elapsed),
            'signed_Nm':reference.tolist(),
            'delta_from_pre_gain_Nm':(reference-self.pre_gain_reference).tolist(),
            'noise_MAD_sigma_Nm':noise.tolist(),
            'reference_frozen_before_trajectory':True}

    def observe(self, tau, now):
        if self.reference is None:
            raise RuntimeError('Missing frozen signed baseline')
        if not math.isfinite(now) or (self.last_time is not None and now < self.last_time):
            raise RuntimeError('Invalid observation clock')
        if self.last_time is not None and now-self.last_time > .2:
            self.since[:] = np.nan
            self.sign[:] = 0
        self.last_time = now
        delta = vector(tau)-self.reference
        self.peak = np.maximum(self.peak, abs(delta))
        signs = np.where(abs(delta) > self.threshold, np.sign(delta), 0)
        for i in range(6):
            if signs[i] == 0:
                self.since[i] = np.nan
            elif signs[i] != self.sign[i] or np.isnan(self.since[i]):
                self.since[i] = now
            self.sign[i] = signs[i]
        indices = np.flatnonzero(np.isfinite(self.since) & (now-self.since >= self.dwell))
        if len(indices):
            self.event = {'signed_delta_Nm': delta.tolist(), 'joint_indices': indices.tolist(),
                          'host_monotonic_s': now, 'minimum_dwell_s': self.dwell}
        return self.event

    def report(self):
        return {'baseline_samples': len(self.baseline),
                'baseline_signed_Nm': None if self.reference is None else self.reference.tolist(),
                'threshold_Nm': None if self.threshold is None else self.threshold.tolist(),
                'peak_absolute_signed_change_Nm': self.peak.tolist(), 'event': self.event,
                'reference_kind': 'stationary_motion_gains' if self.motion_baseline else 'stationary_pre_gain',
                'pre_gain_baseline_signed_Nm': None if self.pre_gain_reference is None else self.pre_gain_reference.tolist(),
                'pre_gain_threshold_Nm': None if self.pre_gain_threshold is None else self.pre_gain_threshold.tolist(),
                'motion_gain_baseline': self.motion_baseline,
                'threshold_status': 'hypothesis_from_runtime_free_motion_envelope_and_stationary_noise',
                'gravity_friction_compensated': False, 'calibrated_contact_force_N': None,
                'sensor_timestamps_available': False, 'table_contact_confirmed': False}


def monitored_executor(base, detector, supervisor, check_stop, torque_limits=None,
                       motion_gain_baseline=False):
    """Preserve native fault precedence, then stop through native finally cleanup."""
    class ContactExecutor(base):
        def record(self, **data):
            super().record(**data)
            if data.get('phase') == 'baseline':
                check_stop()
                detector.add_baseline(data['torque_Nm'])
            if data.get('phase') == 'plan':
                detector.freeze()
            if motion_gain_baseline and data.get('phase') == 'mit_refresh_sent' and data.get('stage') == 'before_segment':
                self._motion_baseline_pending = True

        def hold(self):
            held = super().hold()
            if getattr(self, '_motion_baseline_pending', False):
                # This native hold follows the final MIT refresh, before its
                # start-displacement check AND before the streaming deadline.
                # Clear first so execute's finally hold cannot reenter on fault.
                self._motion_baseline_pending = False
                self._motion_baseline_records = []
                self._motion_baseline_anchor = np.asarray(held,float).copy()
                check_stop()
                super().monitored_wait(1.2,held,'motion_baseline')
                detector.use_motion_baseline(self._motion_baseline_records)
                self.record(phase='motion_baseline_frozen',**detector.motion_baseline)
                check_stop()
            return held

        def observe(self, command, phase):
            check_stop()
            if torque_limits is not None:
                self.torque_limit = np.minimum(self.torque_limit, vector(torque_limits))
            # Native torque/tracking fault must win on the exact trigger sample.
            q = super().observe(command, phase)
            record = self.records[-1]
            supervisor(q, command, phase)
            if phase == 'motion_baseline':
                if np.max(abs(q-self._motion_baseline_anchor)) > .001:
                    raise RuntimeError('Arm moved during motion-gain stationary baseline')
                self._motion_baseline_records.append({'torque_Nm':record['torque_Nm'],
                                                      'monotonic_s':time.monotonic()})
            if phase in ('pre_step', 'step', 'final_settle'):
                event = detector.observe(record['torque_Nm'], time.monotonic())
                if event:
                    check_stop()
                    raise LoadEventStop('Sustained signed load change; contact identity unconfirmed')
            return q
    return ContactExecutor


def assess_held_load(detector_report, stop_state, held_states):
    """Readback evidence only: relaxation cannot prove absence of contact.

    A motor-gain transition can cause a moving load event which disappears at
    unchanged pose. Persistent load likewise cannot identify the touched object.
    No force estimate, automatic restart, or threshold tuning is performed.
    """
    if not held_states or not detector_report.get('event'):
        raise ValueError('A load event and held-state observations are required')
    # Final native cleanup uses holding gains; preserve the original pre-gain
    # comparison rather than comparing against the new motion-gain reference.
    reference = vector(detector_report.get('pre_gain_baseline_signed_Nm') or detector_report['baseline_signed_Nm'])
    threshold = vector(detector_report.get('pre_gain_threshold_Nm') or detector_report['threshold_Nm'])
    stop_q = vector(stop_state['q_rad'])
    torques = np.asarray([vector(s['torque_Nm']) for s in held_states])
    residual = np.median(torques[-min(10,len(torques)):],axis=0)-reference
    drift = max(float(np.max(abs(vector(s['q_rad'])-stop_q))) for s in held_states)
    opening_drift = max(abs(float(s['gripper_ratio'])-float(stop_state['gripper_ratio'])) for s in held_states)
    stationary = drift <= .001 and opening_drift <= .002
    event = detector_report['event']
    indices = np.asarray(event['joint_indices'],dtype=int)
    same_sign = np.sign(residual[indices]) == np.sign(vector(event['signed_delta_Nm'])[indices])
    persistent = bool(np.any((abs(residual[indices]) > threshold[indices]) & same_sign))
    classification = ('pose_changed_unresolved' if not stationary else
                      'load_persists_identity_unresolved' if persistent else
                      'load_relaxed_contact_unresolved')
    return {'classification': classification, 'observations': len(held_states),
            'stationary': stationary, 'max_joint_change_rad': drift,
            'max_opening_ratio_change': opening_drift,
            'held_signed_residual_Nm': residual.tolist(),
            'comparison_reference': 'stationary_pre_gain',
            'same_sign_event_load_persists': persistent,
            'sensor_timestamps_available': False,
            'table_contact_confirmed': False,
            'limitation': 'Holding gains differ from motion gains; neither persistence nor relaxation establishes physical contact.'}


def _pose(arm, q):
    from scipy.spatial.transform import Rotation
    from hub.motion import SITE_IN_LINK6
    arm.ik.update_configuration(q)
    pose = arm.ik.forward_kinematics()
    rotation = np.asarray(pose.rotation().as_matrix())
    fixed = Rotation.from_euler('xyz', SITE_IN_LINK6).as_matrix().T
    mount = Rotation.from_euler('z', arm.profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
    return np.asarray(pose.translation()).copy(), rotation @ fixed @ mount


def predict_closure_height(poses, normal, offset_m, opening_ratio,
                           empty_closed_ratio, finger_mesh, *, samples=9):
    """Static-pose aperture geometry only, reviewed offline 2026-10-12.

``finger_mesh(ratio)`` supplies local vertices for both fingers; ``poses`` maps
names to (origin, mounted rotation). Heights are signed distances to the supplied
support plane. Sample extrema are not continuous sweep bounds. No robot reads,
commands, load inference, or prediction of arm drift occur here.
"""
    limitation = ('Static-pose finger model only: no arm drift, contact force, '
                  'object geometry or grasp prediction. Aperture extrema are '
                  'sampled, not certified continuous bounds; no closure is commanded.')
    result = {'model': 'static_pose_sampled_aperture', 'limitation': limitation,
              'empty_baseline_source': 'runtime profile.gripper.empty_closed_ratio'}
    # Missing or obsolete aperture metadata must not create a new motion guard.
    try:
        opening, empty = float(opening_ratio), float(empty_closed_ratio)
    except (TypeError, ValueError):
        return dict(result, available=False, reason='Runtime empty-closure baseline unavailable')
    if not (math.isfinite(opening) and math.isfinite(empty) and 0 <= empty <= opening <= 1):
        return dict(result, available=False, reason='Aperture baseline is invalid or would require opening')
    if not isinstance(samples, int) or samples < 2:
        raise ValueError('At least two aperture samples required')
    normal = vector(normal, 3)
    norm = float(np.linalg.norm(normal))
    if norm <= 0 or not math.isfinite(offset_m):
        raise ValueError('Finite nonzero support plane required')
    normal, offset_m = normal/norm, float(offset_m)/norm
    ratios = np.linspace(opening, empty, samples)
    meshes = [np.asarray(finger_mesh(float(ratio)), float) for ratio in ratios]
    if any(m.ndim != 2 or m.shape[1] != 3 or not len(m) or not np.isfinite(m).all() for m in meshes):
        raise ValueError('Finite nonempty finger vertex arrays required')
    result.update(available=True, opening_ratio=opening, empty_closed_ratio=empty,
                  sample_count=samples, aperture_ratios=ratios.tolist(), poses={})
    for name, (origin, rotation) in poses.items():
        origin = vector(origin, 3)
        rotation = np.asarray(rotation, float)
        if rotation.shape != (3, 3) or not np.isfinite(rotation).all():
            raise ValueError('Finite mounted rotation required')
        heights = np.asarray([np.min((mesh@rotation.T+origin)@normal+offset_m) for mesh in meshes])
        result['poses'][name] = {
            'lowest_finger_height_by_aperture_m': heights.tolist(),
            'current_opening_lowest_finger_height_m': float(heights[0]),
            'empty_closed_lowest_finger_height_m': float(heights[-1]),
            'minimum_sampled_lowest_finger_height_m': float(heights.min()),
            'maximum_sampled_lowest_finger_height_m': float(heights.max()),
            'closing_endpoint_lowest_finger_rise_m': float(heights[-1]-heights[0]),
            'maximum_sampled_rise_from_current_opening_m': float(heights.max()-heights[0]),
            'maximum_sampled_drop_from_current_opening_m': float(heights[0]-heights.min())}
    return result


def plan_contact_descent(arm, max_descent_m, camera, *, duration_s=5.,
                         ignore=None, table_point=None, reviewed_scene=None):
    """One bounded segment, no learned overshoot and no automatic correction.

Geometry includes current opening, mounted tool rotation, and fresh support.
10 mm / 5 s is a trial choice, not a measured contact-control specification.
"""
    import mink
    from hub import clearance, vision
    from hub.tool_roll import _sweep
    from scipy.spatial.transform import Rotation
    if not math.isfinite(max_descent_m) or not 0 < max_descent_m <= .04:
        raise ValueError('max_descent_m must be in (0, .04]')
    if not math.isfinite(duration_s) or not 2 <= duration_s <= 15:
        raise ValueError('duration_s must be in [2,15]')
    if arm.side != 'right' or arm.profile.get('driven_joints') != [0,1,2,3,4]:
        raise ContactSeekRefused('Prototype requires registered five-driven-joint right-arm adapter')
    if not arm.profile.get('tool', {}).get('gripper', '').startswith('stock Piper parallel gripper'):
        raise ContactSeekRefused('Current geometry adapter requires registered stock Piper tool')
    start = vector(arm.q()).copy()
    up = vector(arm.profile['frame']['vertical_m'], 3)
    up /= np.linalg.norm(up)
    ratio = float(arm.gripper())
    report = {'arm': arm.name, 'camera': camera, 'start_q': start.tolist(),
              'opening_ratio': ratio, 'tool_profile': arm.profile['tool'],
              'max_descent_m': max_descent_m, 'duration_s': duration_s,
              'up': up.tolist(), 'created_unix_s': time.time(), 'ok': False,
              'dispatch_attempted': False, 'table_contact_confirmed': False}
    try:
        pose = arm._fk_pose(start)
        origin = np.asarray(pose.translation()).copy()
        start_rotation = np.asarray(pose.rotation().as_matrix()).copy()
        goal = origin-max_descent_m*up
        if np.any(goal < arm.wmin) or np.any(goal > arm.wmax):
            raise ContactSeekRefused('Descent endpoint outside runtime workspace', report)
        target = mink.SE3.from_rotation_and_translation(pose.rotation(), goal)
        arm.ik.update_configuration(start)
        solution, _ = arm.ik.solve_ik(target, max_iter=200)
        solution = vector(solution).copy()
        solution[5] = start[5]
        report['target_q'] = solution.tolist()
        report['goal_m'] = goal.tolist()
        if np.max(abs(solution-start)) > .14:
            raise ContactSeekRefused('Search needs more than one native segment; re-approach first', report)
        limits = arm.ik.model.jnt_range[arm.ik.dof_ids]
        if np.any(solution < limits[:,0]) or np.any(solution > limits[:,1]):
            raise ContactSeekRefused('Descent solution exceeds model joint limits', report)
        t = np.linspace(0,1,math.ceil(duration_s*30)+1)
        qs = start+(10*t**3-15*t**4+6*t**5)[:,None]*(solution-start)
        poses = [_pose(arm,q) for q in qs]
        origins = np.asarray([p[0] for p in poses])
        rotations = np.asarray([p[1] for p in poses])
        displacement = origins-origin
        down = -displacement @ up
        lateral = np.linalg.norm(displacement+down[:,None]*up, axis=1)
        report['predicted_descent_m'] = float(down[-1])
        report['predicted_lateral_max_m'] = float(lateral.max())
        report['endpoint_position_error_m'] = float(np.linalg.norm(origins[-1]-goal))
        report['orientation_change_deg'] = float(np.degrees(Rotation.from_matrix(rotations[0].T@rotations[-1]).magnitude()))
        report['tool_axis_change_deg'] = float(np.degrees(np.arccos(np.clip(rotations[0][:,2]@rotations[-1][:,2],-1,1))))
        # Explicit tolerances, not proof of actual millimetre positioning.
        if down.min() < -.0015 or down.max() > max_descent_m+.0015 or lateral.max() > .002:
            raise ContactSeekRefused('Predicted path leaves bounded descent corridor', report)
        if report['endpoint_position_error_m'] > .0015 or report['tool_axis_change_deg'] > 2:
            raise ContactSeekRefused('Descent IK cannot preserve endpoint/orientation', report)
        arm.ik.update_configuration(start)
        scene = None
        if reviewed_scene is not None:
            from hub.contact_seek_review import load_review, audit
            scene = load_review(arm,camera,reviewed_scene)
            report['original_path_refusal'] = scene['original_refusal']
            report['reviewed_depth'] = scene['evidence']
            report['sweep'] = audit(scene['cloud'],origins,rotations,
                np.unique(np.vstack(clearance.tool_parts(ratio)),axis=0),clearance.DEFAULT_MARGIN_M)
            report['sweep'].update(frame_unix_s=scene['frame_unix_s'],
                                  table_contact={'allowed': True,'plane': scene['plane']})
            views = json.loads(Path(scene['reviewed_views']).read_text())
            report['scene_review_unix_s'] = max(f['frame_unix_s'] for f in views['frames'] if f['camera']==camera)
            report['path'] = {'ok':report['sweep']['ok'],
                'source':'exact_full_articulated_sweep_of_explicitly_reviewed_cloud',
                'original_refusal_preserved':True}
        else:
            report['path'] = clearance.check_path(arm, [goal], camera=camera,
                final_ignore=list(ignore or []), allow_table_contact=True, table_point=table_point)
            if not report['path']['ok']:
                raise ContactSeekRefused('Descent geometric path refused', report)
            report['sweep'] = _sweep(arm, qs, ratio, camera, clearance.DEFAULT_MARGIN_M,
                                      list(ignore or []), True, table_point)
        if not report['sweep']['ok']:
            if scene is not None:
                from hub import identity, registry, refusal_video
                samples = []
                models = []
                for i,s in enumerate(report['sweep']['samples']):
                    models.append(np.unique(np.vstack(clearance.tool_parts(ratio)),axis=0)@rotations[i].T+origins[i])
                    samples.append({'segment':0,'fraction':i/max(1,len(qs)-1),
                        'origin_m':origins[i].tolist(),'min_clearance_m':s['clearance_m'],
                        'closest_obstacle_m':s['obstacle_point_m'],'tool_point_m':s['tool_point_m'],
                        'inside_workspace':True,'ok':s['clearance_m']>=report['sweep']['required_clearance_m']})
                bundle = {'model':models[0]-origins[0],'models_world':np.asarray(models),
                    'cloud':scene['cloud'],'start':origins[0],'waypoints':origins,
                    'rgb':scene['rgb'],'transform':scene['transform'],'up':up,
                    'intrinsics':scene['intrinsics'],'frame_unix_s':scene['frame_unix_s'],
                    'created_unix_s':time.time(),'arm':arm.name,'camera':camera,'samples':samples,
                    'result':{'ok':False,'segments':samples,'margin_m':report['sweep']['required_clearance_m']},
                    'model_note':'Exact reviewed-cloud articulated prediction; no physical motion'}
                report['sweep']['refusal_evidence'] = refusal_video.save(bundle,
                    clearance.ROOT/'state/analysis',identity.current_member(),registry.MONITOR_URL)
            raise ContactSeekRefused('Descent articulated tool sweep refused', report)
        # Fresh registered transform; refusal cannot be bypassed with saved values.
        transformed = vision.to_robot(camera, np.vstack([np.zeros(3),np.eye(3)]))
        camera_origin = transformed[0]
        camera_rotation = (transformed[1:]-camera_origin).T
        if scene is not None and (not np.allclose(camera_rotation,scene['transform'][:3,:3],atol=1e-6,rtol=0)
                                  or not np.allclose(camera_origin,scene['transform'][:3,3],atol=1e-6,rtol=0)):
            raise ContactSeekRefused('Calibration changed since reviewed cloud',report)
        plane = report['sweep']['table_contact']['plane']
        normal = camera_rotation @ vector(plane['normal'],3)
        offset = float(plane['offset_m']-normal@camera_origin)
        if normal@up < 0:
            normal, offset = -normal, -offset
        if normal@up < .94:
            raise ContactSeekRefused('Measured support disagrees with registered vertical', report)
        fingers = np.unique(clearance.tool_parts(ratio)[1],axis=0)
        heights = [float(np.min((fingers@r.T+p)@normal+offset)) for p,r in poses]
        report['support_robot'] = {'normal': normal.tolist(), 'offset_m': offset}
        report['predicted_lowest_finger_height_start_m'] = heights[0]
        report['predicted_lowest_finger_height_end_m'] = heights[-1]
        report['minimum_finger_height_m'] = min(heights)
        report['closure_height_prediction'] = predict_closure_height(
            {'start': poses[0], 'end': poses[-1]}, normal, offset, ratio,
            arm.profile.get('gripper', {}).get('empty_closed_ratio'),
            lambda aperture: clearance.tool_parts(aperture)[1])
        report['start_m'] = origin.tolist()
        report['ok'] = True
        return report
    finally:
        arm.ik.update_configuration(start)


def descend_until_contact(arm, max_descent_m, camera, *, duration_s=5.,
                         ignore=None, table_point=None, reviewed_scene=None,
                         motion_gain_baseline=False):
    """Fresh-plan then search once; load event is a candidate, never grasp proof."""
    from hub import leases, motion, clearance, registry
    from rollout.right_joint_motion import RightJointMotion, JointPathGuard
    if not isinstance(motion_gain_baseline,bool):
        raise ValueError('motion_gain_baseline must be an explicit boolean')
    if getattr(arm, '_contact_load_guard', None) is not None:
        raise ContactSeekRefused('Do not nest contact search inside another contact phase')
    # Capture before expensive planning: a stop during preflight is final too.
    with sqlite3.connect(f'file:{leases.DB}?mode=ro',uri=True,timeout=.1) as preflight_db:
        initial_stop = preflight_db.execute("SELECT COALESCE(MAX(rowid),0) FROM events WHERE arm=? AND kind='stop'",(arm.name,)).fetchone()[0]
    plan = plan_contact_descent(arm,max_descent_m,camera,duration_s=duration_s,
                               ignore=ignore,table_point=table_point,reviewed_scene=reviewed_scene)
    start = vector(plan['start_q'])
    detector = SignedLoadDetector(arm.profile['torque_headroom']['rise_above_hold_Nm_p99'])
    up = vector(plan['up'],3)
    origin = vector(plan['start_m'],3)
    log = motion.ROOT/'state/motion'/f'{arm.name}-contact-{time.time_ns()}.jsonl'
    connection = sqlite3.connect(f'file:{leases.DB}?mode=ro',uri=True,timeout=.1)
    def stop_id():
        return connection.execute("SELECT COALESCE(MAX(rowid),0) FROM events WHERE arm=? AND kind='stop'",(arm.name,)).fetchone()[0]
    def stopped():
        if stop_id() != initial_stop:
            raise RuntimeError('External stop received; contact search cancelled')
    fingers = np.unique(clearance.tool_parts(plan['opening_ratio'])[1],axis=0)
    normal = vector(plan['support_robot']['normal'],3)
    offset = plan['support_robot']['offset_m']
    latest = {}
    began = time.monotonic()
    last_opening_check = began
    measured_guard = JointPathGuard(arm._fk_pose,start,config=str(Path(arm.profile['checkout'])/'src/configs/safety.json'))
    def geometry(q):
        p,r = _pose(arm,q)
        d = p-origin
        down = float(-d@up)
        lateral = float(np.linalg.norm(d+down*up))
        height = float(np.min((fingers@r.T+p)@normal+offset))
        if down < -.002 or down > max_descent_m+.002 or lateral > .003:
            raise RuntimeError('Measured/commanded path left bounded descent corridor')
        if np.any(p < arm.wmin) or np.any(p > arm.wmax):
            raise RuntimeError('Measured/commanded position outside runtime workspace')
        if plan['predicted_lowest_finger_height_start_m']-height > max_descent_m+.002:
            raise RuntimeError('Lowest finger exceeded bounded descent')
        return {'descent_m': down, 'lateral_m': lateral, 'lowest_finger_height_m': height}
    def supervisor(q, command, phase):
        nonlocal last_opening_check
        stopped()
        if time.monotonic()-began > duration_s+15:
            raise RuntimeError('Contact-search deadline exceeded')
        measured_guard.check(q)
        latest.update(geometry(q))
        if time.monotonic()-last_opening_check >= .25:
            if abs(arm.gripper()-plan['opening_ratio']) > .005:
                raise RuntimeError('Gripper opening changed during contact search')
            last_opening_check = time.monotonic()
    def validate_path(q):
        stopped()
        geometry(q)
    executor = monitored_executor(RightJointMotion,detector,supervisor,stopped,
                                  arm.torque_limit,motion_gain_baseline)(arm.rpc,arm._fk_pose,log)
    result = {'plan': plan, 'log': str(log), 'status': 'not_dispatched',
              'table_contact_confirmed': False, 'dispatch_attempted': False}
    try:
        stopped()
        if not arm._wait_still():
            raise ContactSeekRefused('Arm did not settle before contact search', result)
        if np.max(abs(arm.q()-start)) > .001 or abs(arm.gripper()-plan['opening_ratio']) > .002:
            raise ContactSeekRefused('Start/opening changed during planning', result)
        if time.time()-plan.get('scene_review_unix_s',plan['sweep']['frame_unix_s']) > 30:
            raise ContactSeekRefused('Contact-search scene exceeded 30 second dispatch age', result)
        with arm._in_checkout():
            result['dispatch_attempted'] = True
            try:
                executor.execute(start, vector(plan['target_q']), duration_s=duration_s,
                    rate_hz=30, motion_kp=motion.MOTION_KP, path_validator=validate_path)
                result['status'] = 'contact_not_detected'
            except LoadEventStop:
                stopped()  # Do not convert an external stop during cleanup to success.
                calibration = json.loads((registry.ROOT/'registry/calibration'/f'{camera}.json').read_text())
                uncertainty = float(calibration['validation']['max_error_m'])
                near = abs(latest['lowest_finger_height_m']) <= uncertainty+.006
                progressed = latest['descent_m'] >= .001
                result['status'] = 'contact_candidate' if near and progressed else 'load_event_unclassified'
                result['contact_candidate_criteria'] = {'near_support': near,
                    'measured_descent': progressed, 'calibration_uncertainty_m': uncertainty}
        result['measured_at_stop'] = dict(latest)
        result['after'] = arm.state()
        if detector.event:
            # Pure readback after native hold/gain cleanup. Never resume or close.
            observations = []
            held_start = time.monotonic()
            while time.monotonic()-held_start < 3.:
                stopped()
                observations.append(arm.state())
                time.sleep(.1)
            stopped()
            result['post_hold_states'] = observations
            result['post_hold_elapsed_s'] = time.monotonic()-held_start
            result['post_hold_assessment'] = assess_held_load(detector.report(), result['after'], observations)
            result['after'] = observations[-1]
            if result['post_hold_assessment']['classification'] != 'load_persists_identity_unresolved':
                result['status'] = 'load_event_unclassified'
        return result
    except BaseException as exc:
        result['status'] = 'fault'
        result['error'] = f'{type(exc).__name__}: {exc}'
        if isinstance(exc, ContactSeekRefused):
            raise
        raise ContactSeekRefused(str(exc),result) from exc
    finally:
        result['detector'] = detector.report()
        connection.close()
        log.with_suffix('.result.json').write_text(json.dumps(result,indent=2)+'\n')
