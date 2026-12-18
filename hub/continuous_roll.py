"""Continuous, bounded axial wrist motion through the native executor.

First implementation 2026-10-23. Every check only warns (operator, 2026-10-24); runs on
the hub's executor (hub/rt), where torque and tracking only warn.
"""
import inspect
import json
from pathlib import Path
import time
import numpy as np
from scipy.spatial.transform import Rotation
from hub import tool_roll as roll


def roll_tool_continuous(arm, angle_deg, camera, *, duration_s=5., margin_m=.02,
                         ignore=None, tolerance_deg=.5, precision_policy=None, endpoint_review='',
                         aperture_tolerance=.02):
    """Execute one minimum-jerk trajectory; return measured result and timing.

    Endpoint underreach is reported, never silently converted into extra moves.
    Loaded/support-contact motion is not qualified by empty-hand validation.
    """
    from hub.rt.right_joint_motion import RightJointMotion
    if 'continuous_joint6_bounds' not in inspect.signature(RightJointMotion.execute).parameters:
        raise RuntimeError('The hub executor lacks continuous axial trajectory support')
    if not all(np.isfinite(v) and v > 0 for v in (duration_s, aperture_tolerance, tolerance_deg)):
        raise ValueError('duration_s, aperture_tolerance and tolerance_deg must be finite and positive')
    precision=roll._precision_policy(precision_policy)
    started=time.monotonic()
    report=dict(kind='continuous_measured_tool_roll',requested_angle_deg=float(angle_deg),
                requested_duration_s=duration_s,hardware_motion=False,reached=False,
                precision_policy=precision,tolerance_deg=tolerance_deg,endpoint_review=endpoint_review,
                aperture_tolerance=aperture_tolerance,failed_criteria=[])
    stream_started=None
    try:
        plan=arm.plan_tool_roll(angle_deg,camera,margin_m=margin_m,ignore=ignore)
        report['plan']=plan
        # Checks below only warn (operator, 2026-10-24: no limits).
        warned=set()
        def warn(key,text):
            if key not in warned:
                warned.add(key);report.setdefault('warnings',[]).append(text)
        if not plan['ok']:warn('sweep','Continuous rotational sweep check did not pass')
        q0=np.asarray(plan['start_q_rad']);target=np.asarray(plan['target_q_rad'])
        r0=np.asarray(plan['start_rotation']);jaw=np.asarray(plan['jaw_target_m'])
        _,bounds=roll._capability(arm)
        roll._fresh_start(arm,q0,plan['gripper_ratio'])
        def validate(q,require_fresh=True):
            if np.any(q<bounds[:,0]) or np.any(q>bounds[:,1]):
                warn('bounds','Continuous roll joint outside registered bounds')
            if np.max(abs(q[:5]-q0[:5]))>precision['held_joint_rad']:
                warn('held','Continuous roll held-joint drift')
            r,_,point=roll._pose(arm,q)
            expected=r0@Rotation.from_euler('z',plan['joint6_roll_sign']*(q[5]-q0[5])).as_matrix()
            if np.linalg.norm(point-jaw)>precision['jaw_position_m'] or roll._angle(r,expected)>precision['full_orientation_deg']:
                warn('axis','Continuous roll jaw/axis drift')
            if abs(arm.gripper()-plan['gripper_ratio'])>aperture_tolerance:
                warn('opening','Continuous roll gripper opening changed')

        validate(q0)
        report['timings_s']=dict(planning=time.monotonic()-started)
        stream_started=time.monotonic();report['hardware_motion']=True
        report['stream']=arm._stream(target,duration_s,
            continuous_joint6_bounds=bounds[5].tolist(),path_validator=validate)
        report['timings_s']['stream_call']=time.monotonic()-stream_started
        if not arm._wait_still(tolerance_rad=.0008,timeout_s=5.):
            warn('settle','Continuous endpoint did not settle within 5 s')
        # No further command follows this final measurement. An aged scene
        # cannot turn a completed, guarded trajectory into a new motion fault.
        q=np.asarray(arm.q());validate(q,require_fresh=False)
        achieved=float(np.degrees((q[5]-q0[5])*plan['joint6_roll_sign']))
        report.update(achieved_angle_deg=achieved,remaining_angle_deg=float(angle_deg-achieved),
                      final_q_rad=q.tolist(),held_joint_max_error_rad=float(np.max(abs(q[:5]-q0[:5]))),
                      reached=abs(angle_deg-achieved)<=tolerance_deg)
        records=[json.loads(line) for line in Path(report['stream']['log']).read_text().splitlines()]
        steps=[r for r in records if r.get('phase')=='step']
        if steps:
            gaps=np.diff([r['unix_s'] for r in steps])
            report['trajectory']=dict(samples=len(steps),sample_span_s=steps[-1]['unix_s']-steps[0]['unix_s'],
                largest_sample_gap_s=float(max(gaps,default=0.)),
                max_tracking_error_rad=max(r['tracking_error_rad'] for r in steps),
                peak_abs_torque_Nm=np.max(np.abs([r['torque_Nm'] for r in steps]),axis=0).tolist(),
                internal_stops=0)
        if not report['reached']:report['failed_criteria']=['endpoint_underreach']
        return report
    except BaseException as exc:
        report.update(error=str(exc),failed_criteria=report['failed_criteria'] or ['continuous_motion_interrupted'])
        if hasattr(exc,'motion_log'):report['stream']={'log':exc.motion_log}
        raise roll.ToolRollRefused(str(exc),report) from exc
    finally:
        report.setdefault('timings_s',{})['total']=time.monotonic()-started
        try:
            actual=np.asarray(arm.q())
            if 'plan' in report:
                report['final_q_rad']=actual.tolist()
                report['achieved_angle_deg']=float(np.degrees((actual[5]-report['plan']['start_q_rad'][5])*report['plan']['joint6_roll_sign']))
                report['remaining_angle_deg']=float(angle_deg-report['achieved_angle_deg'])
            arm._fk_pose(actual)
        except Exception as exc:
            report['final_measurement_error']=str(exc);report['reached']=False
        # Executor owns fault cleanup. Do not command a retry or a retreat here.
