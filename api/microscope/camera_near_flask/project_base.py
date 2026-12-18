"""Overlay a transported base reference on an unchanged current RGB image, 2026-10-18."""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','base','observation','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import _pose
base=json.loads(a.base.read_text());obs=json.loads((a.observation/'report.json').read_text());data=np.load(a.observation/'frame.npz');arm=Arm(obs['after']['arm']);o,r=_pose(arm,np.array(obs['after']['q_rad']))
world=np.array(base['base_vertices_flange_local_m'])@r.T+o;basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]));co=basis[0];cr=(basis[1:]-co).T;cam=(world-co)@cr;fx,fy,cx,cy=data['intrinsics'];uv=np.c_[cam[:,0]/cam[:,2]*fx+cx,cam[:,1]/cam[:,2]*fy+cy]
im=Image.fromarray(data['rgb']);ImageDraw.Draw(im).polygon([tuple(v) for v in uv],outline='cyan',width=2);im.rotate(-obs['rotation_cw_deg'],expand=True).save(a.output)
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up);print(json.dumps(dict(predicted_base_robot_m=world.tolist(),base_normal_up_dot=float((r@base['base_normal_flange_local'])@up),raw_pixels=uv.tolist()),indent=2))
