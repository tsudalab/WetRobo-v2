"""Predict bounded empty-tool retreats from measured feedback, 2026-10-18.

Runtime pointing and vertical define candidates. No actuator calls; valid IK
does not establish clearance. Every selected route needs a fresh scene audit.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();axis=np.array(arm.tool_axis())
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation())
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only prediction: '+name)
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
horizontal=np.array([1.,0,0]);horizontal-=up*(up@horizontal);horizontal/=np.linalg.norm(horizontal)
transverse=np.cross(up,horizontal)
axes=[axis]
for vector in (horizontal,transverse):
    for deg in (-20,-10,10,20):axes.append(Rotation.from_rotvec(vector*np.radians(deg)).apply(axis))
rows=[]
for shift in (-.03,0,.03):
    goal=origin+.05*up+shift*horizontal
    for candidate in axes:
        plan=plan_pose(arm,goal,candidate)
        if plan['valid']:
            rows.append(dict(candidate_index=len(rows),hover_plan=plan,
                jaw_vertical_change_hypothesis_m=float((goal-origin+arm.profile['tool']['jaw_point_link6_m'][2]*(candidate-axis))@up)))
rows.sort(key=lambda r:r['hover_plan']['branch_jump_rad'])
a.output.write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps([dict(index=r['candidate_index'],goal=r['hover_plan']['goal'],axis=r['hover_plan']['tool_axis'],jaw_rise=r['jaw_vertical_change_hypothesis_m']) for r in rows]))
