"""Estimate a reviewed rectangular face normal from image vanishing directions, 2026-10-18.

No depth, calibration modification or motion. Rectangle identity and corner
accuracy are hypotheses; near-edge-on or nonorthogonal fits are unreliable.
"""
import argparse,json,sys
from pathlib import Path
import cv2,numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','corners','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub import vision
obs=json.loads((a.observation/'report.json').read_text());data=np.load(a.observation/'frame.npz');points=np.array(json.loads(a.corners.read_text()));h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics']
uv=np.c_[points[:,1],h-1-points[:,0]];normalized=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy].astype(np.float32)
H=cv2.getPerspectiveTransform(np.array([[0,0],[1,0],[1,1],[0,1]],np.float32),normalized)
x,y=H[:3,0],H[:3,1];normal=np.cross(x,y);normal/=np.linalg.norm(normal)
basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]));R=(basis[1:]-basis[0]).T;up=np.array(obs['vertical']);up/=np.linalg.norm(up);robot=R@normal
if robot@up<0:robot=-robot;normal=-normal
result=dict(normal_robot=robot.tolist(),normal_camera=normal.tolist(),normal_tilt_from_up_deg=float(np.degrees(np.arccos(np.clip(robot@up,-1,1)))),orthogonality_error_deg=float(abs(90-np.degrees(np.arccos(np.clip(x@y/np.linalg.norm(x)/np.linalg.norm(y),-1,1))))),aspect_ratio_hypothesis=float(np.linalg.norm(x)/np.linalg.norm(y)),image_area_px2=float(cv2.contourArea(uv.astype(np.float32))),status='Single-image rectangular-face hypothesis; inspect and evaluate corner sensitivity before metric use')
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
