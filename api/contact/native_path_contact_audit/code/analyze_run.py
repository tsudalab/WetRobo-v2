"""Audit archived contact-seek runs without RPC; last checked 2026-10-12.

Distinguishes undispatched geometry refusals from real detector trials. Native log
timestamps measure host observations, not exact command writes or sensor freshness.
Optional FK uses the hub's native model, never an Arm connection. A supplied
free-space label is an experimental condition, not proof of absence of contact.

Reuse audit 2026-10-28: find_api returned contact_seek, contact-seek and
run-contact-placement. Extend this existing offline audit for composed native
move_path receipts and batch comparisons; do not duplicate a detector or add a
motion guard. Signed load and joint tracking are evidence, not contact identity.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np


def intervals(records):
    stamps = np.asarray([r['unix_s'] for r in records], float)
    gaps = np.diff(stamps)
    if not len(gaps):
        return {'observations': len(records), 'intervals': 0}
    return {'observations': len(records), 'intervals': len(gaps),
            'duration_s': float(stamps[-1]-stamps[0]),
            'min_interval_s': float(gaps.min()), 'median_interval_s': float(np.median(gaps)),
            'p95_interval_s': float(np.percentile(gaps,95)),
            'max_interval_s': float(gaps.max()),
            'negative_clock_intervals': int(np.count_nonzero(gaps < 0))}


def native_operation(root):
    """Read either contact-search or composed path receipts without modifying them."""
    container = root.get('move') or root
    nested = container.get('stages', {}).get('motion', {}).get('result')
    operation = dict(nested or container.get('operation') or
                     container.get('error_report') or container)
    if not operation.get('log'):
        operation['log'] = operation.get('stream', {}).get('log')
    operation.setdefault('dispatch_attempted', operation.get('motion_commanded', False))
    return container, operation


def tracking_summary(rows):
    """Separate commanded tracking error from movement caused by gain/hold changes."""
    result = {'gain_ramp_displacement': [r for r in rows if r.get('phase') == 'gain_ramp_displacement']}
    for phase in ('step', 'final_settle'):
        samples = [r for r in rows if r.get('phase') == phase and 'q' in r and 'command' in r]
        if not samples:
            continue
        error = np.asarray([np.asarray(r['q'])-r['command'] for r in samples])
        result[phase] = dict(samples=len(samples),
            first_measured_q_rad=samples[0]['q'], last_measured_q_rad=samples[-1]['q'],
            last_command_q_rad=samples[-1]['command'],
            last_measured_minus_command_rad=error[-1].tolist(),
            maximum_absolute_error_rad=np.max(abs(error), axis=0).tolist())
    result['contact_identity'] = 'unresolved; tracking and load alone do not identify touched geometry'
    return result


def analyze(report_path, hub_root, declared_free_space=False, post_review_path=None):
    root = json.loads(report_path.read_text())
    root, operation = native_operation(root)
    plan = operation.get('plan', operation)
    out = {'source_report': str(report_path),
           'dispatch_attempted': bool(operation.get('dispatch_attempted', False)),
           'operation_status': operation.get('status'),
           'reported_error': root.get('error') or operation.get('error'),
           'declared_free_space_condition': declared_free_space,
           'table_touch_verified': False,
           'limitations': ['Archived host timestamps do not establish hardware sample freshness.',
                          'FK geometry is model-derived, not independent observed contact.',
                          'No force calibration or detector sensitivity is established by this audit.']}
    out['native_contact_load'] = root.get('contact_load')
    out['image_evidence'] = root.get('stages', {}).get('capture', {}).get('report', {}).get('snapshot', root.get('image_after'))
    before, after = root.get('before'), root.get('after', operation.get('after'))
    if before and after:
        out['reported_before_after'] = {
            'joint_delta_rad': (np.asarray(after['q_rad'])-before['q_rad']).tolist(),
            'ee_delta_m': (np.asarray(after['ee_xyz_m'])-before['ee_xyz_m']).tolist(),
            'gripper_ratio_before': before['gripper_ratio'],
            'gripper_ratio_after': after['gripper_ratio'],
            'after': after,
            'precision_note': 'Public state vectors are rounded.'}
    if not operation.get('log'):
        out['audit_result'] = 'preflight_only_not_a_detector_trial'
        out['negative_control_assessment'] = 'not_evaluable_no_execution_log'
        out['timing_cleanup_and_detector'] = 'not_evaluable_no_execution_log'
        out['geometric_path'] = plan.get('path')
        return out
    log = Path(operation['log'])
    rows = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    out['native_log'] = str(log)
    out['joint_tracking'] = tracking_summary(rows)
    measured = [r for r in rows if 'q' in r and 'torque_Nm' in r]
    motion = [r for r in measured if r.get('phase') in ('pre_step','step','final_settle')]
    baseline = [r for r in rows if r.get('phase') == 'baseline']
    out['timing'] = {'all_motion_observations': intervals(motion),
                     'post_command_step_observation_proxy': intervals([r for r in rows if r.get('phase') == 'step']),
                     'note': 'Step observations follow command writes; exact command timestamps unavailable.'}
    if baseline and motion:
        reference = np.median([r['torque_Nm'] for r in baseline],axis=0)
        residuals = np.asarray([r['torque_Nm'] for r in motion])-reference
        out['signed_load'] = {'baseline_samples': len(baseline),
                              'reference_kind': 'native_pre_gain_baseline',
                              'baseline_median_Nm': reference.tolist(),
                              'minimum_residual_Nm': residuals.min(axis=0).tolist(),
                              'maximum_residual_Nm': residuals.max(axis=0).tolist()}
    phases = [r.get('phase') for r in rows]
    out['cleanup'] = {'measured_hold_logged': 'hold_measured' in phases,
                      'holding_gains_logged': 'holding_gains' in phases,
                      'last_phases': phases[-4:],
                      'fault_records': [r for r in rows if r.get('phase') == 'fault'],
                      'note': 'Logged cleanup completion is not an independent hardware force measurement.'}
    out['native_completion'] = [r for r in rows if r.get('phase') in ('settle_end','complete')]
    image_after = root.get('image_after',{})
    if image_after.get('frame_unix_s') is not None and rows:
        image_delta = float(image_after['frame_unix_s'])-float(rows[-1]['unix_s'])
        out['after_image_vs_final_log'] = {
            'frame_minus_final_log_s': image_delta,
            'frame_is_after_final_log': image_delta >= 0,
            'note': 'A fresh cached frame can precede native hold cleanup; image label alone is not capture ordering.'}
    detector = operation.get('detector', {})
    out['detector'] = detector
    if operation.get('post_hold_assessment'):
        out['post_hold_assessment'] = operation['post_hold_assessment']
        out['post_hold_elapsed_s'] = operation.get('post_hold_elapsed_s')
    if motion and detector.get('baseline_signed_Nm'):
        active_residual = np.asarray([r['torque_Nm'] for r in motion])-detector['baseline_signed_Nm']
        out['load_relative_to_active_reference'] = {
            'reference_kind': detector.get('reference_kind','stationary_pre_gain'),
            'minimum_residual_Nm':active_residual.min(axis=0).tolist(),
            'maximum_residual_Nm':active_residual.max(axis=0).tolist()}
    if detector.get('motion_gain_baseline'):
        phases = [r.get('phase') for r in rows]
        frozen = phases.index('motion_baseline_frozen') if 'motion_baseline_frozen' in phases else None
        first_step = next((i for i,p in enumerate(phases) if p=='pre_step'),None)
        out['motion_gain_baseline_ordering'] = {
            'observations':sum(p=='motion_baseline' for p in phases),
            'frozen_records':sum(p=='motion_baseline_frozen' for p in phases),
            'frozen_before_first_pre_step':frozen is not None and first_step is not None and frozen<first_step,
            'frozen_before_native_start_displacement_check_record':frozen is not None and 'gain_ramp_displacement' in phases and frozen<phases.index('gain_ramp_displacement'),
            'note':'Ordering plus unchanged command cadence checks hook placement; exact actuator timestamps unavailable.'}
    if post_review_path is not None:
        post_review = json.loads(post_review_path.read_text())
        later = post_review.get('after',post_review.get('before'))
        if later and operation.get('after'):
            immediate = operation['after']
            out['later_stationary_review'] = {
                'source_report': str(post_review_path),
                'declared_stationary': post_review.get('stationary'),
                'joint_delta_from_operation_return_rad': (np.asarray(later['q_rad'])-immediate['q_rad']).tolist(),
                'operation_return_torque_Nm': immediate['torque_Nm'],
                'later_torque_Nm': later['torque_Nm'],
                'later_torque_delta_from_operation_return_Nm': (np.asarray(later['torque_Nm'])-immediate['torque_Nm']).tolist(),
                'frames': post_review.get('frames',[]),
                'note': 'Torque changing at unchanged reported pose confounds support-contact interpretation; this is not force calibration.'}
            if detector.get('baseline_signed_Nm'):
                out['later_stationary_review']['later_residual_from_search_baseline_Nm'] = (
                    np.asarray(later['torque_Nm'])-detector['baseline_signed_Nm']).tolist()
    if detector.get('event') and motion:
        trigger_runs = []
        reference = np.asarray(detector['baseline_signed_Nm'])
        threshold = np.asarray(detector['threshold_Nm'])
        for index in detector['event']['joint_indices']:
            event_sign = np.sign(detector['event']['signed_delta_Nm'][index])
            run = []
            for row in reversed(motion):
                delta = float(row['torque_Nm'][index]-reference[index])
                if np.sign(delta) != event_sign or abs(delta) <= threshold[index]:
                    break
                if run and run[-1]['unix_s']-row['unix_s'] > .2:
                    break
                run.append(row)
            if run:
                trigger_runs.append({'joint_number': index+1, 'observation_records': len(run),
                                     'host_log_span_s': run[0]['unix_s']-run[-1]['unix_s'],
                                     'threshold_Nm': float(threshold[index]),
                                     'sign': int(event_sign),
                                     'note': 'Host log span approximates detector monotonic dwell; records are not independent hardware sample timestamps.'})
        out['trigger_runs'] = trigger_runs
        out['expected_event_cleanup'] = {
            'event_fault_record': [r for r in out['cleanup']['fault_records'] if r.get('error') == 'Sustained signed load change; contact identity unconfirmed'],
            'other_fault_records': [r for r in out['cleanup']['fault_records'] if r.get('error') != 'Sustained signed load change; contact identity unconfirmed'],
            'note': 'Native executor uses its exception/finally path to stop a requested load event; that record alone does not mean native torque/tracking fault.'}
    out['measured_at_stop_reported'] = operation.get('measured_at_stop')
    out['audit_result'] = 'executed_trial_log_available'
    if declared_free_space:
        out['negative_control_assessment'] = (
            'no_signed_detector_report; free-space label is not independent contact evidence'
            if not detector else
            'load_event_during_declared_free_space_requires_review'
            if detector.get('event') else 'no_load_event_logged_in_this_trial')
    else:
        out['negative_control_assessment'] = 'no_independent_free_space_condition_supplied'
    if measured and 'start_m' in plan:
        profile = json.loads((hub_root/'arms'/f'{plan["arm"]}.json').read_text())
        sys.path.insert(0,str(hub_root))
        from hub.rt.ik_solver import SingleArmIK
        ik = SingleArmIK(str(hub_root/'hub/rt/cone-e-description/robot-welded-base-and-lift.mjcf'),
                         solver_dt=.01, joint_names=[f'left_arm_joint{i}' for i in range(1,7)],
                         ee_frame='left_arm_ee')
        ik.init(np.asarray(plan['start_q']))
        positions = []
        for row in measured:
            ik.update_configuration(np.asarray(row['q']))
            positions.append(np.asarray(ik.forward_kinematics().translation()).copy())
        delta = np.asarray(positions)-plan['start_m']
        up = np.asarray(plan['up'])
        down = -delta@up
        lateral = np.linalg.norm(delta+down[:,None]*up,axis=1)
        out['measured_joint_fk_path'] = {
            'minimum_descent_m': float(down.min()), 'maximum_descent_m': float(down.max()),
            'last_observed_descent_m': float(down[-1]), 'maximum_lateral_m': float(lateral.max()),
            'requested_descent_m': plan['max_descent_m'],
            'within_requested_plus_2mm': bool(down.max() <= plan['max_descent_m']+.002),
            'note': 'Native observations before cleanup; public after state separately reported.'}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--report',type=Path)
    source.add_argument('--reports',type=Path,nargs='+',help='Compare archived runs in one offline invocation')
    parser.add_argument('--hub-root',type=Path,required=True)
    parser.add_argument('--declared-free-space',action='store_true')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--post-review',type=Path)
    args = parser.parse_args()
    reports = args.reports or [args.report]
    results = [analyze(p,args.hub_root,args.declared_free_space,args.post_review) for p in reports]
    result = {'runs': results} if args.reports else results[0]
    output = args.output or reports[0].parent/'contact_run_audit.json'
    output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
