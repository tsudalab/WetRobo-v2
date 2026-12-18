"""Read-only public-API endpoint search for a supported flask, 2026-10-17.

The selected source body-bottom ray and source support normal are hypotheses.
Optimize flange xyz plus tool pointing to place that body reference level over
a freshly measured destination. This does not certify route, grasp or support.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.optimize import least_squares

p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','source','support','destination','output'):p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--body-centre-raw',nargs=2,type=float,required=True)
p.add_argument('--hover-m',type=float,default=.05)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision
from validate_pose import plan_pose,_pose
source=json.loads((a.source/'report.json').read_text());support=json.loads(a.support.read_text());dest=json.loads(a.destination.read_text())
arm=Arm(source['after']['arm']);q=arm.q().copy();before=arm.state();ratio=arm.gripper()
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
data=np.load(a.source/'frame.npz');h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics']
u,v=np.array(a.body_centre_raw)*[w-1,h-1];ray=np.array([(u-cx)/fx,(v-cy)/fy,1.])
normal=np.array(support['camera_normal_from_registered_vertical']);point=ray*support['pooled_offset_median_m']/(normal@ray)
body=vision.to_robot(source['camera'],point[None])[0]
so,sr=_pose(arm,np.array(source['after']['q_rad']));body_local=(body-so)@sr;normal_local=up@sr
target=np.array(dest['selections']['body_front_hypothesis']['point_robot_m'])+a.hover_m*up
arm.ik.update_configuration(q);pose=arm.ik.forward_kinematics();current_origin,current_rotation=_pose(arm,q)
axis=arm.tool_axis().copy();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only adapter refuses '+name)
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
goal=current_origin+target-(current_rotation@body_local+current_origin)
initial=np.r_[np.arctan2(axis[1],axis[0]),np.arcsin(axis[2]),np.clip(goal,arm.wmin+1e-5,arm.wmax-1e-5)]
def evaluate(x,details=False):
    az,el=x[:2];direction=np.array([np.cos(az)*np.cos(el),np.sin(az)*np.cos(el),np.sin(el)])
    plan=plan_pose(arm,x[2:],direction);origin,rotation=_pose(arm,np.array(plan['nominal_terminal_q']))
    predicted=rotation@body_local+origin;predicted_normal=rotation@normal_local
    error=predicted-target;tilt=np.degrees(np.arccos(np.clip(predicted_normal@up,-1,1)))
    arm.ik.update_configuration(q)
    if details:return dict(plan=plan,body_error_m=float(np.linalg.norm(error)),tilt_deg=float(tilt),predicted_body_m=predicted.tolist(),axis=direction.tolist())
    return np.r_[error/.01,(predicted_normal-up)/.1,plan['residuals']['nominal_terminal']['tool_axis_deg']/10]
fit=least_squares(evaluate,initial,bounds=(np.r_[-np.inf,-np.pi/2,arm.wmin],np.r_[np.inf,np.pi/2,arm.wmax]),diff_step=2e-3,max_nfev=80,xtol=1e-5,ftol=1e-5,gtol=1e-5)
result=evaluate(fit.x,True);result.update(before=before,created_s=time.time(),source=str(a.source),support=str(a.support),destination=str(a.destination),body_source_m=body.tolist(),target_body_m=target.tolist(),hover_m=a.hover_m,nfev=fit.nfev,motion_commanded=False,limitation='Post-close source body normal approximated by support normal. Endpoint only; requires current visual orientation, payload route and support checks.')
a.output.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='plan'}|dict(plan_valid=result['plan']['valid'],reasons=result['plan']['reasons']),indent=2))
