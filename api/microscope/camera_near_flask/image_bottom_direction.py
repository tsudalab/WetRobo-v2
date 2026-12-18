"""Map reviewed cap/bottom image anchors to tilt hypotheses, 2026-10-18.

Uses accepted camera transform unchanged. Equal camera depth is a hypothesis,
not a transparent-object depth measurement. Writes no actuator command. Actual
post-motion anchors must verify the direction; neither IK nor projection suffices.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','observation','source','output'):p.add_argument('--'+key,type=Path,required=True)
for key in ('cap','bottom','destination'):p.add_argument('--'+key,type=float,nargs=2,required=True)
p.add_argument('--bottom-depth-offsets-m',type=float,nargs='+',help='Explicit uncertain bottom depth minus cap depth; negative means bottom nearer camera')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import _pose
o=json.loads((a.observation/'report.json').read_text());s=json.loads((a.source/'report.json').read_text());f=np.load(a.observation/'frame.npz')
if o['rotation_cw_deg']!=90:raise ValueError('Expected reviewed upright CW90 image')
arm=Arm(o['after']['arm']);pos,rot=_pose(arm,np.array(o['after']['q_rad']));sr=_pose(arm,np.array(s['after']['q_rad']))[1]
axis=np.array(o['tool_axis']);jaw=pos+arm.profile['tool']['jaw_point_link6_m'][2]*axis
base=vision.to_robot(o['camera'],np.vstack([np.zeros(3),np.eye(3)]));t=base[0];r=(base[1:]-t).T
fx,fy,cx,cy=f['intrinsics'];h,w=f['rgb'].shape[:2];depth=float(((jaw-t)@r)[2])
def ray(px,z):
 u,v=px[1],h-1-px[0]
 return r@np.array([(u-cx)/fx*z,(v-cy)/fy*z,z])+t
cap=ray(a.cap,depth);bottom=ray(a.bottom,depth);capaxis=cap-bottom;capaxis/=np.linalg.norm(capaxis)
observed=np.array(a.bottom)-a.cap;desired=np.array(a.destination)-a.cap
signed=float(np.arctan2(np.cross(observed,desired),observed@desired))
targetaxis=Rotation.from_rotvec(r[:,2]*signed).apply(axis)
depth_extra={}
if a.bottom_depth_offsets_m:
 vectors=np.array([ray(a.bottom,depth+dz)-cap for dz in a.bottom_depth_offsets_m]);vectors/=np.linalg.norm(vectors,axis=1)[:,None]
 mid=vectors[len(vectors)//2];away=r[:,2]/np.linalg.norm(r[:,2]);turnaxis=np.cross(mid,away);turnaxis/=np.linalg.norm(turnaxis)
 turn=np.arccos(np.clip(mid@away,-1,1));targetaxis=Rotation.from_rotvec(turnaxis*turn).apply(axis)
 depth_extra=dict(bottom_depth_offsets_hypothesis_m=a.bottom_depth_offsets_m,
  bottom_axes_source_robot=(vectors@rot@sr.T).tolist(),camera_away_robot=away.tolist(),
  interpretation='Operator says bottom still in front; optimize signed depth, not screen-right. Depth offsets are bounds hypotheses, not measured depth.')
a.output.mkdir(parents=True,exist_ok=False)
reference=dict(source_observation=str(a.source),cap_axis_source_robot=(sr@rot.T@capaxis).tolist(),minimum_elevation_deg=-70,
 status='Fresh reviewed cap-bottom rays, equal-depth hypothesis; 20-degree margin from forbidden straight-down; inspect actual cap',
 observation=str(a.observation),cap_upright=a.cap,bottom_upright=a.bottom,destination_upright=a.destination,
 camera_rotation_robot=r.tolist(),camera_translation_robot=t.tolist(),intrinsics=f['intrinsics'].tolist(),image_height=h,
 cap_robot_hypothesis=cap.tolist(),bottom_robot_hypothesis=bottom.tolist(),source_rotation=sr.tolist(),depth_hypothesis_m=depth,
 signed_image_turn_deg=float(np.degrees(signed)))
reference.update(depth_extra)
(a.output/'reference.json').write_text(json.dumps(reference,indent=2)+'\n')
(a.output/'axis.json').write_text(json.dumps(dict(tool_axis=targetaxis.tolist(),status='Image-turn hypothesis requiring public IK and full sweep checks'))+'\n')
im=Image.open(a.observation/'upright.png');d=ImageDraw.Draw(im)
d.line([tuple(a.cap),tuple(a.bottom)],fill='red',width=3);d.line([tuple(a.cap),tuple(a.destination)],fill='lime',width=3)
for label,pt in [('cap',a.cap),('bottom',a.bottom),('microscope',a.destination)]:d.text((pt[0]+5,pt[1]),label,fill='yellow')
im.save(a.output/'anchors.png');print(json.dumps(reference,indent=2))
