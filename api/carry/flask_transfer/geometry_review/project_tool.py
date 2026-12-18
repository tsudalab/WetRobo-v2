"""Read-only projection of the hub's exact tool model for visual review."""
import sys,json,time
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
sys.path.insert(0,'/home/user/src/google/wetrobo-hub')
from hub import clearance,vision,objects
from hub.motion import Arm
arm=Arm('arm1',token='');frame=vision.snapshot('side');r,origin=clearance.link6_pose(arm)
T=np.asarray(vision.transforms()['side']) if hasattr(vision,'transforms') else np.asarray(json.loads(Path('/home/user/src/google/wetrobo-hub/registry/calibration/side.json').read_text())['T_robot_camera'])
# Require accepted registry via the hub even though this is an inverse projection.
vision.to_robot('side',np.zeros((1,3)))
def uv(robot):
 p=(robot-T[:3,3])@T[:3,:3]
 return np.column_stack((frame.fx*p[:,0]/p[:,2]+frame.cx,frame.fy*p[:,1]/p[:,2]+frame.cy))
im=Image.fromarray(frame.rgb);draw=ImageDraw.Draw(im)
model=origin+clearance.tool_model()@r.T
for x,y in uv(model):draw.point((round(x),round(y)),fill=(255,40,30))
for key,col in [('jaw_point_m','cyan'),('jaw_tip_m','yellow'),('ee_m','lime')]:
 x,y=uv(np.asarray([clearance.jaw_point(arm)[key]]))[0];draw.ellipse((x-5,y-5,x+5,y+5),outline=col,width=2);draw.text((x+8,y),key,fill=col)
metadata=json.loads(Path('/home/user/src/google/wetrobo-hub/state/frames/side.json').read_text());rotation=metadata['display_rotated_cw_deg']
root=Path(__file__).resolve().parent
Image.fromarray(frame.rgb).rotate(-rotation,expand=True).save(root/'observed.jpg')
im.rotate(-rotation,expand=True).save(root/'hub_model_projection.jpg')
(root/'state.json').write_text(json.dumps({'frame_unix_s':frame.unix_s,'state':arm.state(),'jaw':clearance.jaw_point(arm),'T_robot_camera':T.tolist(),'link6_rotation':r.tolist()},indent=2))
monitor=Path('/home/user/src/google/wetrobo-hub/state/analysis/labowner')
for name in ['observed.jpg','hub_model_projection.jpg']:(monitor/(time.strftime('%Y%m%d-%H%M%S')+'-'+name)).write_bytes((root/name).read_bytes())
print(root/'hub_model_projection.jpg')
