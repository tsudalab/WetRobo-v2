"""Right-arm MIT bring-up and joint interpolation — the hub's own executor.

Copied from the kit (rollout/right_joint_motion.py at 847cf09e, 2026-10-24) so the
hub runs on its own (operator, 2026-10-24). Tracking only warns; torque over the
arm's limit for three reads is a contact, and so is a torque rise that free motion does
not make (hub/rt/firm_contact.py, operator 2026-12-06: do not hit hard; lightly is fine):
the segment stops once, the arm backs off
along the path it came by (BACKOFF_RAD) and execute() returns with `contact` set
instead of raising — the caller (hub.motion) changes the path and goes on without a
person (operator, 2026-10-24). The no-response stop remains. Nothing refuses to start: a start pose that drifted,
during the baseline or the gain ramp, is simply re-measured and the path is
planned from where the arm really is (operator: no limits, 2026-10-24).
"""
from __future__ import annotations

import json
import socket
import struct
import time
from pathlib import Path

import numpy as np
from hub.rt.endpoint_settle import EndpointSettle
from hub.rt.firm_contact import PHASES as FIRM_PHASES

HOLD_KP = np.full(6, 2.5)
HOLD_KD = np.full(6, 0.2)
MOVE_KP = np.array([7., 7., 7., 5., 5., 5.])
MOVE_KD = np.array([.4, .4, .4, .3, .3, .3])
NO_RESPONSE_CARTESIAN_M = .010
NO_RESPONSE_JOINT_RAD = .020
TRACKING_ERROR_RAD = .30
MAX_JOINT_SEGMENT_RAD = .15
BACKOFF_RAD = .05            # after a contact: retrace the sent commands this far (per joint, max)
ABS_TORQUE_NM = np.array([4., 4., 4., 3., 3., 5.])


class ContactStop(RuntimeError):
    """Torque over the arm's limit for three reads, or a rise free motion does not make (`firm`, what
    FirmContact.describe says of it): something is being pressed."""
    def __init__(self, q, torque, phase, firm=None):
        super().__init__(f'contact: torque {np.round(torque, 2).tolist()} Nm during {phase}')
        self.q, self.torque, self.phase, self.firm = q, torque, phase, firm


def vector(value):
    value = np.asarray(value, dtype=float)
    if value.shape != (6,) or not np.all(np.isfinite(value)):
        raise RuntimeError('Missing or invalid six-joint feedback')
    return value


def refresh_right_mit_mode(socket_factory=socket.socket, interface='can_right'):
    frame = struct.pack('=IB3x8s', 0x151, 8, bytes.fromhex('010400AD00000000'))
    with socket_factory(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as can_socket:
        can_socket.bind((interface,))
        if can_socket.send(frame) != len(frame):
            raise RuntimeError('Short right MIT mode CAN write')


def expects_motion(joint_displacement, cartesian_displacement_m):
    """Sub-deadband commands may legitimately produce zero measured motion."""
    return (np.max(np.abs(joint_displacement)) >= NO_RESPONSE_JOINT_RAD
            or cartesian_displacement_m >= NO_RESPONSE_CARTESIAN_M)


def minimum_jerk(t):
    return 10*t**3 - 15*t**4 + 6*t**5


def waypoint_commands(start, target, duration_s, rate_hz, waypoints=None):
    """Sample existing minimum-jerk segments without repeated bring-up/settle.

    Cartesian callers supply IK waypoints through Arm.move_path. Every waypoint
    is included; the executor's existing observe/contact/lease path is unchanged.
    This pure sampler neither commands hardware nor changes gains or limits.
    """
    knots = [vector(start), *[vector(q) for q in ([] if waypoints is None else waypoints)], vector(target)]
    weights = np.array([np.max(np.abs(b-a)) for a, b in zip(knots, knots[1:])])
    if weights.sum() == 0:
        weights[:] = 1
    count = max(len(weights), int(np.ceil(duration_s*rate_hz)))
    allocation = (count-len(weights))*weights/weights.sum()
    counts = np.floor(allocation).astype(int)+1
    for i in np.argsort(-(allocation-np.floor(allocation)))[:count-int(counts.sum())]:
        counts[i] += 1
    commands = [knots[0].copy()]
    for a, b, n in zip(knots, knots[1:], counts):
        commands.extend(a+(b-a)*minimum_jerk(i/n) for i in range(1, n+1))
    return commands


def violation(p):
    """No workspace box: nothing is ever outside it. Kept for old callers."""
    return np.zeros(3)


class JointPathGuard:
    """FK of a sample. Refuses nothing; the arguments are accepted for old callers."""
    def __init__(self, fk, start=None, recovery=False, config=None):
        self.fk = fk

    def check(self, q):
        return self.fk(vector(q)).translation()


class RightJointMotion:
    """One guarded session; faults latch and must not be retried automatically."""
    def __init__(self, rpc, fk, log_path, refresh=refresh_right_mit_mode):
        if rpc.right_only is not True:
            raise RuntimeError('Requires right-only RPC server')
        self.rpc, self.fk, self.refresh = rpc, fk, refresh
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        if self.log_path.exists():
            raise FileExistsError(self.log_path)
        self.records = []
        self.strikes = 0
        self.faulted = False
        self.torque_limit = ABS_TORQUE_NM.copy()
        self.firm = None        # a hub.rt.firm_contact.FirmContact, set by the caller: stop early on a firm contact

    def record(self, **data):
        data['unix_s'] = time.time()
        self.records.append(data)
        with self.log_path.open('a') as f:
            f.write(json.dumps(data)+'\n')

    def hold(self):
        q = vector(self.rpc.get_right_joint_positions())
        if self.rpc.set_right_joint_target(q, gripper_target=None, preview_time=.1) is False:
            raise RuntimeError('Measured-pose hold rejected')
        return q

    def observe(self, command, phase):
        q = vector(self.rpc.get_right_joint_positions())
        tau = vector(self.rpc.get_right_joint_torque())
        error = float(np.max(np.abs(q-command)))
        exceeded = bool(np.any(np.abs(tau) > self.torque_limit))
        self.strikes = self.strikes+1 if exceeded else 0
        watching = getattr(self, '_contact_watch', True)
        firm = self.firm if watching and phase in FIRM_PHASES else None
        lasting = None if firm is None else firm.observe(time.monotonic(), q, tau)
        self.record(phase=phase, q=q.tolist(), command=command.tolist(),
                    torque_Nm=tau.tolist(), torque_limit_Nm=self.torque_limit.tolist(),
                    tracking_error_rad=error, torque_strikes=self.strikes)
        if error > TRACKING_ERROR_RAD:              # lag only warns (operator, 2026-10-24)
            self._warn('tracking', f'tracking error {error:.3f} rad > {TRACKING_ERROR_RAD} rad')
        if self.strikes >= 3 and watching:
            raise ContactStop(q, tau, phase)          # execute() backs off and returns
        if lasting is not None:
            raise ContactStop(q, tau, phase, firm=firm.describe(lasting))
        return q

    def _back_off(self, stop, sent, rate_hz, start=None):
        """Retrace the commands already sent, back from where the arm really is, until BACKOFF_RAD away.

        A blocked arm is behind its commands: the newest ones lie ahead of it, in the thing it met. Retracing
        starts at the command nearest the measured pose (2026-12-06; until then it started at the newest, found
        it more than BACKOFF_RAD from the arm and retraced nothing: "backed off 0.000 rad" in nearly every record).
        Where this segment had not come that far yet (it began already touching), the rest of the way back is
        along the same line, the other way: where the segment before it came from.
        """
        heading = None if start is None or not sent else sent[-1]-start
        self._contact_watch = False                   # load falls while retracing; only record
        self.strikes = 0
        self.record(phase='contact_stop', q=stop.q.tolist(), torque_Nm=stop.torque.tolist(),
                    during=stop.phase, sent=len(sent))
        retraced = None
        if sent:
            nearest = int(np.argmin([np.max(np.abs(command-stop.q)) for command in sent]))
            sent = sent[:nearest+1]
        for command in reversed(sent):
            if np.max(np.abs(command-stop.q)) > BACKOFF_RAD:
                break
            self.rpc.set_right_joint_target(command, gripper_target=None, preview_time=.1)
            self.observe(command, 'back_off')
            retraced = command
            time.sleep(1/rate_hz)
        base = stop.q if retraced is None else retraced
        short = BACKOFF_RAD-float(np.max(np.abs(base-stop.q)))
        if short > 1e-3 and heading is not None and np.max(np.abs(heading)) > 1e-4:
            away = -heading/np.max(np.abs(heading))*short
            for i in range(1, 11):                    # a third of a second for the rest of the way
                retraced = base+away*i/10
                self.rpc.set_right_joint_target(retraced, gripper_target=None, preview_time=.1)
                self.observe(retraced, 'back_off')
                time.sleep(1/rate_hz)
        if retraced is not None:
            self.monitored_wait(.3, retraced, 'back_off_settle')
        q = vector(self.rpc.get_right_joint_positions())
        tau = vector(self.rpc.get_right_joint_torque())
        self.contact = {'q_at_contact': stop.q.tolist(), 'torque_at_contact_Nm': stop.torque.tolist(),
                        'during': stop.phase, 'backed_off_rad': float(np.max(np.abs(q-stop.q))),
                        'q_after_rad': q.tolist(), 'torque_after_Nm': tau.tolist(),
                        **(stop.firm or {'kind': 'torque_limit'})}
        self.record(phase='backed_off', **self.contact)
        what = f"joint {stop.firm['joint']} rose {stop.firm['rise_Nm'][stop.firm['joint']-1]:.2f} Nm" if stop.firm else 'at the limit'
        print(f"[contact] torque {np.round(stop.torque, 2).tolist()} Nm ({what}); backed off "
              f"{self.contact['backed_off_rad']:.3f} rad", flush=True)

    def _warn(self, kind, text):
        """Record and print a warning once per kind per segment; never stops."""
        self.warnings = getattr(self, 'warnings', {})
        if kind not in self.warnings:
            self.warnings[kind] = text
            self.record(phase='warning', kind=kind, text=text)
            print(f'[warning] {text}', flush=True)

    def monitored_wait(self, seconds, command, phase):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            self.observe(command, phase)
            time.sleep(min(1/30, max(0, end-time.monotonic())))

    def execute(self, expected_start, target, duration_s=12., rate_hz=30., recovery=False, position_tolerance_m=None, motion_kp=None, path_validator=None, clearance_guard=None, continuous_joint6_bounds=None, waypoints=None):
        if self.faulted:
            raise RuntimeError('Session fault is latched')
        expected_start, target = vector(expected_start), vector(target)
        kp = MOVE_KP.copy() if motion_kp is None else vector(motion_kp)
        kd = MOVE_KD * kp / MOVE_KP
        if not np.isfinite(duration_s) or duration_s <= 0 or not 0 < rate_hz <= 30:
            raise ValueError('Invalid duration or rate')
        start = vector(self.rpc.get_right_joint_positions())     # where it is, not where it was
        continuous = continuous_joint6_bounds is not None
        commands = waypoint_commands(start, target, duration_s, rate_hz, waypoints)
        guard = JointPathGuard(self.fk, start, recovery)
        for q in commands:
            guard.check(q)
            if path_validator is not None: path_validator(q)
        if clearance_guard is not None:
            self.record(phase='clearance_preflight', **clearance_guard.preflight(commands))
            clearance_guard.observe(start)
        baseline=[]
        for _ in range(30):
            torque = vector(self.rpc.get_right_joint_torque())
            baseline.append(np.abs(torque))
            self.record(phase='baseline', torque_Nm=torque.tolist())
            time.sleep(1/30)
        self.torque_limit = ABS_TORQUE_NM.copy()
        self.record(phase='plan', start=start.tolist(), target=target.tolist(),
                    duration_s=duration_s, rate_hz=rate_hz, recovery=recovery,
                    torque_limit_Nm=self.torque_limit.tolist(), motion_kp=kp.tolist(),
                    no_response_cartesian_m=NO_RESPONSE_CARTESIAN_M,
                    no_response_joint_rad=NO_RESPONSE_JOINT_RAD,
                    waypoint_count=0 if waypoints is None else len(waypoints))
        begun = time.monotonic()
        try:
            held = self.hold()
            self.rpc.set_right_gain(HOLD_KP, HOLD_KD)
            self.monitored_wait(.3, held, 'holding')
            self.refresh()
            self.record(phase='mit_refresh_sent', stage='before_ramp')
            self.monitored_wait(.3, held, 'mit_refresh')
            for alpha in np.linspace(.2, 1, 5):
                held = self.hold()
                self.rpc.set_right_gain(HOLD_KP*(1-alpha)+kp*alpha,
                                        HOLD_KD*(1-alpha)+kd*alpha)
                self.monitored_wait(.1, held, 'gain_ramp')
            self.refresh()
            self.record(phase='mit_refresh_sent', stage='before_segment')
            # Reassert on every execute(), immediately before streaming, then
            # replace any stale interpolator target with the measured pose.
            self.hold()
            # The arm may have shifted during bring-up: plan from where it is now,
            # so nothing jumps back to the old start and nothing is refused.
            measured = vector(self.rpc.get_right_joint_positions())
            self.record(phase='gain_ramp_displacement', displacement_rad=(measured-start).tolist())
            start = measured
            commands = waypoint_commands(start, target, duration_s, rate_hz, waypoints)
            if clearance_guard is not None: clearance_guard.observe(measured)
            guard = JointPathGuard(self.fk, start, recovery)
            deadline = time.monotonic()
            stationary_since = None
            sent = []
            self.contact = None
            self._contact_watch = True
            try:
              for command in commands[1:]:
                  measured = self.observe(command, 'pre_step')
                  # The native observe() tracking stop applies to measured lag.
                  # MAX_JOINT_SEGMENT_RAD bounds adjacent commands in continuous
                  # mode, not total travel or a second, tighter tracking limit.
                  if clearance_guard is not None: clearance_guard.observe(measured)
                  guard.check(command)
                  if path_validator is not None:
                      path_validator(measured)
                      path_validator(command)
                  if self.rpc.set_right_joint_target(command, gripper_target=None, preview_time=.1) is False:
                      raise RuntimeError('Joint command rejected')
                  sent.append(command)
                  measured = self.observe(command, 'step')
                  if clearance_guard is not None:
                      self.record(phase='measured_clearance', distance_mm=1000*clearance_guard.observe(measured))
                  # Detect a limp/nonresponding arm well before the broad lag cap.
                  if expects_motion(command-start, float(np.linalg.norm(self.fk(command).translation()-self.fk(start).translation()))) and np.max(np.abs(measured-start)) < .0001:
                      stationary_since = stationary_since or time.monotonic()
                      if time.monotonic()-stationary_since > 1.:
                          raise RuntimeError('No tracking response: >=10 mm Cartesian or >=20 mrad joint commanded, <0.1 mrad measured for 1 s')
                  else:
                      stationary_since = None
                  deadline += 1/rate_hz
                  time.sleep(max(0, deadline-time.monotonic()))
              settle = EndpointSettle(epsilon=.0002)
              settle_start = time.monotonic()
              while True:
                  guard.check(target)
                  if path_validator is not None: path_validator(target)
                  if self.rpc.set_right_joint_target(target, gripper_target=None, preview_time=.1) is False:
                      raise RuntimeError('Endpoint command rejected')
                  measured = self.observe(target, 'final_settle')
                  if clearance_guard is not None: clearance_guard.observe(measured)
                  if path_validator is not None: path_validator(measured)
                  elapsed = time.monotonic()-settle_start
                  residual = float(np.max(np.abs(target-measured)))
                  reason = settle.update(elapsed, residual)
                  self.record(phase='settling_curve', elapsed_s=elapsed,
                              joint_residual_rad=residual,
                              residual_m=float(np.linalg.norm(self.fk(measured).translation()-self.fk(target).translation())))
                  if reason:
                      self.record(phase='settle_end', reason=reason, elapsed_s=elapsed)
                      break
                  time.sleep(1/rate_hz)
            except ContactStop as stop:
                self._back_off(stop, sent, rate_hz, start)
                return self.contact
            final = vector(self.rpc.get_right_joint_positions())
            if clearance_guard is not None:
                self.record(phase='clearance_complete', **clearance_guard.finish(final))
            error = float(np.linalg.norm(self.fk(final).translation()-self.fk(target).translation()))
            if position_tolerance_m is not None and error > position_tolerance_m:
                raise RuntimeError(f'Final position tracking stop: {error:.6f} m')
            self.record(phase='complete', position_error_m=error)
        except BaseException as exc:
            self.faulted = True
            self.record(phase='fault', error=str(exc))
            raise
        finally:
            # Both cleanup actions are attempted, even if one fails.
            try:
                final = self.hold()
                self.record(phase='hold_measured', q=final.tolist())
            finally:
                self.rpc.set_right_gain(HOLD_KP, HOLD_KD)
                self.record(phase='holding_gains', elapsed_s=time.monotonic()-begun)
