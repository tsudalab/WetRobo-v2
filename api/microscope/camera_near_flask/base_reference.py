"""Reconstruct a reviewed visible base using the transported measured support plane, 2026-10-18.

Transparent base corners are image measurements; no-slip transport of the
source plane is an explicit hypothesis, not an independent depth measurement.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','lift','support','corners','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import _pose
source=json.loads((a.source/'report.json').read_text());lift=json.loads((a.lift/'report.json').read_text());support=json.loads(a.support.read_text());data=np.load(a.lift/'frame.npz')
arm=Arm(source['after']['arm']);so,sr=_pose(arm,np.array(source['after']['q_rad']));lo,lr=_pose(arm,np.array(lift['after']['q_rad']))
T=np.array(support['calibration']['T_robot_camera']);R=T[:3,:3];origin=T[:3,3];normal=R@np.array(support['camera_normal_from_registered_vertical']);offset=-support['pooled_offset_median_m']-normal@origin
cn=lr@sr.T@normal;coff=offset+normal@so-cn@lo
upright=np.array(json.loads(a.corners.read_text()),float);h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics'];uv=np.c_[upright[:,1],h-1-upright[:,0]]
rays=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy,np.ones(len(uv))]@R.T;scale=(-coff-cn@origin)/(rays@cn)
if np.any(scale<=0):raise ValueError('Base plane behind camera')
world=origin+scale[:,None]*rays;local=(world-lo)@lr
result=dict(source_observation=str(a.source),lift_observation=str(a.lift),corners_upright_px=upright.tolist(),base_vertices_flange_local_m=local.tolist(),base_center_flange_local_m=local.mean(axis=0).tolist(),base_normal_flange_local=(sr.T@normal).tolist(),edge_lengths_m=np.linalg.norm(np.roll(world,-1,axis=0)-world,axis=1).tolist(),status='Ray/transported-source-plane geometry hypothesis requiring current image agreement and measured destination contact')
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
