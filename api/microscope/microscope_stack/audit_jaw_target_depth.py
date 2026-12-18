"""Compare measured target depth cells with a model jaw in camera coordinates.

First tried 2026-10-18. Frozen RGB-D and recorded arm pose only; no motion.
Each cell remains a surface return, not an automatically accepted object centre.
Inspect the overlay for target/background identity before using any median.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw

p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','target-observation','jaw-observation','output'):
    p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--target-box',type=float,nargs=4,required=True,help='Raw normalized RGB box')
p.add_argument('--delta-robot',type=float,nargs=3,default=[0.,0.,0.],help='Translation hypothesis, preserving measured tool direction')
p.add_argument('--support',type=Path)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import vision,identity,registry
t=json.loads((a.target_observation/'report.json').read_text())
j=json.loads((a.jaw_observation/'report.json').read_text())
if t['camera']!=j['camera']:raise ValueError('Same camera required')
data=np.load(a.target_observation/'frame.npz');rgb=data['rgb'];depth=data['depth']
h,w=rgb.shape[:2];dh,dw=depth.shape;fx,fy,cx,cy=data['intrinsics']
rr,cc=np.indices(depth.shape);uu=(cc+.5)*w/dw-.5;vv=(rr+.5)*h/dh-.5
x0,y0,x1,y1=np.asarray(a.target_box)*[w-1,h-1,w-1,h-1]
valid=(uu>=x0)&(uu<=x1)&(vv>=y0)&(vv<=y1)&vision.valid_depth(depth)
rows,cols=np.nonzero(valid)
if not len(rows):raise ValueError('No target depth returns')
xyz=np.c_[(uu[valid]-cx)*depth[valid]/fx,(vv[valid]-cy)*depth[valid]/fy,depth[valid]]
basis=vision.to_robot(t['camera'],np.vstack([np.zeros(3),np.eye(3)]))
rotation=(basis[1:]-basis[0]).T
profile=json.loads((a.hub_root/'arms'/f"{j['after']['arm']}.json").read_text())
offset=np.asarray(profile['tool']['jaw_point_link6_m'])
if np.linalg.norm(offset[:2])>1e-9:raise ValueError('Axial jaw required')
jaw_robot=np.asarray(j['after']['ee_xyz_m'])+offset[2]*np.asarray(j['tool_axis'])
jaw=(jaw_robot-basis[0])@rotation
predicted=(jaw_robot+np.asarray(a.delta_robot)-basis[0])@rotation
project=lambda point: (point[:2]/point[2]*[fx,fy]+[cx,cy]).tolist()
support=json.loads(a.support.read_text()) if a.support else None
samples=[];pic=Image.fromarray(rgb);draw=ImageDraw.Draw(pic)
for i,(r,c,pt) in enumerate(zip(rows,cols,xyz)):
    u,v=float(uu[r,c]),float(vv[r,c]);half=min(w/dw,h/dh)/2
    draw.rectangle((u-half,v-half,u+half,v+half),outline='yellow',width=1)
    samples.append(dict(id=i,depth_row=int(r),depth_col=int(c),raw_uv=[u,v],camera_m=pt.tolist(),
        height_above_support_m=None if support is None else float(pt@np.asarray(support['camera_normal_from_registered_vertical'])-support['pooled_offset_median_m'])))
quantiles=np.quantile(xyz[:,2],[0,.1,.5,.9,1]).tolist()
a.output.mkdir(parents=True,exist_ok=False)
crop=pic.crop((int(x0)-25,int(y0)-25,int(x1)+25,int(y1)+25)).rotate(-t['rotation_cw_deg'],expand=True)
crop=crop.resize((crop.width*8,crop.height*8),Image.Resampling.NEAREST);crop.save(a.output/'target-cells.png')
pic.rotate(-t['rotation_cw_deg'],expand=True).save(a.output/'target-regions.jpg')
result=dict(target_observation=str(a.target_observation),jaw_observation=str(a.jaw_observation),
 target_frame_s=t['frame_s'],jaw_frame_s=j['frame_s'],target_box_raw_norm=a.target_box,
 depth_quantiles_m=quantiles,samples=samples,
 jaw_robot_m=jaw_robot.tolist(),jaw_camera_m=jaw.tolist(),jaw_projection_raw_px=project(jaw),
 translation_hypothesis_robot_m=a.delta_robot,predicted_jaw_camera_m=predicted.tolist(),
 predicted_projection_raw_px=project(predicted),target_surface_median_minus_predicted_jaw_depth_m=quantiles[2]-predicted[2],
 model_jaw_depth_uncertainty_m=None,target_identity_confirmed=False,motion_authorized=False,
 limitation='RGB-depth cell identity, model jaw accuracy, target centre/surface offset and temporal correspondence require review. No motion or calibration change.')
(a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
published=registry.ROOT/'state/analysis'/identity.current_member()/f'{a.output.name}-target-cells.png';crop.save(published)
print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
