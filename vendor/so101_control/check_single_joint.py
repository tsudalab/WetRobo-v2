"""Isolated, 2-degree diagnostic for an in-range joint in observed clear space.

Other joint goal registers are not written. Hardware protection, measured raw
bounds, the native one-degree action cap, STOP, and telemetry guards stay active.
Existing stationary model-range discrepancies are recorded and those joints
must remain within 0.25 degree of their starting measurement throughout.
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
from control_policy import make_robot_config


def set_temporary_base_gain(bus, state):
    """RAM-only P comparison at a zero-error base hold; no torque/limit edits."""
    name = 'shoulder_pan'
    if any(v != 0 for v in g.read_many(bus, 'Status').values()):
        raise g.GuardStop('Hardware fault before gain comparison')
    if bus.read('Lock', name, normalize=False) != 1:
        raise g.GuardStop('EEPROM saving must remain locked')
    old = bus.read('P_Coefficient', name, normalize=False)
    if old != 16:
        raise g.GuardStop('Gain comparison requires the measured P=16 baseline')
    pos = bus.read('Present_Position', name, normalize=False)
    goal = bus.read('Goal_Position', name, normalize=False)
    if abs(pos - goal) > 1:
        raise g.GuardStop('Base must already hold its measured position')
    if bus.read('Torque_Enable', name, normalize=False) != 1:
        raise g.GuardStop('Base torque must already be enabled')
    state['restore_required'] = True
    bus.write('P_Coefficient', name, 32, normalize=False)
    if bus.read('P_Coefficient', name, normalize=False) != 32:
        raise g.GuardStop('Temporary gain readback failed')


def restore_base_gain(bus):
    if bus.read('Lock', 'shoulder_pan', normalize=False) != 1:
        raise g.GuardStop('EEPROM lock changed; gain restore needs inspection')
    bus.write('P_Coefficient', 'shoulder_pan', 16, normalize=False)
    if bus.read('P_Coefficient', 'shoulder_pan', normalize=False) != 16:
        raise g.GuardStop('Base gain restoration readback failed')


def validate_path(name, delta, q0, kin, calibration, bus, recover_nominal=False):
    if name not in ['shoulder_pan', 'elbow_flex', 'wrist_flex', 'wrist_roll']:
        raise g.GuardStop('Only isolated base, elbow or wrist diagnostics are supported')
    if not math.isfinite(delta) or not 0 < abs(delta) <= 2:
        raise g.GuardStop('Isolated diagnostic limited to 2 degrees')
    limits = {j.attrib['name']: tuple(math.degrees(float(j.find('limit').attrib[k]))
                                   for k in ['lower', 'upper'])
              for j in ET.parse(g.URDF).findall('joint')
              if j.attrib['name'] in g.NAMES[:-1]}
    lo, hi = limits[name]
    initial_violation = max(lo - q0[name], q0[name] - hi, 0)
    if not lo <= q0[name] + delta <= hi:
        raise g.GuardStop('Tested joint must end inside nominal limits')
    if initial_violation and not (recover_nominal and name == 'elbow_flex'):
        raise g.GuardStop('Outside-model elbow requires explicit inward recovery')
    t0 = kin.forward_kinematics(np.array([q0[n] for n in g.NAMES[:-1]])).copy()
    for alpha in np.linspace(0, 1, 41):
        q = q0.copy()
        q[name] += delta * alpha
        violation = max(lo - q[name], q[name] - hi, 0)
        if violation > initial_violation * (1 - alpha) + 1e-7:
            raise g.GuardStop('Nominal limit recovery must be monotonic')
        raw = bus._unnormalize({bus.motors[n].id: q[n] for n in g.NAMES})
        g.check_ranges({n: raw[bus.motors[n].id] for n in g.NAMES}, calibration)
        t = kin.forward_kinematics(np.array([q[n] for n in g.NAMES[:-1]])).copy()
        if np.linalg.norm(t[:3, 3] - t0[:3, 3]) > 0.010:
            raise g.GuardStop('Isolated diagnostic exceeds 10 mm tip envelope')
        if t[2, 3] < t0[2, 3] - 0.001:
            raise g.GuardStop('Diagnostic would lower the tip by over 1 mm')
    return {n: q0[n] for n in g.NAMES[:-1]
            if not limits[n][0] <= q0[n] <= limits[n][1]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--joint', required=True)
    p.add_argument('--delta', type=float, required=True)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--hold-seconds', type=float, default=2.0)
    p.add_argument('--compare-base-p32', action='store_true')
    p.add_argument('--bounded-pi', action='store_true')
    p.add_argument('--bounded-pd', action='store_true')
    p.add_argument('--recover-nominal', action='store_true')
    p.add_argument('--capture-hold', action='store_true',
                   help='Capture current measured hold before tuning, only within 1 degree of existing goal')
    args = p.parse_args()
    if args.bounded_pd and (args.bounded_pi or args.compare_base_p32 or args.joint != 'elbow_flex'
                            or abs(args.delta) > 2 or args.capture_hold):
        raise ValueError('Bounded PD is an isolated elbow test, <=2 degrees')
    tuned = args.bounded_pi or args.bounded_pd
    measured_envelope_deg = 2.5 if args.bounded_pd else 1.0
    if not math.isfinite(args.hold_seconds) or not 2 <= args.hold_seconds <= 10:
        raise ValueError('Hold observation must be between 2 and 10 seconds')
    if args.compare_base_p32 and (args.joint != 'shoulder_pan' or abs(args.delta) > 0.7):
        raise ValueError('Temporary gain comparison is restricted to the base, <=0.7 degree')
    if args.bounded_pi and (args.compare_base_p32 or args.joint not in ['shoulder_pan', 'elbow_flex', 'wrist_flex']
                           or abs(args.delta) > 0.7):
        raise ValueError('Bounded PI requires base/elbow/wrist flex, <=0.7 degree, and no other tuning mode')
    lock = (g.ROOT / 'arm.lock').open('a+')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    signal.signal(signal.SIGINT, g.stop_signal)
    signal.signal(signal.SIGTERM, g.stop_signal)
    robot = g.SOFollower(make_robot_config(
        port=g.PORT, id='my_awesome_follower_arm', use_degrees=True,
        disable_torque_on_disconnect=False, cameras={}))
    bus = robot.bus
    g.install_strict_reads(bus)
    tuning.add_registers(bus)
    report = {'joint': args.joint, 'delta_requested_deg': args.delta,
              'execute': args.execute, 'hold_seconds': args.hold_seconds,
              'compare_base_p32': args.compare_base_p32, 'unix_s': time.time(), 'samples': []}
    report['bounded_pi'] = args.bounded_pi
    report['bounded_pd'] = args.bounded_pd
    report['action_limit_deg'] = robot.config.max_relative_target
    active = False
    gain_state = {}
    pi_state = None
    try:
        bus.connect()
        if not bus.is_calibrated:
            raise g.GuardStop('Calibration mismatch')
        hw = {r: g.read_many(bus, r) for r in g.HARDWARE}
        report['hardware'] = hw
        g.health(bus, hw, robot.calibration)
        q0 = bus.sync_read('Present_Position')
        goals0 = g.read_many(bus, 'Goal_Position')
        if any(v != 1 for v in g.read_many(bus, 'Torque_Enable').values()):
            raise g.GuardStop('All joints must already be holding')
        kin = g.RobotKinematics(g.URDF, joint_names=g.NAMES[:-1])
        outside = validate_path(args.joint, args.delta, q0, kin, robot.calibration, bus,
                                args.recover_nominal)
        report.update(start=q0, unchanged_nominal_range_discrepancies=outside,
                      other_joint_goals_before=goals0)
        start_goal = q0[args.joint]
        if args.bounded_pd:
            normalized_goals = bus._normalize({bus.motors[n].id: v for n, v in goals0.items()})
            start_goal = normalized_goals[bus.motors[args.joint].id]
            offset = start_goal - q0[args.joint]
            if not min(0, args.delta) <= offset <= max(0, args.delta):
                raise g.GuardStop('Existing PD hold goal must lie within the inward test path')
            report['start_goal_deg'] = start_goal
        if tuned and not args.capture_hold:
            pi_state = tuning.prepare(bus, args.joint, max_hold_error_ticks=None if args.bounded_pd else 1)
            report['PI_original_settings'] = pi_state['original'].copy()
            report['PI_test_settings'] = (tuning.PD_VALUES if args.bounded_pd else tuning.TEST_VALUES).copy()
        print(json.dumps({k: v for k, v in report.items() if k != 'samples'}), flush=True)
        if not args.execute:
            report['result'] = 'preview; no register writes'
            return
        g.check_stop()
        active = True
        if args.capture_hold:
            fresh = g.health(bus, hw, robot.calibration)
            report['captured_hold_raw'] = tuning.capture_hold(bus, args.joint, fresh['Present_Position'])
            if tuned:
                pi_state = tuning.prepare(bus, args.joint)
                report['PI_original_settings'] = pi_state['original'].copy()
                report['PI_test_settings'] = (tuning.PD_VALUES if args.bounded_pd else tuning.TEST_VALUES).copy()
        if args.compare_base_p32:
            set_temporary_base_gain(bus, gain_state)
            report['temporary_base_P'] = 32
        if args.bounded_pi:
            tuning.apply(bus, pi_state)
        if args.bounded_pd:
            tuning.apply_pd(bus, pi_state)
        start = time.monotonic()
        previous_goal = start_goal
        while True:
            tick = time.monotonic()
            state = g.health(bus, hw, robot.calibration)
            measured_ids = bus._normalize({bus.motors[n].id: raw
                                          for n, raw in state['Present_Position'].items()})
            measured = {bus._id_to_name(i): q for i, q in measured_ids.items()}
            if any(abs(measured[n] - q0[n]) > 0.25 for n in g.NAMES if n != args.joint):
                raise g.GuardStop('An uncommanded joint moved over 0.25 degrees/percent',
                                  diagnostic={'measured': measured, 'initial': q0, 'feedback': state})
            if (args.compare_base_p32 or tuned) and abs(measured[args.joint] - q0[args.joint]) > measured_envelope_deg:
                raise g.GuardStop('Gain comparison exceeded its measured movement envelope', diagnostic=state)
            if tuned and (abs(state['Present_Load'][args.joint]) > 200
                                    or abs(state['Present_Current'][args.joint]) > 50):
                raise g.GuardStop('Bounded PI drive/current guard', diagnostic=state)
            elapsed = tick - start
            t = min(elapsed / 6.0, 1.0)
            alpha = 10*t**3 - 15*t**4 + 6*t**5
            goal = start_goal + (q0[args.joint] + args.delta - start_goal) * alpha
            error = goal - measured[args.joint]
            sample = {'elapsed': elapsed, 'goal': goal,
                'measured': measured, 'error': error,
                'load_raw': state['Present_Load'], 'current_raw': state['Present_Current'],
                'voltage_raw': state['Present_Voltage'], 'temperature_C': state['Present_Temperature'],
                'status': state['Status']}
            report['samples'].append(sample)
            g.check_stop()
            sent = robot.send_action({f'{args.joint}.pos': goal})
            motor_id = bus.motors[args.joint].id
            expected_raw = bus._unnormalize({motor_id: sent[f'{args.joint}.pos']})[motor_id]
            readback_raw = bus.read('Goal_Position', args.joint, normalize=False)
            sample.update(expected_goal_raw=expected_raw, readback_goal_raw=readback_raw,
                          velocity_raw=bus.read('Present_Velocity', args.joint, normalize=False),
                          moving_raw=bus.read('Moving', args.joint, normalize=False))
            if readback_raw != expected_raw:
                raise g.GuardStop(f'Goal readback mismatch: {readback_raw} != {expected_raw}')
            previous_goal = goal
            if elapsed >= 6.0 + args.hold_seconds:
                break
            if time.monotonic() - tick > 0.3:
                raise g.GuardStop('Telemetry timeout')
            time.sleep(max(0, 0.05 - (time.monotonic() - tick)))
        report['result'] = 'diagnostic completed'
    except BaseException as exc:
        report.update(result='stopped', error=str(exc))
        report['diagnostic'] = getattr(exc, 'diagnostic', None)
        raise
    finally:
        if bus.is_connected:
            if active:
                try:
                    if pi_state is not None:
                        tuning.disable_integrator(bus, pi_state)
                    if all(v == 0 for v in g.read_many(bus, 'Status').values()):
                        raw = g.read_many(bus, 'Present_Position')
                        g.check_ranges(raw, robot.calibration)
                        if args.bounded_pd and report.get('result') == 'diagnostic completed':
                            report['stop_action'] = 'preserve final PD hold target to avoid rebase drift'
                        else:
                            bus.write('Goal_Position', args.joint, raw[args.joint], normalize=False)
                            report['stop_action'] = 'tested joint holds measured position'
                    else:
                        report['stop_action'] = 'hardware fault preserved; no write'
                    report['final'] = bus.sync_read('Present_Position')
                    report['other_joint_goals_after'] = g.read_many(bus, 'Goal_Position')
                except Exception as exc:
                    report['hold_error'] = str(exc)
            if pi_state is not None and pi_state['changed']:
                try:
                    report['PI_restored_settings'] = tuning.restore(bus, pi_state)
                except Exception as exc:
                    report['PI_restore_error'] = str(exc)
            if gain_state.get('restore_required'):
                try:
                    restore_base_gain(bus)
                    report['base_P_restored'] = 16
                except Exception as exc:
                    report['gain_restore_error'] = str(exc)
            bus.disconnect(disable_torque=False)
        path = g.ROOT / f'isolated-{time.time_ns()}.json'
        path.write_text(json.dumps(report, indent=2))
        print(json.dumps({'report': str(path), 'result': report.get('result'),
                          'error': report.get('error'), 'final': report.get('final')}), flush=True)
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


if __name__ == '__main__':
    main()
