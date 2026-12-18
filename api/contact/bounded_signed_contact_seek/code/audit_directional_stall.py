"""Archived command/feedback descent and lowest-tip stall audit, 2026-10-12.

No RPC or robot construction. Uses registered FK/CAD and recorded commanded/
measured joint states, separating pre_step (unsent next command) from step
(command already sent). Model-derived geometry and host timestamps do not prove
physical contact. A stall could also be friction, actuator response, or limits.
"""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np


def analyze(report_path,hub_root,windows):
    root = json.loads(report_path.read_text())
    operation = root.get('operation') or root.get('error_report') or root
    plan = operation['plan']
    rows = [json.loads(s) for s in Path(operation['log']).read_text().splitlines() if s.strip()]
    profile = json.loads((hub_root/'arms'/f'{plan["arm"]}.json').read_text())
    if profile['tool'] != plan['tool_profile']:
        raise RuntimeError('Registered tool no longer matches archived plan')
    checkout = Path(profile['checkout'])
    sys.path.insert(0,str(hub_root))
    sys.path.insert(0,str(checkout))
    from robot.arm.ik_solver import SingleArmIK
    from hub import clearance
    from contact_seek import _pose
    ik = SingleArmIK(str(checkout/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                     solver_dt=.01,joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
    ik.init(np.asarray(plan['start_q']))
    arm = SimpleNamespace(profile=profile,ik=ik)
    fingers = np.unique(clearance.tool_parts(plan['opening_ratio'])[1],axis=0)
    normal = np.asarray(plan['support_robot']['normal'])
    offset = plan['support_robot']['offset_m']
    up,origin = np.asarray(plan['up']),np.asarray(plan['start_m'])
    cache = {}
    def geometry(q):
        key = tuple(q)
        if key not in cache:
            p,r = _pose(arm,np.asarray(q))
            cache[key] = (float(-(p-origin)@up),float(np.min((fingers@r.T+p)@normal+offset)))
        return cache[key]
    start_geometry = geometry(plan['start_q'])
    command_q = plan['start_q']
    samples = []
    active_baseline = np.asarray(operation['detector']['baseline_signed_Nm'])
    for row in rows:
        phase = row.get('phase')
        if phase not in ('pre_step','step'):
            continue
        if phase=='step':
            command_q = row['command']
        observed = geometry(row['q'])
        commanded = geometry(command_q)
        samples.append({'unix_s':row['unix_s'],'phase':phase,'q':row['q'],
                        'measured_flange_descent_m':observed[0],
                        'measured_lowest_tip_descent_m':start_geometry[1]-observed[1],
                        'commanded_flange_descent_m':commanded[0],
                        'commanded_lowest_tip_descent_m':start_geometry[1]-commanded[1],
                        'signed_load_residual_Nm':(np.asarray(row['torque_Nm'])-active_baseline).tolist()})
    if not samples:
        raise RuntimeError('No streaming observations')
    end = samples[-1]['unix_s']
    metrics = []
    for duration in windows:
        preceding = [i for i,s in enumerate(samples) if s['unix_s'] <= end-duration]
        begin = preceding[-1] if preceding else 0
        subset = samples[begin:]
        times = np.asarray([s['unix_s'] for s in subset])
        elapsed = float(times[-1]-times[0])
        row = {'requested_window_s':duration,'actual_window_s':elapsed,'observations':len(subset)}
        for part in ('flange','lowest_tip'):
            actual = np.asarray([s[f'measured_{part}_descent_m'] for s in subset])
            command = np.asarray([s[f'commanded_{part}_descent_m'] for s in subset])
            row[part] = {'measured_net_progress_mm':float(1000*(actual[-1]-actual[0])),
                         'measured_range_mm':float(1000*np.ptp(actual)),
                         'commanded_net_progress_mm':float(1000*(command[-1]-command[0])),
                         'measured_slope_mm_s':float(np.polyfit(times-times[0],actual*1000,1)[0]) if elapsed>0 else None,
                         'end_command_minus_measured_mm':float(1000*(command[-1]-actual[-1]))}
        row['peak_absolute_signed_load_change_Nm'] = np.max(abs(np.asarray([s['signed_load_residual_Nm'] for s in subset])),axis=0).tolist()
        metrics.append(row)
    return {'source_report':str(report_path),'native_log':operation['log'],
            'status':operation['status'],'detector_event':operation['detector']['event'],
            'window_anchor':'last streaming observation, excluding endpoint final_settle; last already-sent command used for pre_step',
            'first_stream_unix_s':samples[0]['unix_s'],'last_stream_unix_s':end,
            'last_sample':samples[-1],'windows':metrics,
            'limitation':'Registered FK/CAD and host observations only. Directional stalling cannot identify table contact versus friction, actuator response, or limits.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports',type=Path,nargs='+',required=True)
    parser.add_argument('--hub-root',type=Path,required=True)
    parser.add_argument('--windows',type=float,nargs='+',default=[.2,.4])
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    result = {'runs':[analyze(p,args.hub_root,args.windows) for p in args.reports]}
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
