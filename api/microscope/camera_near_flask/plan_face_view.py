"""Read-only public Cartesian/pointing search to view a measured face while retaining the jaw, 2026-10-18.

Measured face normal is a hypothesis from a reviewed depth region. This script
only predicts poses; all native tool, full payload and cap checks remain needed.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','face','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision,clearance
from validate_pose import plan_pose,_pose
face=json.loads(a.face.read_text());obs=json.loads((Path(face['observation'])/'report.json').read_text());arm=Arm(obs['after']['arm']);q=arm.q().copy();ratio=arm.gripper();origin,rot=_pose(arm,q)
if np.max(abs(q-obs['after']['q_rad']))>.0015:raise ValueError('Face measurement pose changed')
basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]));co=basis[0];cr=(basis[1:]-co).T;n=cr@np.array(face['face_normal_camera']);center=np.mean(face['corners_robot_m'],axis=0)
if n@(co-center)<0:n=-n
nl=rot.T@n;cl=rot.T@(center-origin);jaw=np.array(clearance.jaw_point(arm)['jaw_point_m']);jl=rot.T@(jaw-origin);axis=arm.tool_axis();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only prediction')
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
def evaluate(x,details=False):
 az,el=x[:2];direction=np.array([np.cos(az)*np.cos(el),np.sin(az)*np.cos(el),np.sin(el)]);plan=plan_pose(arm,x[2:],direction);o,r=_pose(arm,np.array(plan['nominal_terminal_q']));j=o+r@jl;body=o+r@cl;want=co-body;want/=np.linalg.norm(want);actual=r@nl;err=j-jaw;angle=float(np.degrees(np.arccos(np.clip(actual@want,-1,1))))
 if details:return dict(plan=plan,tool_axis=direction.tolist(),delta_m=(x[2:]-origin).tolist(),jaw_error_m=float(np.linalg.norm(err)),view_angle_deg=angle)
 return np.r_[err/.005,(actual-want)/.12,plan['residuals']['nominal_terminal']['tool_axis_deg']/5]
x=np.r_[np.arctan2(axis[1],axis[0]),np.arcsin(axis[2]),origin];rows=[]
for shift in (0,.3,-.3):
 seed=x.copy();seed[0]+=shift;fit=least_squares(evaluate,seed,bounds=(np.r_[-np.inf,-np.pi/2,arm.wmin],np.r_[np.inf,np.pi/2,arm.wmax]),diff_step=2e-3,max_nfev=50,ftol=1e-5,xtol=1e-5,gtol=1e-5)
 row=evaluate(fit.x,True);row['nfev']=fit.nfev;rows.append(row)
rows.sort(key=lambda r:(not r['plan']['valid'],r['jaw_error_m']*1000+r['view_angle_deg']))
result=dict(current_q=q.tolist(),face_reference=str(a.face),initial_view_angle_deg=float(np.degrees(np.arccos(np.clip(n@((co-center)/np.linalg.norm(co-center)),-1,1)))),candidates=rows,motion_commanded=False)
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({**{k:v for k,v in result.items() if k!='candidates'},'candidates':[{k:v for k,v in r.items() if k!='plan'}|dict(valid=r['plan']['valid']) for r in rows]},indent=2))
