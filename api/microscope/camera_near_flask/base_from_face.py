"""Reconstruct a base from a measured adjacent face and reviewed back corner, 2026-10-18.

Assumes perpendicular cuboid faces. Depth fit, corner correspondence and
extrusion residual must be reviewed; this is not support/contact proof.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','face','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--back-left-upright',nargs=2,type=float,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import _pose
face=json.loads(a.face.read_text());obsdir=Path(face['observation']);obs=json.loads((obsdir/'report.json').read_text());data=np.load(obsdir/'frame.npz');arm=Arm(obs['after']['arm']);o,r=_pose(arm,np.array(obs['after']['q_rad']));up=np.array(obs['vertical']);up/=np.linalg.norm(up)
basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]));co=basis[0];cr=(basis[1:]-co).T;normal=cr@np.array(face['face_normal_camera']);front=np.array(face['corners_robot_m']);center=front.mean(axis=0)
if normal@(co-center)<0:normal=-normal
left,right=front[3],front[2];edge=right-left;base_n=np.cross(edge,normal);base_n/=np.linalg.norm(base_n)
if base_n@up<0:base_n=-base_n
h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics'];x,y=a.back_left_upright;ray=cr@np.array([(y-cx)/fx,(h-1-x-cy)/fy,1.]);inward=-normal
distance,scale=np.linalg.lstsq(np.column_stack([inward,-ray]),co-left,rcond=None)[0];back=left+distance*inward;residual=float(np.linalg.norm(back-(co+scale*ray)))
if distance<=0 or scale<=0:raise ValueError('Back corner behind front or camera')
world=np.array([left,right,right+distance*inward,back]);local=(world-o)@r
result=dict(source_observation=str(obsdir),face_report=str(a.face),base_vertices_flange_local_m=local.tolist(),base_center_flange_local_m=local.mean(axis=0).tolist(),base_normal_flange_local=(r.T@base_n).tolist(),base_corners_robot_m=world.tolist(),base_depth_m=float(distance),base_width_m=float(np.linalg.norm(edge)),back_corner_ray_residual_m=residual,base_normal_vs_body_axis_deg=float(np.degrees(np.arccos(np.clip(base_n@face['body_axis_robot'],-1,1)))),status='Measured-face plus rectangular-body hypothesis; placement requires fresh projection agreement, uncertainty containment and actual support')
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
