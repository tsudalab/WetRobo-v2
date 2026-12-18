"""Continuous, bounded axial wrist motion through the native executor.

First implementation 2026-10-23. Full swept geometry is checked once; runtime
torque, tracking, workspace and lease guards remain active.
Requires the updated kit executor; an older executor refuses before dispatch.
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
    from rollout.right_joint_motion import RightJointMotion
    if 'continuous_joint6_bounds' not in inspect.signature(RightJointMotion.execute).parameters:
        raise RuntimeError('Installed kit executor lacks continuous axial trajectory support')
    if not np.isfinite(duration_s) or not 1<=duration_s<=10:
        raise ValueError('Continuous trajectory duration must be in [1,10] seconds')
    if (not np.isfinite(aperture_tolerance) or not 0<aperture_tolerance<=.03
            or aperture_tolerance>.02 and not str(endpoint_review).strip()):
        raise ValueError('Aperture tolerance above0.02 up to0.03 requires actual task review')
    if (not np.isfinite(tolerance_deg) or not 0<tolerance_deg<=1.
            or tolerance_deg>.5 and not str(endpoint_review).strip()):
        raise ValueError('Endpoint tolerance above 0.5 up to 1 degree requires task review')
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
        if not plan['ok']:roll._refuse('Continuous rotational sweep refused',report)
        if plan['sweep'].get('waived'):
            roll._refuse('Continuous qualification requires a measured calibrated sweep',report)
        q0=np.asarray(plan['start_q_rad']);target=np.asarray(plan['target_q_rad'])
        r0=np.asarray(plan['start_rotation']);jaw=np.asarray(plan['jaw_target_m'])
        _,bounds=roll._capability(arm)
        roll._fresh_start(arm,q0,plan['gripper_ratio'])
        def validate(q,require_fresh=True):
            if require_fresh and not 0<=roll.scene_age_s(plan['sweep'])<=15:
                raise RuntimeError('Continuous roll scene exceeded 15-second dispatch/execution window')
            if np.any(q<bounds[:,0]) or np.any(q>bounds[:,1]):
                raise RuntimeError('Continuous roll measured/commanded joint outside registered bounds')
            if np.max(abs(q[:5]-q0[:5]))>precision['held_joint_rad']:
                raise RuntimeError('Continuous roll held-joint drift')
            r,_,point=roll._pose(arm,q)
            expected=r0@Rotation.from_euler('z',plan['joint6_roll_sign']*(q[5]-q0[5])).as_matrix()
            if np.linalg.norm(point-jaw)>precision['jaw_position_m'] or roll._angle(r,expected)>precision['full_orientation_deg']:
                raise RuntimeError('Continuous roll jaw/axis drift')
            if abs(arm.gripper()-plan['gripper_ratio'])>aperture_tolerance:
                raise RuntimeError('Continuous roll gripper opening changed')

        validate(q0)
        report['timings_s']=dict(planning=time.monotonic()-started)
        stream_started=time.monotonic();report['hardware_motion']=True
        report['stream']=arm._stream(target,duration_s,
            continuous_joint6_bounds=bounds[5].tolist(),path_validator=validate)
        report['timings_s']['stream_call']=time.monotonic()-stream_started
        if not arm._wait_still(tolerance_rad=.0008,timeout_s=5.):
            raise RuntimeError('Continuous endpoint did not settle')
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
