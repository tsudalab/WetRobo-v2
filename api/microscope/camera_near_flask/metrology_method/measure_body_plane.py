"""Inspect an observed flask-face depth plane and base-edge rays, 2026-10-18.

Only selected visible face pixels inside an explicit foreground depth interval
are fitted. Report residuals and sample count; no release or motion authority.
Rectangular-face identity and the depth interval require image review.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','selection','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub import vision
obs=json.loads((a.observation/'report.json').read_text());data=np.load(a.observation/'frame.npz');spec=json.loads(a.selection.read_text());rgb=data['rgb'];dep=data['depth'];h,w=rgb.shape[:2];dh,dw=dep.shape;fx,fy,cx,cy=data['intrinsics']
f=vision.Frame(obs['camera'],rgb,dep,fx,fy,cx,cy,w/dw,h/dh,obs['frame_s']);rr,cc=np.indices(dep.shape);u=(cc+.5)*w/dw-.5;v=(rr+.5)*h/dh-.5;x0,y0,x1,y1=np.array(spec['box_raw_norm'])*[w-1,h-1,w-1,h-1]
lo,hi=spec['camera_depth_hypothesis_m'];mask=(u>=x0)&(u<=x1)&(v>=y0)&(v<=y1)&vision.valid_depth(dep)&(dep>=lo)&(dep<=hi);rows,cols=np.nonzero(mask);camera=vision.backproject(f,rows,cols)
if len(camera)<12:raise ValueError('Fewer than 12 foreground face points')
center=np.median(camera,axis=0);_,_,vh=np.linalg.svd(camera-center,full_matrices=False);normal=vh[-1];offset=-normal@center;res=camera@normal+offset
keep=abs(res-np.median(res))<=max(.003,3*np.median(abs(res-np.median(res))))
center=np.mean(camera[keep],axis=0);_,sv,vh=np.linalg.svd(camera[keep]-center,full_matrices=False);normal=vh[-1];offset=-normal@center
pix=np.array(spec['face_corners_upright_px']);uv=np.c_[pix[:,1],h-1-pix[:,0]];rays=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy,np.ones(len(uv))];corners=rays*(-offset/(rays@normal))[:,None];robot=vision.to_robot(obs['camera'],corners)
long=(robot[0]+robot[1]-robot[2]-robot[3]);long/=np.linalg.norm(long);up=np.array(obs['vertical']);up/=np.linalg.norm(up)
result=dict(observation=str(a.observation),selection=spec,points=len(camera),inliers=int(keep.sum()),rms_m=float(np.sqrt(np.mean((camera[keep]@normal+offset)**2))),singular_values_m=sv.tolist(),face_normal_camera=normal.tolist(),face_offset_camera_m=float(offset),corners_robot_m=robot.tolist(),edge_lengths_m=np.linalg.norm(np.roll(robot,-1,axis=0)-robot,axis=1).tolist(),body_axis_robot=long.tolist(),body_axis_elevation_deg=float(np.degrees(np.arcsin(np.clip(long@up,-1,1)))),base_front_mid_robot_m=((robot[2]+robot[3])/2).tolist(),depth_range_m=[float(camera[:,2].min()),float(camera[:,2].max())],limitation='Single-frame selected opaque markings on transparent face; identity, mixed-depth bias and stability must be reviewed')
a.output.mkdir(parents=True,exist_ok=False);(a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n');np.savez_compressed(a.output/'points.npz',camera=camera,inliers=keep)
im=Image.fromarray(rgb);dr=ImageDraw.Draw(im);dr.rectangle([x0,y0,x1,y1],outline='yellow',width=2);dr.polygon([tuple(p) for p in uv],outline='cyan',width=2);im.rotate(-obs['rotation_cw_deg'],expand=True).save(a.output/'selection.png');print(json.dumps(result,indent=2))
