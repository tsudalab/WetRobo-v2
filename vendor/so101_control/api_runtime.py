"""Persistent native SO101 session. No Piper/CAN backend and no implicit enabling."""
from __future__ import annotations

from argparse import Namespace
import copy
import fcntl
import json
import math
import threading
import time

import numpy as np

import guarded_so101 as g
import bounded_servo_tuning as tuning
import move_compliant as motion
import gripper_contact
from coherent_telemetry import read_feedback
from control_policy import make_robot_config, read_policy


def finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be a finite number')
    return float(value)


def validate_step(step):
    """Validate the entire batch's syntax before its first physical action."""
    if not isinstance(step, dict):
        raise ValueError('Each step must be an object')
    op = step.get('op')
    common = {'op', 'checkpoint'}
    options = {
        'move_joints': {'delta_deg', 'target_deg', 'tip_floor_z_m', 'simultaneous'},
        'move_by': {'dx', 'dy', 'dz', 'tip_floor_z_m', 'tolerance_m', 'max_passes', 'keep_pitch',
                    'pitch_deg', 'dpitch_deg'},
        'grip': {'percent', 'speed_percent_s', 'contact_preload_percent', 'require_contact'},
        'observe': set(),
    }
    if op not in options or set(step) - common - options[op]:
        raise ValueError(f'Unknown operation or fields: {step}')
    for key in ('checkpoint', 'simultaneous', 'require_contact', 'keep_pitch'):
        if key in step and not isinstance(step[key], bool):
            raise ValueError(f'{key} must be boolean')
    if 'tip_floor_z_m' in step:
        finite(step['tip_floor_z_m'], 'tip_floor_z_m')
    if op == 'move_joints':
        keys = [key for key in ('delta_deg', 'target_deg') if key in step]
        if len(keys) != 1:
            raise ValueError('Specify exactly one of delta_deg and target_deg')
        values = step[keys[0]]
        if not isinstance(values, dict) or not values or set(values) - set(g.NAMES[:-1]):
            raise ValueError('Expected named arm joints; gripper has its own operation')
        for name, value in values.items():
            finite(value, name)
            if keys[0] == 'delta_deg':
                limit = 45 if name == 'wrist_roll' else 24
                if abs(value) > limit:
                    raise ValueError(f'{name}: exceeds reviewed segment excursion {limit} degrees')
    elif op == 'move_by':
        delta = [finite(step.get(key, 0), key) for key in ('dx', 'dy', 'dz')]
        if np.linalg.norm(delta) > .08:
            raise ValueError('One Cartesian operation is limited to an 80 mm reviewed displacement')
        tolerance = finite(step.get('tolerance_m', .008), 'tolerance_m')
        if not .003 <= tolerance <= .02:
            raise ValueError('tolerance_m must be 0.003..0.020 (model coordinates)')
        pitch_keys = [k for k in ('keep_pitch', 'pitch_deg', 'dpitch_deg') if step.get(k) not in (None, False)]
        if len(pitch_keys) > 1:
            raise ValueError('Use one of keep_pitch, pitch_deg and dpitch_deg')
        for key in ('pitch_deg', 'dpitch_deg'):
            if key in step:
                finite(step[key], key)
        passes = step.get('max_passes', 3)
        if isinstance(passes, bool) or not isinstance(passes, int) or not 1 <= passes <= 6:
            raise ValueError('max_passes must be an integer in 1..6')
    elif op == 'grip':
        for key, default, lo, hi in [('percent', None, 0, 40),
                                     ('speed_percent_s', 8, 1, 8),
                                     ('contact_preload_percent', .8, .2, 2)]:
            value = finite(step.get(key, default), key)
            if not lo <= value <= hi:
                raise ValueError(f'{key} must be in {lo}..{hi}')
    return copy.deepcopy(step)


def validate_steps(steps):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
        raise ValueError('steps must contain 1..32 operations')
    return [validate_step(step) for step in steps]


def solve_translation(kin, q_start, target, pitch_deg=None):
    """Local IK; optional SO101 pitch constraint couples wrist flex to the arm.

    A pure vertical move preserves tool orientation. Horizontal moves may change
    pan/yaw; this is not a general six-axis Cartesian pose solver.
    """
    q = np.array(q_start, dtype=float)
    origin = q.copy()
    target = np.asarray(target, dtype=float)
    if q.shape != (5,) or target.shape != (3,) or not np.all(np.isfinite(np.r_[q, target])):
        raise ValueError('Invalid IK inputs')
    if pitch_deg is not None:
        pitch_deg = finite(pitch_deg, 'pitch_deg')

    def coupled(values):
        values = values.copy()
        if pitch_deg is not None:
            values[3] = pitch_deg - values[1] - values[2]
        return values

    for _ in range(100):
        q = coupled(q)
        position = kin.forward_kinematics(q).copy()[:3, 3]
        error = target - position
        if np.linalg.norm(error) < .0002:
            return q
        jac = np.column_stack([
            (kin.forward_kinematics(coupled(q + np.eye(5)[i] * .05)).copy()[:3, 3] - position) / .05
            for i in range(3)])
        step = np.linalg.lstsq(jac, error, rcond=None)[0]
        if not np.all(np.isfinite(step)):
            break
        q[:3] += step * min(1, 3 / max(float(np.max(np.abs(step))), 1e-9))
        q = coupled(q)
        if np.max(np.abs(q - origin)) > 45:
            raise g.GuardStop('IK requires a different arm configuration')
    raise g.GuardStop('Local Cartesian IK did not converge')


def compact_report(report):
    keys = ('result', 'error', 'report', 'start', 'target', 'final', 'duration_s',
            'trajectory_duration_s', 'contact_position', 'held_goal', 'target_percent')
    out = {key: report[key] for key in keys if key in report}
    samples = report.get('samples', [])
    out['sample_count'] = len(samples)
    if samples and 'measured' in samples[0]:
        out['peak_current_raw'] = {
            n: max(abs(s['current_raw'][n]) for s in samples) for n in g.NAMES}
        out['measured_delta_deg'] = {
            n: report['final'][n] - report['start'][n] for n in g.NAMES[:-1]}
    elif samples:
        out['peak_current_raw'] = max(abs(s['current']) for s in samples)
        out['peak_load_raw'] = max(abs(s['load']) for s in samples)
    # A cleanup failure cannot be reported as a successful reusable session.
    failures = {key: value for key, value in report.items()
                if key.endswith('_error') or key.endswith('_errors')}
    if failures:
        raise g.GuardStop(f'Controller cleanup/verification failed: {failures}')
    return out


class HardwareSession:
    def __init__(self, thermal_monitor='firmware'):
        self.mutex = threading.RLock()
        self.cache_lock = threading.Lock()
        self.cache = None
        self.thermal_monitor = thermal_monitor
        self.lock = None
        self.robot = None
        self.kin = None

    def open(self):
        self.lock = (g.ROOT / 'arm.lock').open('a+')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.lock.close()
            self.lock = None
            raise
        try:
            self.robot = g.SOFollower(make_robot_config(
                port=g.PORT, id='my_awesome_follower_arm', use_degrees=True,
                disable_torque_on_disconnect=False, cameras={}))
            self.bus = self.robot.bus
            g.install_strict_reads(self.bus)
            tuning.add_registers(self.bus)
            self.bus.connect()  # Never robot.connect(): no configure/calibrate/enable.
            self.kin = g.RobotKinematics(g.URDF, joint_names=g.NAMES[:-1])
            self.read_state()
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        with self.mutex:
            try:
                if self.robot is not None and self.robot.bus.is_connected:
                    self.robot.bus.disconnect(disable_torque=False)
            finally:
                if self.lock is not None:
                    fcntl.flock(self.lock, fcntl.LOCK_UN)
                    self.lock.close()
                    self.lock = None

    def record_feedback(self, data):
        q = motion.normalise(self.bus, data['Present_Position'])
        tip = self.kin.forward_kinematics(np.array([q[n] for n in g.NAMES[:-1]])).copy()
        state = {'unix_s': time.time(), 'monotonic_s': time.monotonic(),
                 'position': q, 'feedback': copy.deepcopy(data),
                 'tip_model_m': tip[:3, 3].tolist(), 'tool_axis_model': tip[:3, 2].tolist(),
                 'pose_frame': 'robot_model; absolute fingertip/camera alignment is not validated'}
        with self.cache_lock:
            if self.cache:
                for key in ('torque_enabled', 'calibration_matches', 'registers_unix_s'):
                    if key in self.cache:
                        state[key] = self.cache[key]
            self.cache = state

    def cached_state(self):
        with self.cache_lock:
            state = copy.deepcopy(self.cache)
        if state is None:
            raise RuntimeError('No hardware sample yet')
        state['age_s'] = time.monotonic() - state.pop('monotonic_s')
        state['stopped'] = (g.ROOT / 'STOP').exists() or g.stopping
        return state

    def read_state(self):
        with self.mutex:
            self.record_feedback(read_feedback(self.bus))
            torque = g.read_many(self.bus, 'Torque_Enable')
            calibrated = self.bus.is_calibrated
            with self.cache_lock:
                self.cache.update(torque_enabled=torque, calibration_matches=calibrated,
                                  registers_unix_s=time.time())
            return self.cached_state()

    def state(self):
        if not self.mutex.acquire(blocking=False):
            return self.cached_state()
        try:
            return self.read_state()
        finally:
            self.mutex.release()

    def hardware(self):
        return {reg: g.read_many(self.bus, reg) for reg in g.HARDWARE + ['Unloading_Condition']}

    def resume(self, clear_stop=None):
        with self.mutex:
            stop_path = g.ROOT / 'STOP'
            before = stop_path.stat().st_mtime_ns if stop_path.exists() else None
            state = self.read_state()
            g.validate_feedback(state['feedback'], self.hardware(), self.robot.calibration,
                                thermal_monitor=self.thermal_monitor)
            if not state['calibration_matches'] or any(v != 1 for v in state['torque_enabled'].values()):
                raise g.GuardStop('Resume requires calibrated, already enabled holding joints')
            for reg, expected in [('Lock', 1), ('Phase', 12)]:
                if any(v != expected for v in g.read_many(self.bus, reg).values()):
                    raise g.GuardStop(f'Unexpected baseline {reg}; inspect before resuming')
            # The gains a move raises (P 32, Goal_Velocity, Acceleration) are put back when it ends; a move
            # cut short by a garbled read once left them raised and resume refused until a person wrote
            # them back (partnerlab, 2026-11-07). With every servo fault-free, resume now writes the baseline
            # itself, verifies it, and records what it changed.
            baseline = [('P_Coefficient', 16), ('D_Coefficient', 32), ('I_Coefficient', 0),
                        ('Integral_Limit', 0), ('Goal_Velocity', 0), ('Acceleration', 0)]
            restored = {}
            for reg, expected in baseline:
                for name, v in g.read_many(self.bus, reg).items():
                    if v != expected:
                        if any(s != 0 for s in g.read_many(self.bus, 'Status').values()):
                            raise g.GuardStop(f'Unexpected baseline {reg} with a servo fault; inspect before resuming')
                        self.bus.write(reg, name, expected, normalize=False)
                        restored.setdefault(reg, {})[name] = [v, expected]
                if any(v != expected for v in g.read_many(self.bus, reg).values()):
                    raise g.GuardStop(f'Unexpected baseline {reg}; restoring it did not hold; inspect before resuming')
            if restored:
                (g.ROOT / f'baseline-restored-{time.time_ns()}.json').write_text(json.dumps(restored, indent=1))
            if g.stopping:
                raise g.GuardStop('Server shutdown is in progress')
            after = stop_path.stat().st_mtime_ns if stop_path.exists() else None
            if before != after:
                raise g.GuardStop('A newer STOP arrived during resume validation')
            if clear_stop is None:
                stop_path.unlink(missing_ok=True)
            else:
                clear_stop()
            return {'resumed': True, 'enabled_any_motor': False}

    def plan_joints(self, step, state=None):
        step = validate_step(step)
        state = state or self.read_state()
        q0 = state['position']
        delta = step.get('delta_deg')
        if delta is None:
            delta = {n: target - q0[n] for n, target in step['target_deg'].items()}
        delta = {n: float(v) for n, v in delta.items() if abs(v) > 1e-6}
        validate_step({'op': 'move_joints', 'delta_deg': delta or {'shoulder_pan': 0}})
        # Preserve the existing diagnosis in executable form for callers that
        # no longer reason about every servo command.
        # labb's arm stalled turning positively through about -96 degrees (2026-10-20); that
        # diagnosis belongs to that arm. partnerlab's arm is another one, and the operator removed
        # the check here (2026-11-07). A bench that wants it back sets
        # positive_wrist_roll_block_above_deg in control_policy.json (labb: -98).
        block = read_policy().get('positive_wrist_roll_block_above_deg')
        if block is not None and delta.get('wrist_roll', 0) > 0 and q0['wrist_roll'] + delta['wrist_roll'] >= block:
            raise g.GuardStop(f'Unresolved positive wrist-roll resistance near {block + 2:g} degrees')
        lead = (not step.get('simultaneous', False)
                and set(delta) == {'shoulder_lift', 'elbow_flex'}
                and delta['shoulder_lift'] > 0 > delta['elbow_flex'])
        end = {n: q0[n] + delta.get(n, 0) for n in g.NAMES}
        goals = motion.normalise(self.bus, state['feedback']['Feedback_Goal_Position'])
        hold = {n: goals[n] if n in delta else q0[n] for n in g.NAMES}
        floor = step.get('tip_floor_z_m', state['tip_model_m'][2] - .001)
        motion.validate(q0, hold, end, delta, lead, self.kin, self.bus,
                        self.robot.calibration, floor_z=floor)
        return {'delta_deg': delta, 'target_deg': end, 'tip_floor_z_m': floor,
                'duration_s': motion.segment_duration(delta, lead) if delta else 0,
                'elbow_lead': lead}

    def move_joints(self, step):
        plan = self.plan_joints(step)
        if not plan['delta_deg']:
            return {'result': 'already at target', 'final': self.read_state()['position']}
        args = Namespace(delta=json.dumps(plan['delta_deg']), execute=True,
                         simultaneous=step.get('simultaneous', False),
                         tip_floor_z_m=plan['tip_floor_z_m'], thermal_monitor=self.thermal_monitor)
        return compact_report(motion.run(args, session=self))

    def move_by(self, step, preview=False):
        initial = self.read_state()
        origin = np.array(initial['tip_model_m'])
        target = origin + np.array([step.get(k, 0) for k in ('dx', 'dy', 'dz')])
        floor = step.get('tip_floor_z_m', origin[2] - .001)
        if target[2] < floor:
            raise g.GuardStop('Descending move requires its reviewed tip_floor_z_m')
        tolerance = step.get('tolerance_m', .008)
        # Tool pitch (shoulder_lift + elbow_flex + wrist_flex): kept, set (pitch_deg) or changed
        # by dpitch_deg. Before 2026-11-09 only keep-or-free existed, and a partnerlab session
        # blocked for two days on a specimen that needed the tool tilted to be reached.
        pitch_now = lambda st: sum(st['position'][n] for n in g.NAMES[1:4])
        if step.get('keep_pitch', False):
            pitch = pitch_now(initial)
        elif step.get('pitch_deg') is not None:
            pitch = float(step['pitch_deg'])
        elif step.get('dpitch_deg') is not None:
            pitch = pitch_now(initial) + float(step['dpitch_deg'])
        else:
            pitch = None
        passes = []
        state = initial
        for _ in range(step.get('max_passes', 3)):
            before = np.array(state['tip_model_m'])
            error = float(np.linalg.norm(target - before))
            pitch_gap = None if pitch is None else pitch - pitch_now(state)
            if error <= tolerance and (pitch_gap is None or abs(pitch_gap) <= 3):
                break
            q0 = np.array([state['position'][n] for n in g.NAMES[:-1]])
            # a large re-pointing is taken 20 degrees a pass, so each pass stays in this
            # arm configuration (the IK's own check) and is planned from measured feedback
            pass_pitch = None if pitch is None else pitch_now(state) + float(np.clip(pitch_gap, -20, 20))
            q = solve_translation(self.kin, q0, target, pitch_deg=pass_pitch)
            delta = q - q0
            delta *= min(1, 24 / max(float(np.max(np.abs(delta))), 1e-9))
            joint_step = {'op': 'move_joints',
                          'delta_deg': {n: float(v) for n, v in zip(g.NAMES[:-1], delta)
                                        if abs(v) > 1e-6},
                          'tip_floor_z_m': floor, 'simultaneous': True}
            plan = self.plan_joints(joint_step, state)
            # Every replan remains inside the original operation's envelope.
            for a in np.linspace(0, 1, 81):
                point = self.kin.forward_kinematics(q0 + a * delta).copy()[:3, 3]
                motion.check_tip_envelope(point, origin, floor)
            if preview:
                return {'preview': True, 'writes': False, 'first_segment': plan,
                        'target_model_m': target.tolist(),
                        'pitch_target_deg': pitch,
                        'subsequent_segments': 'replanned from measured feedback'}
            result = self.move_joints(joint_step)
            state = self.read_state()
            after = np.array(state['tip_model_m'])
            motion.check_tip_envelope(after, origin, floor)
            residual = float(np.linalg.norm(target - after))
            passes.append({'motion': result, 'residual_m': residual,
                           'achieved_model_m': (after - before).tolist()})
            if error - residual < .0005:
                break  # No accumulation of nominal deltas against a stalled joint.
        residual = float(np.linalg.norm(target - np.array(state['tip_model_m'])))
        pitch_error = (sum(state['position'][n] for n in g.NAMES[1:4]) - pitch
                       if pitch is not None else None)
        reached = residual <= tolerance and (pitch_error is None or abs(pitch_error) <= 3)
        if preview:
            return {'preview': True, 'writes': False, 'already_within_tolerance': True,
                    'target_model_m': target.tolist(), 'residual_m': residual}
        return {'result': 'target reached' if reached else 'needs review',
                'within_tolerance': reached, 'residual_m': residual,
                'pitch_target_deg': pitch, 'pitch_error_deg': pitch_error,
                'achieved_model_m': (np.array(state['tip_model_m']) - origin).tolist(),
                'target_model_m': target.tolist(), 'passes': passes,
                'object_lift_verified': False}

    def grip(self, step):
        args = Namespace(percent=step['percent'], execute=True, resume_gripper=False,
                         speed_percent_s=step.get('speed_percent_s', 8),
                         contact_preload_percent=step.get('contact_preload_percent', .8),
                         thermal_monitor=self.thermal_monitor)
        out = compact_report(gripper_contact.run(args, session=self))
        out['contact_candidate'] = out['result'] == 'contact candidate; preload held'
        out['object_grasp_verified'] = False
        return out

    def execute(self, step):
        validate_step(step)
        with self.mutex:
            g.check_stop()
            try:
                if step['op'] == 'move_joints':
                    return self.move_joints(step)
                if step['op'] == 'move_by':
                    return self.move_by(step)
                if step['op'] == 'grip':
                    return self.grip(step)
                raise ValueError('Observation belongs to the camera service')
            finally:
                self.read_state()

    def preview(self, step):
        validate_step(step)
        with self.mutex:
            state = self.read_state()
            g.validate_feedback(state['feedback'], self.hardware(), self.robot.calibration,
                                thermal_monitor=self.thermal_monitor)
            if step['op'] == 'move_joints':
                return {'preview': True, 'writes': False, **self.plan_joints(step, state)}
            if step['op'] == 'move_by':
                return self.move_by(step, preview=True)
            return {'preview': True, 'writes': False, 'step': step}
