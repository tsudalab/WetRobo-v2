"""Offline arm and finger geometry drift during timed gripping, 2026-10-12.

Pairs each aperture feedback with its immediately preceding native joint sample.
Separates measured wrist/arm drift from aperture-induced lowest-finger height
change using explicit FK/CAD counterfactuals. No RPC or actuator access. Geometry
is model-derived; onset thresholds are descriptive, not contact classifications.
"""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np


def analyze(report_path,hub_root):
    root = json.loads(report_path.read_text())
    result = root.get('gripper_result',root.get('operation',{}))
    if 'log' not in result:
        raise ValueError('Report must contain gripper_result.log')
    rows = [json.loads(s) for s in Path(result['log']).read_text().splitlines() if s.strip()]
    commands = [r for r in rows if r.get('phase')=='gripper_command']
    if not commands:
        raise ValueError('No gripper commands in log')
    arm_name = root['before']['arm']
    profile = json.loads((hub_root/'arms'/f'{arm_name}.json').read_text())
    checkout = Path(profile['checkout'])
    sys.path.insert(0,str(hub_root));sys.path.insert(0,str(checkout))
    from robot.arm.ik_solver import SingleArmIK
    from hub import clearance
    from contact_seek import _pose
    ik = SingleArmIK(str(checkout/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),solver_dt=.01,
                     joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
    q0 = np.asarray(commands[0]['held_q'])
    ik.init(q0)
    arm = SimpleNamespace(profile=profile,ik=ik)
    up = np.asarray(profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
    r0 = float(result['start_measured'])
    mesh = {}
    def geometry(q,opening):
        p,r = _pose(arm,np.asarray(q))
        if opening not in mesh:
            mesh[opening] = np.unique(clearance.tool_parts(opening)[1],axis=0)
        jaw = p+r@np.asarray(profile['tool']['jaw_point_link6_m'])
        nominal_tip = p+r@np.asarray(profile['tool']['jaw_tip_link6_m'])
        low = float(np.min((mesh[opening]@r.T+p)@up))
        return p,jaw,nominal_tip,low
    initial = geometry(q0,r0)
    first_command = commands[0]['unix_s']
    samples=[];latest=None
    for row in rows:
        if 'q' in row and 'torque_Nm' in row:
            latest=row
        if row.get('phase')!='gripper_feedback' or latest is None:
            continue
        ratio=float(row['gripper_ratio']);q=np.asarray(latest['q'])
        p,jaw,tip,low=geometry(q,ratio)
        low_fixed_opening=geometry(q,r0)[3]
        low_fixed_pose=geometry(q0,ratio)[3]
        sample={'time_from_first_command_s':row['unix_s']-first_command,
                'native_joint_to_aperture_read_gap_s':row['unix_s']-latest['unix_s'],
                'stage':row.get('stage'),'gripper_ratio':ratio,'joint_delta_rad':(q-q0).tolist(),
                'torque_Nm':latest['torque_Nm']}
        for name,value,anchor in [('flange',p,initial[0]),('jaw_center',jaw,initial[1]),('nominal_tip',tip,initial[2])]:
            delta=value-anchor;vertical=float(delta@up)
            sample[name]={'delta_robot_mm':(delta*1000).tolist(),'vertical_up_mm':vertical*1000,
                          'lateral_mm':float(np.linalg.norm(delta-vertical*up))*1000}
        sample['lowest_finger']={'actual_opening_vertical_up_mm':1000*(low-initial[3]),
            'arm_drift_only_initial_opening_mm':1000*(low_fixed_opening-initial[3]),
            'aperture_only_fixed_initial_pose_mm':1000*(low_fixed_pose-initial[3]),
            'note':'Counterfactuals need not sum because the lowest mesh vertex can change.'}
        samples.append(sample)
    first_aperture=next((s for s in samples if s['time_from_first_command_s']>=0 and abs(s['gripper_ratio']-r0)>.01),None)
    first_q4=next((s for s in samples if s['time_from_first_command_s']>=0 and abs(s['joint_delta_rad'][3])>.001),None)
    allq=np.asarray([r['held_q'] for r in commands])
    motion=[s for s in samples if s['time_from_first_command_s']>=0]
    return {'source_report':str(report_path),'native_log':result['log'],'runtime_tool':profile['tool'],
            'up':up.tolist(),'command_count':len(commands),
            'held_command_q_range_rad':np.ptp(allq,axis=0).tolist(),
            'held_command_identical':bool(np.all(allq==allq[0])),
            'ramp_elapsed_s':result['command_ramp_elapsed_s'],
            'descriptive_onset_thresholds':{'joint4_rad':.001,'gripper_ratio':.01},
            'aperture_motion_onset':first_aperture,'joint4_drift_onset':first_q4,
            'final_feedback_sample':samples[-1],
            'post_report_state':root.get('after'),
            'maximum_abs_joint_drift_rad':np.max(abs(np.asarray([s['joint_delta_rad'] for s in motion])),axis=0).tolist(),
            'maximum_joint_aperture_read_gap_s':max(s['native_joint_to_aperture_read_gap_s'] for s in samples),
            'samples':samples,
            'limitation':'Reported arm/aperture are sequential reads with host timestamps; FK/CAD and counterfactuals do not identify object contact, actuator coupling, or causal direction.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports',type=Path,nargs='+',required=True)
    parser.add_argument('--hub-root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    results=[analyze(p,args.hub_root) for p in args.reports]
    args.output.write_text(json.dumps({'runs':results},indent=2)+'\n')
    print(json.dumps({'output':str(args.output),'runs':[
        {k:v for k,v in r.items() if k not in ('samples','runtime_tool')} for r in results]},indent=2))


if __name__=='__main__':
    main()
