"""Gripper servo diagnostic, detached or camera-reviewed mounted; preview default.

Only motor 6 is commanded. Prime current position before enabling, preserve all
other holding goals, retain hardware protections, disable motor 6 on every exit.
The shared STOP marker is restored after this explicitly requested test.
"""
import argparse
import fcntl
import json
import math
import signal
import time

import guarded_so101 as g
import bounded_servo_tuning as tuning
from coherent_telemetry import read_feedback
from control_policy import make_robot_config

TICK_DEG=360/4095


def prime_at_present(bus,calibration,expected_raw):
    if bus.read('Torque_Enable','gripper',normalize=False)!=0:
        raise g.GuardStop('Detached gripper must start with torque off')
    if any(v!=0 for v in g.read_many(bus,'Status').values()):
        raise g.GuardStop('Hardware fault before priming')
    raw=bus.read('Present_Position','gripper',normalize=False)
    g.check_ranges({'gripper':raw},calibration)
    if abs(raw-expected_raw)>2:
        raise g.GuardStop('Detached servo moved before enabling')
    bus.write('Goal_Position','gripper',raw,normalize=False)
    if bus.read('Goal_Position','gripper',normalize=False)!=raw:
        raise g.GuardStop('Primed goal readback mismatch')
    if any(v!=0 for v in g.read_many(bus,'Status').values()):
        raise g.GuardStop('Hardware fault after priming')
    if abs(bus.read('Present_Position','gripper',normalize=False)-raw)>1:
        raise g.GuardStop('Detached servo moved during priming')
    bus.write('Torque_Enable','gripper',1,normalize=False)
    if bus.read('Torque_Enable','gripper',normalize=False)!=1:
        raise g.GuardStop('Gripper enable readback failed')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--delta-deg',type=float,default=-12)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--mounted',action='store_true',help='Mounted gripper with reviewed free jaw clearance')
    args=p.parse_args()
    if not math.isfinite(args.delta_deg) or not 2<=abs(args.delta_deg)<=24:
        raise ValueError('Reviewed servo test requires 2..24 degrees')
    lock=(g.ROOT/'arm.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    signal.signal(signal.SIGINT,g.stop_signal)
    signal.signal(signal.SIGTERM,g.stop_signal)
    stop_path=g.ROOT/'STOP'
    saved_stop=stop_path.read_text() if stop_path.exists() else 'Gripper diagnostic ended; review result before resuming.\n'
    robot=g.SOFollower(make_robot_config(port=g.PORT,id='my_awesome_follower_arm',
        use_degrees=True,disable_torque_on_disconnect=False,cameras={}))
    bus=robot.bus
    g.install_strict_reads(bus)
    tuning.add_registers(bus)
    report={'unix_s':time.time(),'execute':args.execute,'delta_deg':args.delta_deg,
            'thermal_monitor':'firmware','samples':[],'segments':[],'only_commanded_motor':6,
            'assembly':'mounted' if args.mounted else 'detached'}
    state=None
    active=False
    goals0=None
    try:
        bus.connect()
        if not bus.is_calibrated:raise g.GuardStop('Calibration mismatch')
        before=read_feedback(bus)
        raw0=before['Present_Position']['gripper']
        target=raw0+round(args.delta_deg/TICK_DEG)
        g.check_ranges(before['Present_Position'],robot.calibration)
        g.check_ranges({'gripper':target},robot.calibration)
        torque=g.read_many(bus,'Torque_Enable')
        if torque['gripper']!=0 or any(torque[n]!=1 for n in g.NAMES[:-1]):
            raise g.GuardStop('Only detached gripper must be torque-off; arm holding')
        if any(v!=0 for v in before['Status'].values()):raise g.GuardStop('Hardware fault at startup')
        hw={reg:g.read_many(bus,reg) for reg in g.HARDWARE+['Unloading_Condition']}
        goals0=g.read_many(bus,'Goal_Position')
        original={reg:bus.read(reg,'gripper',normalize=False) for reg in tuning.REGISTERS}
        if [original[r] for r in ['P_Coefficient','D_Coefficient','I_Coefficient']] != [16,32,0]:
            raise g.GuardStop('Unexpected baseline gains')
        if bus.read('Lock','gripper',normalize=False)!=1 or bus.read('Phase','gripper',normalize=False)!=12:
            raise g.GuardStop('Unexpected lock/profile')
        duration=max(1.5,1.875*abs(args.delta_deg)/5)
        report.update(start_raw=raw0,target_raw=target,return_raw=raw0,before=before,
                      original_goals=goals0,hardware=hw,segment_duration_s=duration)
        print(json.dumps({k:v for k,v in report.items() if k not in ['samples','segments','hardware','before','original_goals']}),flush=True)
        if not args.execute:
            report['result']='preview; no writes'
            return
        # Resume only this explicitly requested, camera-reviewed diagnostic;
        # honor any NEW STOP request.
        if stop_path.exists():stop_path.unlink()
        active=True
        g.health(bus,hw,robot.calibration,thermal_monitor='firmware')
        state={'name':'gripper','original':original,'changed':[]}
        for reg,val in [('Goal_Velocity',100),('Acceleration',2)]:
            tuning.write_verified(bus,state,reg,val)
        prime_at_present(bus,robot.calibration,raw0)
        for stage,(start_raw,end_raw) in enumerate([(raw0,target),(target,raw0)]):
            start=time.monotonic()
            settled=None
            first_raw=None
            while True:
                tick=time.monotonic()
                data=g.health(bus,hw,robot.calibration,thermal_monitor='firmware')
                raw=data['Present_Position']['gripper']
                if first_raw is None:first_raw=raw
                current,load=data['Present_Current']['gripper'],data['Present_Load']['gripper']
                if abs(current)>30 or abs(load)>180:
                    raise g.GuardStop('Detached gripper drive/current guard',diagnostic=data)
                if any(abs(data['Present_Position'][n]-before['Present_Position'][n])*TICK_DEG>1 for n in g.NAMES[:-1]):
                    raise g.GuardStop('Arm displaced during detached-servo test',diagnostic=data)
                if not min(raw0,target)-12<=raw<=max(raw0,target)+12:
                    raise g.GuardStop('Detached servo left reviewed movement envelope',diagnostic=data)
                progress=min(1,(tick-start)/duration)
                goal=round(start_raw+g.trajectory_fraction(progress,'gripper')*(end_raw-start_raw))
                bus.write('Goal_Position','gripper',goal,normalize=False)
                if bus.read('Goal_Position','gripper',normalize=False)!=goal:
                    raise g.GuardStop('Detached servo goal mismatch')
                report['samples'].append({'stage':stage,'t':tick-start,'raw':raw,'goal':goal,
                    'current_raw':current,'load_raw':load,'temperature_C':data['Present_Temperature']['gripper']})
                if progress>=1 and abs(raw-end_raw)*TICK_DEG<1:
                    settled=tick if settled is None else settled
                    if tick-settled>=.25:
                        report['segments'].append({'stage':stage,'first_raw':first_raw,'final_raw':raw,
                            'measured_delta_deg':(raw-first_raw)*TICK_DEG,'elapsed_s':tick-start})
                        break
                else:settled=None
                if tick-start>duration+3:raise g.GuardStop('Detached servo failed to complete',diagnostic=data)
                if time.monotonic()-tick>.3:raise g.GuardStop('Detached servo telemetry timeout')
                time.sleep(max(0,.02-(time.monotonic()-tick)))
        report['result']='outward and return movements completed'
    except BaseException as exc:
        report.update(result='stopped',error=str(exc),diagnostic=getattr(exc,'diagnostic',None))
        raise
    finally:
        if bus.is_connected:
            if active:
                try:
                    bus.write('Torque_Enable','gripper',0,normalize=False)
                    if bus.read('Torque_Enable','gripper',normalize=False)!=0:
                        raise g.GuardStop('Gripper torque-off readback failed')
                except Exception as exc:report['disable_error']=str(exc)
            if state is not None:
                try:report['restored_settings']=tuning.restore(bus,state)
                except Exception as exc:report['restore_error']=str(exc)
            try:
                report['final']=read_feedback(bus)
                report['final_torque_enable']=g.read_many(bus,'Torque_Enable')
                final_goals=g.read_many(bus,'Goal_Position')
                report['other_holding_goals_unchanged']=goals0 is not None and all(final_goals[n]==goals0[n] for n in g.NAMES[:-1])
            except Exception as exc:report['final_read_error']=str(exc)
            bus.disconnect(disable_torque=False)
        if active and not stop_path.exists():stop_path.write_text(saved_stop)
        label='mounted' if args.mounted else 'detached'
        path=g.ROOT/f'{label}-gripper-{time.time_ns()}.json'
        path.write_text(json.dumps(report,indent=2))
        print(json.dumps({'report':str(path),'result':report.get('result'),'error':report.get('error'),
                          'segments':report['segments'],'torque_enable':report.get('final_torque_enable')}),flush=True)
        fcntl.flock(lock,fcntl.LOCK_UN)
        lock.close()


if __name__=='__main__':main()
