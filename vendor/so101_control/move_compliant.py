"""Short, camera-reviewed SO-101 motion with PD control and approximate tracking.

Keeps the existing holding goals and uses no integral term. Default is preview.
Gain/profile changes are volatile and restored. Relative command clipping is
disabled by the persisted user policy; geometric and hardware checks apply.
"""
import argparse
import fcntl
import json
import math
import signal
import time
import xml.etree.ElementTree as ET

import numpy as np
import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config, read_policy
from temperature_verification import confirm_temperature

COMPLETION_TOLERANCE_DEG = 2.5
MAX_DRIVE_RAW = 400
MOTION_POLICY = read_policy()['motion']


def segment_duration(delta, lead=False):
    # The quintic interpolation peaks at 1.875 times its mean speed. A led
    # shoulder moves in half the segment time, so allow for that factor.
    excursion = max(abs(v) * (2 if lead and n == 'shoulder_lift' else 1)
                    for n, v in delta.items())
    return max(MOTION_POLICY['minimum_segment_duration_s'],
               1.875 * excursion / MOTION_POLICY['joint_peak_speed_deg_s'])


def normalise(bus, raw):
    values = bus._normalize({bus.motors[n].id: v for n, v in raw.items()})
    return {bus._id_to_name(i): v for i, v in values.items()}


def reference(qhold, qend, progress, lead):
    return {n: qhold[n] + g.trajectory_fraction(progress, n, lead) * (qend[n] - qhold[n])
            for n in g.NAMES}


def check_tip_envelope(tip, tip0, floor_z):
    if (not np.all(np.isfinite(tip)) or tip[2] < floor_z
            or np.linalg.norm(tip-tip0) > MOTION_POLICY['maximum_tip_displacement_m']):
        raise g.GuardStop('Tip left the reviewed spatial envelope')


def validate(q0, qhold, qend, delta, lead, kin, bus, calibration, floor_z=None):
    limits = {j.attrib['name']: tuple(math.degrees(float(j.find('limit').attrib[k]))
                                   for k in ['lower', 'upper'])
              for j in ET.parse(g.URDF).findall('joint') if j.attrib['name'] in g.NAMES[:-1]}
    tip0 = kin.forward_kinematics(np.array([q0[n] for n in g.NAMES[:-1]])).copy()[:3, 3]
    floor_z = tip0[2]-.001 if floor_z is None else floor_z
    if not math.isfinite(floor_z) or tip0[2] < floor_z:
        raise g.GuardStop('Initial tip is outside the reviewed height boundary')
    previous = {n: max(limits[n][0] - q0[n], q0[n] - limits[n][1], 0) for n in delta}
    points = [{n: q0[n] + a*(qhold[n]-q0[n]) for n in g.NAMES} for a in np.linspace(0, 1, 11)]
    points += [reference(qhold, qend, a, lead) for a in np.linspace(0, 1, 81)]
    for q in points:
        raw = bus._unnormalize({bus.motors[n].id: v for n, v in q.items()})
        g.check_ranges({bus._id_to_name(i): v for i, v in raw.items()}, calibration)
        for n in delta:
            lo, hi = limits[n]
            violation = max(lo-q[n], q[n]-hi, 0)
            if violation > previous[n] + 1e-7:
                raise g.GuardStop(f'{n}: planned motion worsens nominal range violation')
            previous[n] = violation
        tip = kin.forward_kinematics(np.array([q[n] for n in g.NAMES[:-1]])).copy()[:3, 3]
        check_tip_envelope(tip, tip0, floor_z)
    if any(v > 1e-7 for v in previous.values()):
        raise g.GuardStop('Moving joints must finish inside nominal limits')
    return tip0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--delta', required=True)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--simultaneous', action='store_true',
                   help='Move shoulder and elbow together after spatial-path review')
    p.add_argument('--tip-floor-z-m', type=float,
                   help='Explicit reviewed minimum tool height in the robot model frame')
    p.add_argument('--thermal-monitor', choices=['temperature','firmware'], default='temperature',
                   help='Firmware mode requires enabled hardware thermal unloading at <=70 C; raw temperature remains logged')
    args = p.parse_args()
    return run(args)


def run(args, session=None):
    """Run the same controller in a CLI process or an exclusive persistent session."""
    delta = json.loads(args.delta)
    if (not delta or not set(delta) <= set(g.NAMES[:-1])
            or any(not math.isfinite(v) or not 0 < abs(v) <= MOTION_POLICY[
                'maximum_wrist_roll_delta_deg' if n == 'wrist_roll' else 'maximum_segment_joint_delta_deg']
                   for n, v in delta.items())):
        raise ValueError('Segment exceeds the configured joint excursion')
    lead = (not args.simultaneous and set(delta) == {'shoulder_lift', 'elbow_flex'}
            and delta['shoulder_lift'] > 0 > delta['elbow_flex'])
    duration = segment_duration(delta, lead)
    lock = None
    if session is None:
        lock = (g.ROOT/'arm.lock').open('a+')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        signal.signal(signal.SIGINT, g.stop_signal)
        signal.signal(signal.SIGTERM, g.stop_signal)
    robot = session.robot if session else g.SOFollower(make_robot_config(
        port=g.PORT, id='my_awesome_follower_arm',
        use_degrees=True, disable_torque_on_disconnect=False, cameras={}))
    bus = robot.bus
    if session is None:
        g.install_strict_reads(bus)
        tuning.add_registers(bus)
    kin = session.kin if session else g.RobotKinematics(g.URDF, joint_names=g.NAMES[:-1])
    report = {'execute': args.execute, 'delta': delta, 'elbow_lead': lead, 'samples': [],
              'temperature_verifications': [],
              'thermal_monitor': args.thermal_monitor,
              'unix_s': time.time(), 'action_limit_deg': robot.config.max_relative_target,
              'trajectory_duration_s': duration, 'motion_policy': MOTION_POLICY,
              'completion_tolerance_deg': COMPLETION_TOLERANCE_DEG, 'max_drive_raw': MAX_DRIVE_RAW}
    states = []
    active = False
    try:
        if session is None:
            bus.connect()
        if not bus.is_calibrated or any(v != 1 for v in g.read_many(bus, 'Torque_Enable').values()):
            raise g.GuardStop('Calibrated, already holding arm required')
        hw = {reg: g.read_many(bus, reg) for reg in g.HARDWARE}
        hw['Unloading_Condition'] = g.read_many(bus, 'Unloading_Condition')
        initial = g.health(bus, hw, robot.calibration, thermal_monitor=args.thermal_monitor)
        q0 = normalise(bus, initial['Present_Position'])
        old_goals = normalise(bus, g.read_many(bus, 'Goal_Position'))
        qhold = {n: old_goals[n] if n in delta else q0[n] for n in g.NAMES}
        qend = {n: q0[n] + delta.get(n, 0) for n in g.NAMES}
        tip0 = validate(q0, qhold, qend, delta, lead, kin, bus, robot.calibration,
                        floor_z=args.tip_floor_z_m)
        floor_z = tip0[2]-.001 if args.tip_floor_z_m is None else args.tip_floor_z_m
        report.update(start=q0, initial_goals=qhold, target=qend, hardware=hw,
                      reviewed_tip_floor_z_m=floor_z)
        if session is None:
            print(json.dumps({k:v for k,v in report.items() if k not in ['samples','hardware']}), flush=True)
        if not args.execute:
            report['result'] = 'preview; no writes'
            return report
        g.check_stop()
        active = True
        for n in delta:
            if lead and n == 'shoulder_lift':
                continue
            state = tuning.prepare(bus, n, max_hold_error_ticks=None)
            states.append(state)
            tuning.apply_pd(bus, state)
        start = previous_tick = time.monotonic()
        phase = 0.0
        settled = None
        last_motion = start
        anchor = q0.copy()
        previous_healthy = initial
        while True:
            tick = time.monotonic()
            try:
                data = g.health(bus, hw, robot.calibration, thermal_monitor=args.thermal_monitor)
            except g.TemperatureGuardStop as exc:
                print(json.dumps({'event':'temperature threshold; position updates suspended',
                                  'error':str(exc)}),flush=True)
                data = confirm_temperature(bus, hw, robot.calibration, exc, previous_healthy,
                                           report['temperature_verifications'])
                # Preserve path phase across the read-only pause; never catch
                # up by jumping the position reference after verification.
                tick = previous_tick = time.monotonic()
                settled = None
            previous_healthy = data
            if session is not None:
                session.record_feedback(data)
            q = normalise(bus, data['Present_Position'])
            tip = kin.forward_kinematics(np.array([q[n] for n in g.NAMES[:-1]])).copy()[:3,3]
            check_tip_envelope(tip, tip0, floor_z)
            for n in delta:
                if abs(data['Present_Load'][n]) > MAX_DRIVE_RAW or abs(data['Present_Current'][n]) > 50:
                    raise g.GuardStop(f'{n}: drive/current guard', diagnostic=data)
                if abs(q[n]-q0[n]) > abs(delta[n])+1:
                    raise g.GuardStop(f'{n}: measured movement envelope', diagnostic=data)
            if any(abs(q[n]-q0[n]) > MOTION_POLICY['passive_joint_drift_tolerance_deg']
                   for n in g.NAMES if n not in delta):
                raise g.GuardStop('Uncommanded joint displacement', diagnostic=data)
            if any(abs(q[n]-anchor[n]) >= .08 for n in delta):
                last_motion = tick
                anchor = q.copy()
            if tick-start > 90 or tick-last_motion > 15:
                raise g.GuardStop('Motion timed out without completing', diagnostic=data)
            waiting_for_clearance = lead and phase >= .5 and len(states) == 1
            if waiting_for_clearance and tip[2] >= tip0[2]+.005:
                state = tuning.prepare(bus, 'shoulder_lift', max_hold_error_ticks=None)
                states.append(state)
                tuning.apply_pd(bus, state)
                waiting_for_clearance = False
            candidate = min(1.0, phase + min(tick-previous_tick, .05)/duration)
            previous_tick = tick
            if lead and len(states) == 1:
                candidate = min(candidate, .5)
            if not waiting_for_clearance:
                phase = candidate
            goals = reference(qhold, qend, phase, lead)
            names = [s['name'] for s in states]
            g.check_stop()
            sent = robot.send_action({f'{n}.pos': goals[n] for n in names})
            raw = bus._unnormalize({bus.motors[n].id: sent[f'{n}.pos'] for n in names})
            for n in names:
                if bus.read('Goal_Position', n, normalize=False) != raw[bus.motors[n].id]:
                    raise g.GuardStop(f'{n}: goal readback mismatch')
            report['samples'].append({'elapsed_s':tick-start, 'progress':phase, 'measured':q,
                'goal':goals, 'load_raw':data['Present_Load'], 'current_raw':data['Present_Current'],
                'temperature_C':data['Present_Temperature']})
            if phase >= 1 and all(abs(qend[n]-q[n]) <= COMPLETION_TOLERANCE_DEG for n in delta):
                settled = tick if settled is None else settled
                if tick-settled >= MOTION_POLICY['completion_settle_s']:
                    break
            else:
                settled = None
            if time.monotonic()-tick > .3:
                raise g.GuardStop('Telemetry loop timeout')
            time.sleep(max(0,MOTION_POLICY['control_period_s']-(time.monotonic()-tick)))
        report['result'] = 'completed; final target held'
    except BaseException as exc:
        report.update(result='stopped', error=str(exc), diagnostic=getattr(exc,'diagnostic',None))
        exc.report = report
        report['recent_read_packets'] = list(getattr(bus.packet_handler, '_recent_read_packets', []))
        raise
    finally:
        if bus.is_connected:
            if active and report.get('result') != 'completed; final target held':
                try:
                    if all(v == 0 for v in g.read_many(bus,'Status').values()):
                        raw = g.read_many(bus,'Present_Position')
                        g.check_ranges(raw,robot.calibration)
                        for state in states:
                            n = state['name']
                            bus.write('Goal_Position',n,raw[n],normalize=False)
                except Exception as exc:
                    report['hold_error'] = str(exc)
            report['restored_settings'] = {}
            for state in reversed(states):
                # a garbled servo read (TelemetryIntegrityError) once failed this restore and left the
                # raised gains in place, so resume refused (partnerlab, 2026-11-07): try a few times
                for attempt in range(4):
                    try:
                        report['restored_settings'][state['name']] = tuning.restore(bus,state)
                        break
                    except Exception as exc:
                        report.setdefault('restore_errors',[]).append(f"{state['name']} attempt {attempt+1}: {exc}")
                        time.sleep(0.2)
            try:
                report['final'] = normalise(bus,g.read_many(bus,'Present_Position'))
            except Exception as exc:
                report['final_read_error'] = str(exc)
            if session is None:
                bus.disconnect(disable_torque=False)
        path = g.ROOT/f'compliant-{time.time_ns()}.json'
        report['report'] = str(path)
        path.write_text(json.dumps(report,indent=2))
        if session is None:
            print(json.dumps({'report':str(path),'result':report.get('result'),
                              'error':report.get('error'),'final':report.get('final')}),flush=True)
        if lock is not None:
            fcntl.flock(lock,fcntl.LOCK_UN)
            lock.close()
    return report


if __name__ == '__main__':
    main()
