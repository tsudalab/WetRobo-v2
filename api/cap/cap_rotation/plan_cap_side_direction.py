"""Infer empty-hand roll toward a lying cap's opposing sidewalls, 2026-10-22.

Reviewed fingertip rays use the nominal tip-height plane. Bottle-axis rays use
a reviewed lying-object centre-height hypothesis. Neither is new calibration.
The roll is a correction hypothesis; actual opposing-side contact needs review.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','views','support','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--tips-side',nargs=4,type=float,required=True)
p.add_argument('--axis-head',nargs=4,type=float,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
from hub import vision,identity,registry
v=json.loads((a.views/'report.json').read_text());arm=Arm(v['after']['arm'])
if max(abs(arm.q()-v['after']['q_rad']))>.003:raise RuntimeError('Source pose changed')
up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
axis=np.asarray(arm.tool_axis());tip=arm.ee()+arm.profile['tool']['jaw_tip_link6_m'][2]*axis
table=np.asarray(json.loads(a.support.read_text())['selections']['support_surface']['point_robot_m'])
def unproject(camera,pixels,level):
    f=np.load(a.views/camera/'frame.npz');fx,fy,cx,cy=f['intrinsics']
    b=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]));o=b[0];rot=(b[1:]-o).T
    out=[]
    for u,v in np.asarray(pixels).reshape(2,2):
        d=rot@np.array([(u-cx)/fx,(v-cy)/fy,1.]);out.append(o+(level-o@up)/(d@up)*d)
    return np.asarray(out)
tips=unproject('side',a.tips_side,tip@up);body=unproject('head',a.axis_head,table@up+.035)
closing=tips[1]-tips[0];closing-=up*(closing@up);closing/=np.linalg.norm(closing)
body_axis=body[1]-body[0];body_axis-=up*(body_axis@up);body_axis/=np.linalg.norm(body_axis)
desired=np.cross(up,body_axis);desired/=np.linalg.norm(desired)
signed=np.degrees(np.arctan2((-up)@np.cross(closing,desired),closing@desired))
angles=[signed,signed+180,signed-180]
proposal=json.loads((Path(__file__).parents[2]/'see/molmo_er_grasp/roll_api/limit_profile_proposal.json').read_text())
r={'closing_axis_hypothesis':closing.tolist(),'bottle_axis_hypothesis':body_axis.tolist(),
   'closing_vs_bottle_axis_acute_deg':float(np.degrees(np.arccos(np.clip(abs(closing@body_axis),-1,1)))),
   'roll_candidates_deg':angles,'current_q6_rad':float(arm.q()[5]),'source':str(a.views),
   'hypotheses':'Actual image landmarks intersected with height planes; body centre35mm above support; no calibrated-transform changes.'}
a.output.mkdir(parents=True,exist_ok=False)
for camera,points in [('side',a.tips_side),('head',a.axis_head)]:
    im=Image.open(a.views/camera/'raw.png');d=ImageDraw.Draw(im);p0,p1=np.asarray(points).reshape(2,2)
    d.line([tuple(p0),tuple(p1)],fill='lime',width=3)
    rot=json.loads((a.views/camera/'report.json').read_text())['rotation_cw_deg']
    im.rotate(-rot,expand=True).save(a.output/f'{camera}-line.png')
(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
