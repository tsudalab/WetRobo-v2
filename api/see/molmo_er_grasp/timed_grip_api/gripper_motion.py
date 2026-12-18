"""Timed public gripper commands with existing arm guards, checked 2026-10-12.

No direct CAN, gain tuning, or arm reach. Duration is the commanded aperture
ramp; physical completion is separately observed and is not a grasp proof.
"""
import contextlib
import math
from pathlib import Path
import sqlite3
import time
import numpy as np


def _ratio(value):
    value=float(value)
    if not math.isfinite(value) or not 0<=value<=1:
        raise ValueError('Gripper ratio must be finite and in [0,1]')
    return value


def ramp_and_settle(start, target, duration_s, settle_s, send, observe,
                    now=None, sleep=None):
    """Elapsed-time minimum-jerk ramp, no catch-up bursts; stable final feedback.

Observation includes the caller's guards. A stationary aperture is only a
candidate contact, never object identity. Lack of settling returns unknown.
"""
    now=now or time.monotonic;sleep=sleep or time.sleep
    start,target=_ratio(start),_ratio(target)
    if not math.isfinite(duration_s) or not .2<=duration_s<=10:
        raise ValueError('duration_s must be finite and in [.2,10]')
    if not math.isfinite(settle_s) or not .35<=settle_s<=10:
        raise ValueError('settle_s must be finite and in [.35,10]')
    began=now();command_times=[]
    while True:
        observe('ramp')
        t=min(1.,max(0.,(now()-began)/duration_s))
        progress=10*t**3-15*t**4+6*t**5
        send(start+(target-start)*progress)
        command_times.append(now()-began)
        if t>=1:break
        sleep(min(1/30,max(0,duration_s-(now()-began))))
    ramp_end=now();window=[];settled=False;measured=None
    while True:
        measured=_ratio(observe('settle'));stamp=now()
        window.append((stamp,measured))
        # Keep the sample spanning the beginning of a 0.3-second window.
        while len(window)>2 and window[1][0]<=stamp-.3:window.pop(0)
        if stamp-ramp_end>=settle_s:
            settled=bool(len(window)>=3 and stamp-window[0][0]>=.3 and max(v for _,v in window)-min(v for _,v in window)<=.003)
            break
        sleep(min(1/30,max(0,settle_s-(stamp-ramp_end))))
    return {'commanded':target,'measured':measured,'gripper_settled':settled,
            'start_measured':start,'signed_progress_ratio':float(np.sign(target-start)*(measured-start)),
            'requested_duration_s':duration_s,'command_ramp_elapsed_s':ramp_end-began,
            'feedback_wait_s':now()-ramp_end,'command_count':len(command_times),
            'max_command_gap_s':max(np.diff(command_times),default=0.),
            'physical_completion_time_s':None,
            'note':'Timed command ramp plus stable encoder check; actual travel duration and grasp need separate evidence.'}


def grip(arm, ratio, duration_s=1., settle_s=1.2):
    """Public implementation for an authenticated, right-only guarded arm."""
    ratio=_ratio(ratio)
    # Validate timing before any connection-backed observation or command.
    if not math.isfinite(duration_s) or not .2<=duration_s<=10 or not math.isfinite(settle_s) or not .35<=settle_s<=10:
        raise ValueError('Invalid timed-grip duration/settling budget')
    if arm.side!='right':raise RuntimeError('Timed gripper guard currently requires right-only adapter')
    from hub import leases, motion
    from rollout.right_joint_motion import RightJointMotion, JointPathGuard
    log=motion.ROOT/'state/motion'/f'{arm.name}-grip-{time.time_ns()}.jsonl'
    executor=RightJointMotion(arm.rpc,arm._fk_pose,log)
    executor.torque_limit=np.minimum(executor.torque_limit,arm.torque_limit)
    q0=arm.q().copy();start=_ratio(arm.gripper())
    path=JointPathGuard(arm._fk_pose,q0,config=str(Path(arm.profile['checkout'])/'src/configs/safety.json'))
    connection=sqlite3.connect(f'file:{leases.DB}?mode=ro',uri=True,timeout=.1)
    def stop_id():
        return connection.execute("SELECT COALESCE(MAX(rowid),0) FROM events WHERE arm=? AND kind='stop'",(arm.name,)).fetchone()[0]
    initial_stop=stop_id();sent=False
    existing=getattr(arm,'_contact_load_guard',None)
    context=contextlib.nullcontext(existing) if existing is not None else arm.tabletop_contact('close' if ratio<start else 'open')
    def stopped():
        if stop_id()!=initial_stop:raise RuntimeError('External stop received; timed closure cancelled')
    try:
        with context as load:
            def observe(phase):
                stopped()
                measured_q=executor.observe(q0,phase)
                p=path.check(measured_q)
                if np.any(p<arm.wmin) or np.any(p>arm.wmax):raise RuntimeError('Measured held arm outside runtime workspace')
                torque=executor.records[-1]['torque_Nm']
                if phase=='baseline':load.add_baseline(torque)
                else:load.observe(torque)
                value=_ratio(arm.gripper())
                executor.record(phase='gripper_feedback',stage=phase,gripper_ratio=value)
                return value
            for _ in range(30):observe('baseline');time.sleep(1/30)
            if np.max(abs(arm.q()-q0))>.001:raise RuntimeError('Arm changed during gripper baseline')
            start=_ratio(arm.gripper())
            def send(value):
                nonlocal sent
                stopped();sent=True
                result=arm.rpc.set_right_joint_target(q0,gripper_target=value,preview_time=.1)
                if result is False:raise RuntimeError('Timed gripper command rejected')
                executor.record(phase='gripper_command',ratio=value,held_q=q0.tolist())
            result=ramp_and_settle(start,ratio,duration_s,settle_s,send,observe)
            if not result['gripper_settled']:
                raise RuntimeError('Gripper feedback still moving at settling deadline; freezing measured aperture')
            if result['signed_progress_ratio']<-.003 or (abs(ratio-start)>.01 and result['signed_progress_ratio']<.003):
                raise RuntimeError('Gripper did not respond in requested direction; not evidence of a grasp')
            baseline=float(arm.profile['gripper']['empty_closed_ratio'])
            result.update(holding_something=bool(result['gripper_settled'] and ratio<.2 and result['measured']>baseline+.05),
                          log=str(log),contact_load=load.report())
            executor.record(phase='gripper_complete',result=result)
            return result
    except BaseException as exc:
        executor.record(phase='fault',error=str(exc))
        if sent:
            try:
                # Freeze, do not reopen or continue toward the old target.
                arm.rpc.set_right_joint_target(arm.q(),gripper_target=arm.gripper(),preview_time=.1)
            except Exception as cleanup:
                executor.record(phase='cleanup_failed',error=str(cleanup))
            finally:
                try:arm.hold()
                except Exception as cleanup:executor.record(phase='hold_failed',error=str(cleanup))
        raise
    finally:connection.close()
