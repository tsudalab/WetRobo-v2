"""Read-only current-axis carry comparison against frozen payload, 2026-10-13.

Reads measured joints/runtime model; never actuates. Old scene evidence cannot
authorize motion. Keeps every archived payload vertex and obstacle unchanged.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub import motion
    from validate_pose import plan_pose,nominal_commands,_pose
    from translate import audit_payload_cloud
    source=json.loads(a.report.read_text());saved=dict(np.load(a.report.parent/'payload-sweep.npz'))
    obs=json.loads(Path(source['payload_assumptions']['source_observation']).read_text())
    normal=np.asarray(obs['camera_to_robot_rotation'])@obs['table_camera']['normal']
    offset=obs['table_camera']['offset_m']-normal@obs['camera_origin_robot_m']
    arm=motion.Arm(source['before']['arm'],token='');q0=arm.q().copy()
    if np.max(abs(q0-source['before']['q_rad']))>.0015:raise ValueError('Current pose differs from archived payload')
    axis=arm.tool_axis();goal=arm.ee()+source['requested_delta_m'];plan=plan_pose(arm,goal,axis)
    result={'motion_authority':False,'source_report':str(a.report.resolve()),'pose':plan,
        'requested_runtime_tool_axis':np.asarray(axis).tolist(),'source_free_axis_payload_sweep':source['payload_sweep']}
    if plan['valid']:
        commands,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],motion.MAX_SEGMENT_RAD,motion.DEADBAND_RAD)
        poses=[_pose(arm,q) for q in commands];origins=np.asarray([x[0] for x in poses]);rotations=np.asarray([x[1] for x in poses])
        audit=audit_payload_cloud(saved['tool_local'],saved['cloud'],rotations,origins,source['sweep']['margin_m'])
        heights=audit['world_vertices']@normal+offset
        result.update(preserved_axis_lowest_height_m=float(heights.min()),
            preserved_axis_minimum_clearance_m=float(audit['distances'].min()),
            required_margin_m=audit['required_margin_m'],sample_count=len(commands),
            final_lowest_height_m=float(heights[-1].min()))
        a.output.mkdir(parents=True,exist_ok=False)
        np.savez_compressed(a.output/'payload-preserved-axis.npz',**{**saved,'q':commands,'origins':origins,'rotations':rotations})
    else:a.output.mkdir(parents=True,exist_ok=False)
    arm.ik.update_configuration(q0)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('source_free_axis_payload_sweep','pose')},indent=2))
    print(json.dumps({'pose_valid':plan['valid'],'pose_reasons':plan.get('reasons')}))

if __name__=='__main__':main()
