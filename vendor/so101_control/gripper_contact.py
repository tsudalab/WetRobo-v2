"""Camera-reviewed gripper opening/closing with contact detection; preview default.

Uses the existing P16/D32/I0 gains, hardware protection, strict feedback and
shared lock. A contact candidate requires load, current, lag AND stopped motion;
it is not proof of an object grasp. Visually verify before lifting.
"""
import argparse
from collections import deque
import fcntl
import json
import math
import signal
import time

import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config
from move_compliant import normalise
from test_detached_servo import prime_at_present

SPEED_PERCENT_S = 8.0
MAX_CURRENT_RAW = 30
MAX_LOAD_RAW = 180


def contact_candidate(history, goal):
    if len(history) < 5 or history[-1]['t']-history[0]['t'] < .2:
        return False
    return (max(x['position'] for x in history)-min(x['position'] for x in history) < .3
            and all(x['position']-goal > .8 and abs(x['load']) >= 50
                    and abs(x['current']) >= 5 for x in history))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--percent', required=True, type=float)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--resume-gripper', action='store_true',help='Prime and enable only motor 6 after reviewed reassembly; requires execute')
    parser.add_argument('--contact-preload-percent',type=float,default=.8,
                        help='Elastic preload after visually reviewed contact, 0.2..2 percent')
    parser.add_argument('--speed-percent-s',type=float,default=SPEED_PERCENT_S,
                        help='Peak closing/opening trajectory speed, 1..8 percent/s')
    parser.add_argument('--thermal-monitor', choices=['temperature','firmware'], default='temperature')
    args = parser.parse_args()
    if args.resume_gripper and not args.execute:
        parser.error('--resume-gripper requires --execute; inspect_state.py provides a read-only snapshot')
    return run(args)


def run(args, session=None):
    """Reuse the existing gripper controller without reconnecting or subprocesses."""
    if session is not None and args.resume_gripper:
        raise ValueError('Commissioning remains an explicit standalone operation')
    if not math.isfinite(args.percent) or not 0 <= args.percent <= 40:
        raise ValueError('Reviewed gripper opening must be between 0 and 40 percent')
    if not math.isfinite(args.contact_preload_percent) or not .2 <= args.contact_preload_percent <= 2:
        raise ValueError('Contact preload must be within 0.2..2 percent')
    if not math.isfinite(args.speed_percent_s) or not 1 <= args.speed_percent_s <= SPEED_PERCENT_S:
        raise ValueError('Gripper speed must be within 1..8 percent/s')
    lock = None
    if session is None:
        lock = (g.ROOT/'arm.lock').open('a+')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        signal.signal(signal.SIGINT,g.stop_signal)
        signal.signal(signal.SIGTERM,g.stop_signal)
    robot = session.robot if session else g.SOFollower(make_robot_config(
        port=g.PORT,id='my_awesome_follower_arm',
        use_degrees=True,disable_torque_on_disconnect=False,cameras={}))
    bus = robot.bus
    if session is None:
        g.install_strict_reads(bus)
        tuning.add_registers(bus)
    state = None
    active = False
    resumed = False
    stop_path = g.ROOT/'STOP'
    saved_stop = stop_path.read_text() if stop_path.exists() else 'Gripper commissioning stopped.\n'
    report = {'execute':args.execute,'target_percent':args.percent,'unix_s':time.time(),
              'contact_preload_percent':args.contact_preload_percent,
              'speed_percent_s':args.speed_percent_s,
              'thermal_monitor':args.thermal_monitor,'samples':[],
              'max_current_raw':MAX_CURRENT_RAW,'max_load_raw':MAX_LOAD_RAW}
    try:
        if session is None:
            bus.connect()
        torque = g.read_many(bus,'Torque_Enable')
        if not bus.is_calibrated or any(torque[n] != 1 for n in g.NAMES[:-1]):
            raise g.GuardStop('Calibrated arm with five holding joints required')
        if torque['gripper'] != (0 if args.resume_gripper else 1):
            raise g.GuardStop('Unexpected gripper torque state')
        hw = {reg:g.read_many(bus,reg) for reg in g.HARDWARE+['Unloading_Condition']}
        if args.resume_gripper:
            # Existing user authorization covers this reassembly test. A new
            # STOP request during the operation remains authoritative.
            if stop_path.exists():stop_path.unlink()
            resumed = True
        initial = g.health(bus,hw,robot.calibration,thermal_monitor=args.thermal_monitor)
        q0 = normalise(bus,initial['Present_Position'])
        old_goal = q0['gripper'] if args.resume_gripper else normalise(bus,g.read_many(bus,'Goal_Position'))['gripper']
        if abs(old_goal-q0['gripper']) > 2:
            raise g.GuardStop('Resolve existing gripper contact/holding target before a new command')
        if bus.read('Lock','gripper',normalize=False) != 1 or bus.read('Phase','gripper',normalize=False) != 12:
            raise g.GuardStop('Unexpected gripper lock/profile configuration')
        original = {reg:bus.read(reg,'gripper',normalize=False) for reg in tuning.REGISTERS}
        if [original[r] for r in ['P_Coefficient','D_Coefficient','I_Coefficient']] != [16,32,0]:
            raise g.GuardStop('Unexpected gripper baseline gains')
        duration = max(1.5,1.875*abs(args.percent-old_goal)/args.speed_percent_s)
        closing = args.percent < q0['gripper']
        report.update(start=q0,initial_goal=old_goal,duration_s=duration,hardware=hw)
        if session is None:
            print(json.dumps({k:v for k,v in report.items() if k not in ['samples','hardware']}),flush=True)
        if not args.execute:
            report['result']='preview; no writes'
            return report
        g.check_stop()
        state = {'name':'gripper','original':original,'changed':[]}
        active = True
        for reg,value in [('Goal_Velocity',100),('Acceleration',2)]:
            tuning.write_verified(bus,state,reg,value)
        if args.resume_gripper:
            prime_at_present(bus,robot.calibration,initial['Present_Position']['gripper'])
        start = time.monotonic()
        history = deque()
        settled = None
        goal = old_goal
        while True:
            tick = time.monotonic()
            data = g.health(bus,hw,robot.calibration,thermal_monitor=args.thermal_monitor)
            if session is not None:
                session.record_feedback(data)
            q = normalise(bus,data['Present_Position'])
            if any(abs(q[n]-q0[n]) > 1 for n in g.NAMES[:-1]):
                raise g.GuardStop('Arm displaced during gripper operation',diagnostic=data)
            current,load = data['Present_Current']['gripper'],data['Present_Load']['gripper']
            if abs(current)>MAX_CURRENT_RAW or abs(load)>MAX_LOAD_RAW:
                raise g.GuardStop('Gripper drive/current guard',diagnostic=data)
            sample={'t':tick-start,'position':q['gripper'],'goal':goal,'current':current,'load':load,
                    'temperature_C':data['Present_Temperature']}
            report['samples'].append(sample)
            history.append(sample)
            while len(history)>1 and tick-start-history[0]['t']>.25:
                history.popleft()
            if closing and contact_candidate(history,goal):
                # Replace further closing with a small elastic preload. Do not
                # continue to the closed target through a contacted object.
                hold=max(args.percent,q['gripper']-args.contact_preload_percent)
                g.check_stop()
                sent=robot.send_action({'gripper.pos':hold})
                raw=bus._unnormalize({bus.motors['gripper'].id:sent['gripper.pos']})[bus.motors['gripper'].id]
                if bus.read('Goal_Position','gripper',normalize=False)!=raw:
                    raise g.GuardStop('Gripper preload readback mismatch')
                report.update(result='contact candidate; preload held',contact_position=q['gripper'],
                              held_goal=sent['gripper.pos'])
                break
            progress=min(1,(tick-start)/duration)
            goal=old_goal+g.trajectory_fraction(progress,'gripper')*(args.percent-old_goal)
            g.check_stop()
            sent=robot.send_action({'gripper.pos':goal})
            raw=bus._unnormalize({bus.motors['gripper'].id:sent['gripper.pos']})[bus.motors['gripper'].id]
            if bus.read('Goal_Position','gripper',normalize=False)!=raw:
                raise g.GuardStop('Gripper goal readback mismatch')
            if progress>=1 and abs(q['gripper']-args.percent)<1:
                settled=tick if settled is None else settled
                if tick-settled>=.25:
                    report['result']='target reached; no contact detected'
                    break
            else:
                settled=None
            if tick-start > duration+4:
                raise g.GuardStop('Gripper did not complete',diagnostic=data)
            if time.monotonic()-tick > .3:
                raise g.GuardStop('Gripper telemetry loop timeout')
            time.sleep(max(0,.02-(time.monotonic()-tick)))
        # Verify holding telemetry without continuing to squeeze.
        for _ in range(15):
            data=g.health(bus,hw,robot.calibration,thermal_monitor=args.thermal_monitor)
            q=normalise(bus,data['Present_Position'])
            if any(abs(q[n]-q0[n])>1 for n in g.NAMES[:-1]):
                raise g.GuardStop('Arm displaced during gripper holding',diagnostic=data)
            if abs(data['Present_Current']['gripper'])>MAX_CURRENT_RAW or abs(data['Present_Load']['gripper'])>MAX_LOAD_RAW:
                raise g.GuardStop('Gripper holding guard',diagnostic=data)
            time.sleep(.02)
        report['holding_feedback']=data
    except BaseException as exc:
        report.update(result='stopped',error=str(exc),diagnostic=getattr(exc,'diagnostic',None))
        exc.report = report
        raise
    finally:
        if bus.is_connected:
            if resumed and report.get('result')=='stopped':
                try:
                    bus.write('Torque_Enable','gripper',0,normalize=False)
                    if bus.read('Torque_Enable','gripper',normalize=False)!=0:
                        raise g.GuardStop('Gripper disable readback failed')
                except Exception as exc:report['disable_error']=str(exc)
            elif active and report.get('result')=='stopped':
                try:
                    if all(v==0 for v in g.read_many(bus,'Status').values()):
                        raw=g.read_many(bus,'Present_Position')
                        g.check_ranges(raw,robot.calibration)
                        bus.write('Goal_Position','gripper',raw['gripper'],normalize=False)
                except Exception as exc:report['hold_error']=str(exc)
            if state is not None:
                try:report['restored_settings']=tuning.restore(bus,state)
                except Exception as exc:report['restore_error']=str(exc)
            try:report['final']=normalise(bus,g.read_many(bus,'Present_Position'))
            except Exception as exc:report['final_read_error']=str(exc)
            if session is None:
                bus.disconnect(disable_torque=False)
        if resumed and report.get('result')=='stopped' and not stop_path.exists():
            stop_path.write_text(saved_stop)
        path=g.ROOT/f'gripper-{time.time_ns()}.json'
        report['report'] = str(path)
        path.write_text(json.dumps(report,indent=2))
        if session is None:
            print(json.dumps({'report':str(path),'result':report.get('result'),'error':report.get('error'),
                              'final':report.get('final')}),flush=True)
        if lock is not None:
            fcntl.flock(lock,fcntl.LOCK_UN)
            lock.close()
    return report


if __name__=='__main__':main()
