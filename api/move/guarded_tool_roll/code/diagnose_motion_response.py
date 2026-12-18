"""Read-only diagnosis of recorded guarded segments and current getter health.

Checked 2026-10-12. Computes command/feedback changes from each log's own start,
including native executor phase and fault text, without assuming a failure cause.
Optional live reads use existing getters only; no motion, mode refresh, gains,
resets, leases, new CAN controller or registry writes. Constant measured angles
with changing torque cannot alone distinguish a stationary arm from stale angle
feedback or identify a mechanical stop.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np


def summarize(path):
    rows=[json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    result={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'row_count':len(rows),
            'phases':{p:sum(r.get('phase')==p for r in rows) for p in sorted({r.get('phase','') for r in rows})},
            'faults':[r for r in rows if r.get('phase')=='fault'],
            'complete':[r for r in rows if r.get('phase')=='complete'],
            'mit_refresh_commands':[r for r in rows if r.get('phase')=='mit_refresh_sent']}
    plan=next((r for r in rows if r.get('phase')=='plan'),None)
    if plan is None:return result
    start=np.asarray(plan['start']);target=np.asarray(plan['target'])
    samples=[r for r in rows if 'q' in r and 'command' in r]
    stream=[r for r in samples if r['phase']=='step']
    holds=[r for r in rows if r.get('phase')=='hold_measured']
    if not samples and not holds:
        result.update(plan=plan,command_delta_rad=(target-start).tolist(),retained_delta_rad=None,
                      limitation='No measured/stream records: retained motion is unknown from this log alone.')
        return result
    final=np.asarray(holds[-1]['q'] if holds else samples[-1]['q'])
    result.update(plan=plan,command_delta_rad=(target-start).tolist(),retained_delta_rad=(final-start).tolist(),
                  target_residual_rad=(target-final).tolist(),max_torque_strikes=max((r.get('torque_strikes',0) for r in rows),default=0))
    if stream:
        q=np.asarray([r['q'] for r in stream]);c=np.asarray([r['command'] for r in stream]);tau=np.asarray([r['torque_Nm'] for r in stream])
        triggered=[r for r in stream if np.max(abs(np.asarray(r['command'])-start))>=plan['no_response_joint_rad'] and np.max(abs(np.asarray(r['q'])-start))<.0001]
        result.update(stream_sample_count=len(stream),stream_span_s=stream[-1]['unix_s']-stream[0]['unix_s'],
                      maximum_commanded_displacement_rad_each_joint=np.max(abs(c-start),axis=0).tolist(),
                      maximum_measured_displacement_rad_each_joint=np.max(abs(q-start),axis=0).tolist(),
                      measured_peak_to_peak_rad_each_joint=np.ptp(q,axis=0).tolist(),
                      unique_angle_vectors=len(np.unique(q,axis=0)),
                      torque_peak_to_peak_Nm_each_joint=np.ptp(tau,axis=0).tolist(),
                      absolute_peak_torque_Nm_each_joint=np.max(abs(tau),axis=0).tolist(),
                      joint_threshold_no_response_samples=len(triggered),
                      joint_threshold_no_response_span_s=(triggered[-1]['unix_s']-triggered[0]['unix_s']) if triggered else 0.,
                      measured_pose_fully_constant=bool(np.max(np.ptp(q,axis=0))==0.))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--logs',type=Path,nargs='+',required=True)
    p.add_argument('--task-report',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--live-read',action='store_true')
    p.add_argument('--arm',default='arm1')
    a=p.parse_args();task=json.loads(a.task_report.read_text())
    report={'kind':'recorded_motion_response_diagnostic','created_unix_s':time.time(),'motion_commanded':False,
            'task_report':str(a.task_report),'task_error':task.get('error'),
            'geometric_path_ok':task.get('path',{}).get('ok'),'geometric_sweep_ok':task.get('sweep',{}).get('ok'),
            'task_contact_load':task.get('contact_load'),'segments':[summarize(path) for path in sorted(a.logs)],
            'interpretation_limits':['Logged MIT refresh proves command was sent, not controller mode acknowledgment.',
                                     'Constant q with varying torque does not identify stop, friction, mode loss or stale angle feedback.',
                                     'Torque below the guard threshold does not prove no contact.',
                                     'Current getter health does not certify ability to execute another move.']}
    if a.live_read:
        sys.path.insert(0,str(a.hub_root))
        from hub import armclient,registry
        profile=next(row for row in registry.arms() if row['name']==a.arm)
        rpc=armclient.connect(a.arm,timeout_ms=3000)
        side=profile['side'];available=dir(rpc)
        getters=sorted(name for name in available if name.startswith(('get_','is_','has_')))
        report['live']={'available_read_getters':getters,'samples':[],
                        'motor_readiness_or_mode_getter_present':any(any(word in name for word in ('mode','ready','enabled','status')) for name in getters)}
        for _ in range(12):
            report['live']['samples'].append({'unix_s':time.time(),
                'q_rad':np.asarray(getattr(rpc,f'get_{side}_joint_positions')()).tolist(),
                'torque_Nm':np.asarray(getattr(rpc,f'get_{side}_joint_torque')()).tolist()})
            time.sleep(.1)
        report['live']['can']=[r for r in registry.can_status() if r['usb_port']==profile['can_usb_port']]
        q=np.array([r['q_rad'] for r in report['live']['samples']]);tau=np.array([r['torque_Nm'] for r in report['live']['samples']])
        report['live'].update(angle_peak_to_peak_rad_each_joint=np.ptp(q,axis=0).tolist(),torque_peak_to_peak_Nm_each_joint=np.ptp(tau,axis=0).tolist())
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'output':str(a.output),'segments':[{k:r.get(k) for k in ('path','faults','command_delta_rad','retained_delta_rad','unique_angle_vectors','max_torque_strikes','joint_threshold_no_response_span_s')} for r in report['segments']],
        'live_readiness_getter':report.get('live',{}).get('motor_readiness_or_mode_getter_present')},indent=2))


if __name__=='__main__':main()
