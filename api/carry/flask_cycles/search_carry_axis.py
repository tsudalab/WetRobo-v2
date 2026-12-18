"""Read-only native Cartesian carry-axis search from current feedback, 2026-10-13.

No actuator calls, joint commands or lease acquisition. Candidate axes are small
rotations of the currently measured direction. Native plan_pose checks all usual
IK/branch/joint/workspace residuals; tool and payload sweeps remain caller duties.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from workflow import atomic_json

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--source-report',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--preserve-jaw-delta',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub import motion,clearance
    from validate_pose import plan_pose,_pose
    source=json.loads(a.source_report.read_text());arm=motion.Arm(source['before']['arm'],token='')
    state=arm.state();q0=arm.q().copy();axis=arm.tool_axis().copy();origin=arm.ee().copy()
    source_q_gap=float(np.max(abs(q0-source['before']['q_rad'])))
    up=np.asarray(arm.profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
    delta=np.asarray(source['requested_delta_m']);goal=origin+delta
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    _,failed_rotation=_pose(arm,np.asarray(source['pose']['predicted_q']))
    achieved=failed_rotation@fixed[:,2]
    tangent=achieved-axis*(achieved@axis)
    if np.linalg.norm(tangent)<1e-8:tangent=up-axis*(up@axis)
    tangent/=np.linalg.norm(tangent);second=np.cross(axis,tangent);second/=np.linalg.norm(second)
    limits=arm.ik.model.jnt_range[arm.ik.dof_ids]
    active=np.array([bool(x) and i in arm.profile['driven_joints'] for i,x in enumerate(arm.ik.model.jnt_limited[arm.ik.dof_ids])])
    start_origin,start_rotation=_pose(arm,q0)
    jaw_offset=np.asarray(arm.profile['tool']['jaw_point_link6_m'])
    start_jaw=start_origin+start_rotation@fixed@jaw_offset
    result={'hardware_actions':False,'motion_authority':False,'measured_before':state,
        'source_report':str(a.source_report.resolve()),'current_axis':axis.tolist(),
        'source_q_gap_rad':source_q_gap,
        'source_state_usage':'Task displacement and initial search direction only; every plan uses current native feedback',
        'runtime_vertical':up.tolist(),'requested_flange_delta_m':delta.tolist(),'candidates':[]}
    # The refused solution reveals the tilt direction the limit allows. Test that
    # direction first, then its neighboring tangent directions, all from feedback.
    combinations=[(angle,azimuth) for azimuth in (0,45,-45,90,-90,180) for angle in (6,8,10,12)]
    best=None
    try:
        for angle,azimuth in combinations:
            if np.max(abs(arm.q()-q0))>.0015:raise ValueError('Arm moved during read-only search')
            radians=np.radians(angle);az=np.radians(azimuth)
            direction=tangent*np.cos(az)+second*np.sin(az)
            wanted=axis*np.cos(radians)+direction*np.sin(radians)
            if a.preserve_jaw_delta:
                from carry_jaw_plan import plan_jaw_carry
                candidate_goal,plan,compensation=plan_jaw_carry(arm,delta,wanted)
            else:
                plan=plan_pose(arm,goal,wanted);compensation=None
            q=np.asarray(plan['nominal_terminal_q'])
            margins=np.minimum(q-limits[:,0],limits[:,1]-q)
            minimum=float(margins[active].min())
            end_origin,end_rotation=_pose(arm,q)
            jaw=end_origin+end_rotation@fixed@jaw_offset
            row={'tilt_deg':angle,'tangent_azimuth_deg':azimuth,'axis':wanted.tolist(),
                'valid':plan['valid'],'minimum_driven_joint_margin_rad':minimum,
                'driven_joint_margins_rad':margins[active].tolist(),'reasons':plan['reasons'],
                'residuals':plan['residuals'],'predicted_jaw_delta_m':(jaw-start_jaw).tolist(),
                'predicted_jaw_delta_error_m':float(np.linalg.norm(jaw-start_jaw-delta)),
                'predicted_jaw_vertical_m':float((jaw-start_jaw)@up),'plan':plan}
            if compensation:
                row['jaw_goal_compensation']=compensation
                row['valid']=bool(row['valid'] and compensation['ok'])
            result['candidates'].append(row)
            # Favor real margin, then smaller orientation change and jaw error.
            if row['valid'] and minimum>=.015:
                score=(angle,-minimum,row['predicted_jaw_delta_error_m'])
                if best is None or score<best[0]:best=(score,row)
            result['best']=best[1] if best else None
            atomic_json(a.output/'report.json',result)
            if best is not None and angle>=10 and azimuth==0:break
        if best:
            atomic_json(a.output/'axis.json',{'axis':best[1]['axis'],
                'measured_before':state,'source_report':str(a.source_report.resolve()),
                'created_at_s':time.time(),'motion_authority':False})
        print(json.dumps({'output':str(a.output.resolve()),'tested':len(result['candidates']),
            'best':{k:v for k,v in best[1].items() if k!='plan'} if best else None},indent=2))
    finally:arm.ik.update_configuration(q0)

if __name__=='__main__':main()
