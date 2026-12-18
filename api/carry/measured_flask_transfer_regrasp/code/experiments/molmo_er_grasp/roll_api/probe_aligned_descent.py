"""Read-only public-pose feasibility at a freshly localized cap plus jaw offset.

Checked 2026-10-12. Preserves the measured tool axis and current q6; checks
grasp/hover goals, nominal jaw geometry, and every nominal command against the
recorded driver URDF and current IK model intersection. No path verdict, camera
capture, lease, control command, registry write or fixed-pose replay.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial.transform import Rotation


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--direction-report',type=Path,required=True)
    p.add_argument('--source-audit',type=Path,required=True)
    p.add_argument('--jaw-offset-mm',type=float,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from hub import clearance,vision,motion
    from hub.motion import Arm
    from validate_pose import plan_pose,nominal_commands
    from rank_closing_alignment import alignment
    from assess_pregrasp import assess_geometry,pad_span_geometry
    from endpoint_probe import relative_heights
    obs=json.loads(a.observation.read_text());arm=Arm(obs['arm']);start=arm.q().copy()
    if np.max(abs(start-np.array(obs['after']['q_rad'])))>.0015:raise RuntimeError('Observation/live pose changed')
    basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
    cr,ct=(basis[1:]-basis[0]).T,basis[0]
    if not np.allclose(cr,obs['camera_to_robot_rotation'],atol=1e-6,rtol=0) or not np.allclose(ct,obs['camera_origin_robot_m'],atol=1e-6,rtol=0):raise RuntimeError('Calibration changed')
    audit=json.loads(a.source_audit.read_text());urdf=Path(audit['driver_urdf']['path'])
    if hashlib.sha256(urdf.read_bytes()).hexdigest()!=audit['driver_urdf']['sha256']:raise RuntimeError('Driver bound source changed')
    root=ET.parse(urdf).getroot()
    ul=np.asarray([[float(root.find(f"joint[@name='joint{i}']/limit").get(k)) for k in ('lower','upper')] for i in range(1,7)])
    ml=arm.ik.model.jnt_range[arm.ik.dof_ids]
    limits=np.c_[np.maximum(ul[:,0],ml[:,0]),np.minimum(ul[:,1],ml[:,1])]
    up=np.array(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    off=np.array(arm.profile['tool']['jaw_point_link6_m']);tip=np.array(arm.profile['tool']['jaw_tip_link6_m'])
    if np.linalg.norm(off[:2])>1e-9:raise RuntimeError('Axial jaw needed')
    mounted,origin=clearance.link6_pose(arm);axis=mounted[:,2];targets=np.array([r['target_robot_m'] for r in obs['target_observations']]);target=targets.mean(axis=0)
    desired=np.array(json.loads(a.direction_report.read_text())['desired_closing_direction_robot'])
    ratio=arm.gripper();housing,fingers=clearance.tool_parts(ratio)
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    report={'kind':'read_only_measured_target_aligned_descent_feasibility','motion_commanded':False,'created_unix_s':time.time(),
            'observation':str(a.observation),'before':arm.state(),'target_mean_robot_m':target.tolist(),'axis_robot':axis.tolist(),
            'current_jaw_robot_m':(origin+mounted@off).tolist(),'jaw_offset_m':a.jaw_offset_mm/1000,
            'bounds_source':str(urdf),'intersection_limits_rad':limits.tolist(),'candidates':[],
            'limitations':['No geometric path check, physical execution, or grasp verification.',
                           'Target height is the saved transparent-object ray hypothesis.',
                           'Nominal compensated endpoint is not measured actual response.']}
    try:
        for hover,label in [(0.,'cap_plus_offset'),(.05,'cap_plus_offset_hover50')]:
            jaw=target+(hover+a.jaw_offset_mm/1000)*up;goal=jaw-axis*off[2]
            plan=plan_pose(arm,goal,axis)
            commands,_,_=nominal_commands(start,plan['predicted_q'],plan['duration_s_per_segment'],motion.MAX_SEGMENT_RAD,motion.DEADBAND_RAD)
            margin=np.minimum(commands.min(axis=0)-limits[:,0],limits[:,1]-commands.max(axis=0))
            arm.ik.update_configuration(plan['nominal_terminal_q']);end=arm.ik.forward_kinematics()
            r=end.rotation().as_matrix()@fixed@mount;flange=np.asarray(end.translation());achieved_jaw=flange+r@off
            geo=assess_geometry(targets,achieved_jaw,r,up,ratio,clearance.FINGER_TRAVEL_M)
            geo.update(pad_span_geometry(targets,achieved_jaw,r,off,tip))
            geo.update(alignment(r[:,1],desired,up))
            for name,vertices in [('fingers',fingers),('housing',housing)]:
                h=relative_heights(vertices@r.T+flange,cr,ct,np.array(obs['table_camera']['normal']),obs['table_camera']['offset_m'],up)
                geo[f'minimum_{name}_height_m']=float(h.min())
            report['candidates'].append({'label':label,'desired_jaw_robot_m':jaw.tolist(),'goal_m':goal.tolist(),
                'plan':plan,'all_nominal_commands_in_intersection':bool(np.all(margin>=-1e-8)),
                'minimum_margin_each_joint_rad':margin.tolist(),'nominal_jaw_robot_m':achieved_jaw.tolist(),
                'nominal_jaw_error_m':float(np.linalg.norm(achieved_jaw-jaw)),'geometry':geo})
            arm.ik.update_configuration(start)
    finally:
        arm.ik.update_configuration(start);report['after']=arm.state();report['stationary']=bool(np.max(abs(arm.q()-start))<=.0015)
        a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'output':str(a.output),'stationary':report['stationary'],'candidates':[{'label':r['label'],'valid':r['plan']['valid'],
        'reasons':r['plan']['reasons'],'bounds_ok':r['all_nominal_commands_in_intersection'],'jaw_error_m':r['nominal_jaw_error_m'],
        'planar_alignment_deg':r['geometry']['support_plane_alignment_deg'],'full_alignment_deg':r['geometry']['full_3d_alignment_deg'],
        'min_finger_height_m':r['geometry']['minimum_fingers_height_m']} for r in report['candidates']]},indent=2))


if __name__=='__main__':main()
