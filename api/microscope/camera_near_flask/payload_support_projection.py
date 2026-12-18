"""Project current carried envelope vertically onto measured support, 2026-10-18.

Read-only diagnostic. Envelope/rigid-attachment hypotheses are not support proof.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','archive','observation','stage','selection','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import _pose
d=np.load(a.archive);obs=json.loads((a.observation/'report.json').read_text());stage=json.loads(a.stage.read_text());selection=json.loads(a.selection.read_text())
arm=Arm(obs['after']['arm']);up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
so,sr=_pose(arm,d['q'][0]);local=(d['payload_world'][0]-so)@sr
o,r=_pose(arm,np.array(obs['after']['q_rad']));world=local@r.T+o
data=np.load(a.observation/'frame.npz');h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics'];t=d['transform']
uv=np.array(selection['stage_polygon_raw_norm'])*[w-1,h-1]
rays=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy,np.ones(len(uv))]
n=np.array(stage['camera_normal_from_registered_vertical']);off=stage['pooled_offset_median_m']
polygon=(rays*(off/(rays@n))[:,None])@t[:3,:3].T+t[:3,3]
height=(world-polygon[0])@up;projected=world-height[:,None]*up
basis=np.array([[1.,0.,0.],np.cross(up,[1.,0.,0.])]).T
surface=polygon@basis;surface=surface[ConvexHull(surface).vertices];edges=np.roll(surface,-1,axis=0)-surface
foot=projected@basis;foot=foot[ConvexHull(foot).vertices]
margins=[[(e[0]*(x-v)[1]-e[1]*(x-v)[0])/np.linalg.norm(e) for v,e in zip(surface,edges)] for x in foot]
def image_points(points):
 c=(points-t[:3,3])@t[:3,:3];raw=np.c_[fx*c[:,0]/c[:,2]+cx,fy*c[:,1]/c[:,2]+cy]
 return np.c_[h-1-raw[:,1],raw[:,0]]
im=Image.open(a.observation/'upright.png');draw=ImageDraw.Draw(im)
for pts,col in ((polygon,'yellow'),(projected,'cyan')):
 pixels=image_points(pts);pixels=pixels[ConvexHull(pixels).vertices];draw.polygon([tuple(v) for v in pixels],outline=col,width=2)
a.output.mkdir(parents=True,exist_ok=False);im.save(a.output/'projection.png')
result=dict(whole_envelope_height_range_m=[float(min(height)),float(max(height))],footprint_minimum_margin_m=float(np.min(margins)),centroid_robot_m=world.mean(axis=0).tolist(),stage_centroid_m=polygon.mean(axis=0).tolist(),limitation='Hypothetical full envelope footprint, not observed base/support proof',motion_commanded=False)
(a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
