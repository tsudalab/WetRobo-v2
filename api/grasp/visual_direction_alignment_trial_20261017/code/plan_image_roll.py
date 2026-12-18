"""Read-only projected roll hypothesis anchored to reviewed landmarks, 2026-10-17.

Preserves the accepted calibration. FK predicts changes in projected direction;
the measured finger direction anchors the prediction. This is a local hypothesis
to check with observed motion, not automatic motion or a calibrated jaw model.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from scipy.spatial.transform import Rotation


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--face',type=float,nargs=8,required=True)
    p.add_argument('--fingers',type=float,nargs=4,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--search-pointing',action='store_true')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/inspect-grasp-alignment/scripts'))
    from hub import clearance,vision
    from hub.motion import Arm
    from grasp_alignment import write_overlay
    from PIL import Image
    image=a.observation/'upright.png'
    obs=json.loads((a.observation/'report.json').read_text())
    selection=dict(schema_version=1,image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
        image_size_px=list(Image.open(image).size),coordinate_space='pixels',
        face_corners=np.array(a.face).reshape(4,2).tolist(),
        finger_points=np.array(a.fingers).reshape(2,2).tolist(),
        finger_landmark='Manual midpoint of the visible distal edge of each finger',
        provenance='Codex manual selection on current side observation; approximate pixel landmarks, not a verified grasp')
    result=write_overlay(image,selection,a.output)
    arm=Arm(obs['after']['arm'],token='')
    if np.max(abs(arm.q()-obs['after']['q_rad']))>.0015:
        raise RuntimeError('Observation pose changed')
    frame=np.load(a.observation/'frame.npz'); h,w=frame['rgb'].shape[:2]
    fx,fy,cx,cy=frame['intrinsics']
    basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
    t=basis[0]; r=(basis[1:]-t).T
    mounted,origin=clearance.link6_pose(arm)
    jaw=origin+mounted@np.array(arm.profile['tool']['jaw_point_link6_m'])
    def project(pt):
        c=(pt-t)@r; u=c[0]/c[2]*fx+cx; v=c[1]/c[2]*fy+cy
        rot=obs['rotation_cw_deg']%360
        return {0:np.array([u,v]),90:np.array([h-1-v,u]),
                180:np.array([w-1-u,h-1-v]),270:np.array([v,w-1-u])}[rot]
    def angle(roll):
        axis=mounted@Rotation.from_euler('z',roll,degrees=True).as_matrix()[:,1]
        d=project(jaw+.025*axis)-project(jaw-.025*axis)
        return np.degrees(np.arctan2(d[1],d[0]))
    def wrap(v):return float((v+90)%180-90)
    initial=angle(0)
    q=arm.q().copy()
    rows=[]
    for roll in np.arange(-179.,180.,.25):
        predicted=result['finger_direction_deg']+wrap(angle(roll)-initial)
        rows.append(dict(roll_deg=float(roll),predicted_difference_deg=wrap(predicted-result['face_direction_deg']),
                         target_q6_rad=float(q[5]+np.radians(roll))))
    # Conservative previously audited bounds are evidence for this experiment,
    # not an instruction to enable a joint or install limits.
    bounds=json.loads((Path(__file__).parents[1]/'molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())['proposed_limits_fields']['tool_roll_joint_rad']
    candidates=sorted(rows,key=lambda row:abs(row['predicted_difference_deg']))
    eligible=[row for row in candidates if bounds[0]<=row['target_q6_rad']<=bounds[1]]
    report=dict(hardware_motion=False,observation=str(a.observation),
        measured_signed_difference_deg=wrap(result['finger_direction_deg']-result['face_direction_deg']),
        model_screen_derivative_deg_per_roll_deg=wrap(angle(1)-angle(-1))/2,
        best_unbounded=candidates[0],best_inside_conservative_bounds=eligible[0],
        conservative_bounds_rad=bounds,limitation='Model response hypothesis anchored to manual real-image angle; verify with observed response before claiming success.')
    if a.search_pointing:
        sys.path.insert(0,str(Path(__file__).parents[1]/'molmo_er_grasp'))
        from validate_pose import plan_pose
        import xml.etree.ElementTree as ET
        audit=json.loads((Path(__file__).parents[1]/'molmo_er_grasp/run09_alignment/joint6_limit_audit.json').read_text())
        root=ET.parse(audit['driver_urdf']['path']).getroot()
        urdf=np.array([[float(root.find(f"joint[@name='joint{i}']/limit").get(k)) for k in ('lower','upper')] for i in range(1,7)])
        model=np.asarray(arm.ik.model.jnt_range[arm.ik.dof_ids])
        limits=np.column_stack([np.maximum(urdf[:,0],model[:,0]),np.minimum(urdf[:,1],model[:,1])])
        up=-arm.down_axis(); tangent=np.cross(up,[1.,0,0]);tangent/=np.linalg.norm(tangent)
        first=np.cross(tangent,up)
        original_pose=arm._fk_pose(q)
        gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
        class FrozenRPC:
            def __getattr__(self,name):
                if name==f'get_{arm.side}_ee_pose':return lambda: original_pose
                raise RuntimeError('Read-only planner forbids RPC '+name)
        arm.rpc=FrozenRPC();arm.q=lambda:q.copy()
        opening=obs['after']['gripper_ratio'];arm.gripper=lambda:opening
        arm._gain=lambda i,s:gains[i,s]
        options=[]
        fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
        mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
        offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
        for tilt in (5,10,15,20,25,30):
            for az in range(0,360,30):
                axis=-up*np.cos(np.radians(tilt))+np.sin(np.radians(tilt))*(first*np.cos(np.radians(az))+tangent*np.sin(np.radians(az)))
                pose=plan_pose(arm,jaw-axis*offset[2],axis)
                states=np.array([pose['start_q'],pose['predicted_q'],pose['nominal_terminal_q']])
                if not pose['valid'] or np.any(states<limits[:,0]) or np.any(states>limits[:,1]):continue
                terminal=arm._fk_pose(pose['nominal_terminal_q']); mat=terminal.rotation().as_matrix()@fixed@mount
                j=terminal.translation()+mat@offset
                d=project(j+.025*mat[:,1])-project(j-.025*mat[:,1])
                predicted=result['finger_direction_deg']+wrap(np.degrees(np.arctan2(d[1],d[0]))-initial)
                options.append(dict(tilt_deg=tilt,azimuth_deg=az,axis=axis.tolist(),
                    predicted_difference_deg=wrap(predicted-result['face_direction_deg']),
                    jaw_error_m=float(np.linalg.norm(j-jaw)),pose=pose))
        options.sort(key=lambda x:(abs(x['predicted_difference_deg'])>3,x['tilt_deg'],abs(x['predicted_difference_deg'])))
        report['pointing_candidates']=options
        report['desired_closing_direction_robot']=mounted[:,1].tolist()
    (a.output/'roll_hypothesis.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='pointing_candidates'},indent=2))
    if a.search_pointing:print(json.dumps({'shortlist':[{k:v for k,v in c.items() if k!='pose'} for c in options[:5]]},indent=2))


if __name__=='__main__':main()
