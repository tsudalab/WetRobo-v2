"""Reconstruct a standing flask face from support and reviewed corners, 2026-10-19.

Assumes both selected bottom corners touch the measured stage and the face is
vertical. These assumptions are explicit, not a replacement for visual review.
Uses accepted camera calibration without changing it; sends no robot commands.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','stage','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--corners',type=float,nargs=8,required=True,help='Upright TL TR BR BL pixels')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub import vision
stage=json.loads(a.stage.read_text());obs=Path(stage['observation']);meta=json.loads((obs/'report.json').read_text());data=np.load(obs/'frame.npz')
h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics'];pix=np.array(a.corners).reshape(4,2)
uv=np.c_[pix[:,1],h-1-pix[:,0]];rays=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy,np.ones(4)]
up=np.array(stage['camera_normal_from_registered_vertical']);off=stage['pooled_offset_median_m']
lower=rays[2:]*((off/(rays[2:]@up))[:,None]);edge=lower[0]-lower[1];normal=np.cross(edge,up);normal/=np.linalg.norm(normal)
face_offset=normal@lower[0];corners=rays*(face_offset/(rays@normal))[:,None]
world=vision.to_robot(meta['camera'],corners);basis=vision.to_robot(meta['camera'],np.vstack([np.zeros(3),np.eye(3)]));rotation=(basis[1:]-basis[0]).T
result=dict(source=str(a.stage),corners_upright_px=pix.tolist(),corners_robot_m=world.tolist(),normal_robot=(rotation@normal).tolist(),edge_lengths_m=np.linalg.norm(np.roll(world,-1,axis=0)-world,axis=1).tolist(),status='Standing vertical-face and common stage-contact hypothesis; inspect base correspondence before carrying or release',motion_commanded=False)
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
