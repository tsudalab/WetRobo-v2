"""Find nearest down-pointing flange on a measured height plane, 2026-10-22.

Read-only runtime-model feasibility diagnostic, not physical reach certification,
clearance, a support location approval, or a joint-space motion instruction.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--preview',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--seed-report',type=Path,help='Saved axis-only diagnostic seeds, no motion')
p.add_argument('--maximum-height',action='store_true',help='Read-only maximum-height diagnostic under downward-axis and workspace constraints')
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm,SITE_IN_LINK6
arm=Arm(a.arm)
goal=np.asarray(json.loads(a.preview.read_text())['plan']['goal'])
q0=arm.q().copy(); driven=np.asarray(arm.profile['driven_joints'])
bounds=arm.joint_ranges()[driven]
up=-arm.down_axis(); horizontal=np.eye(3)-np.outer(up,up)
b1=np.array([1.,0,0]); b1-=up*(b1@up); b1/=np.linalg.norm(b1)
b2=np.cross(up,b1)
fixed=Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T[:,2]
def measure(x):
    q=q0.copy();q[driven]=x
    pose=arm._fk_pose(q)
    return q,np.asarray(pose.translation()),np.asarray(pose.rotation().as_matrix())@fixed
def cost(x):
    q,xyz,axis=measure(x)
    if a.maximum_height:
        return float(-xyz@up+1e-7*np.sum((horizontal@(xyz-goal))**2))
    return float(np.sum((horizontal@(xyz-goal))**2)+1e-7*np.sum((q-q0)**2))
def constraints(x):
    _,xyz,axis=measure(x)
    return np.array([axis@b1,axis@b2] if a.maximum_height else [(xyz-goal)@up,axis@b1,axis@b2])
rng=np.random.default_rng(22)
seeds=[np.clip(q0[driven],bounds[:,0],bounds[:,1]),np.clip(np.asarray(arm.profile['home_q_rad'])[driven],bounds[:,0],bounds[:,1])]
if a.seed_report:
    seeds[:0]=[np.clip(np.asarray(row['q'])[driven],bounds[:,0],bounds[:,1]) for row in json.loads(a.seed_report.read_text())['results'][:2]]
seeds.extend(rng.uniform(bounds[:,0],bounds[:,1]) for _ in range(6))
rows=[]
for seed in seeds:
    fit=minimize(cost,seed,method='SLSQP',bounds=bounds,
        constraints=[{'type':'eq','fun':constraints},{'type':'ineq','fun':lambda x:np.r_[-measure(x)[2]@up,measure(x)[1]-arm.wmin,arm.wmax-measure(x)[1]]}],
        options={'maxiter':180,'ftol':1e-10,'eps':1e-5})
    q,xyz,axis=measure(fit.x)
    error=float(np.degrees(np.arccos(np.clip(-axis@up,-1,1))))
    height=float((xyz-goal)@up)
    within=bool(np.all(xyz>=arm.wmin)&np.all(xyz<=arm.wmax))
    rows.append(dict(success=bool(fit.success),message=fit.message,model_q=q.tolist(),flange_m=xyz.tolist(),
        target_delta_m=(xyz-goal).tolist(),horizontal_distance_m=float(np.linalg.norm(horizontal@(xyz-goal))),
        height_error_m=height,axis_error_deg=error,inside_workspace=within,
        valid=bool((a.maximum_height or abs(height)<.0015) and error<2 and within)))
rows.sort(key=lambda r:(not r['valid'],r['horizontal_distance_m'] if r['valid'] else abs(r['height_error_m'])+r['axis_error_deg']/100))
if a.maximum_height: rows.sort(key=lambda r:(not r['valid'],-r['height_error_m']))
report=dict(goal_m=goal.tolist(),measured_q=q0.tolist(),results=rows,motion_commanded=False,
    maximum_height_diagnostic=a.maximum_height,
    limitation='Model-only: measured supported cap height and unchanged runtime joint bounds; fresh clearance and public API planning required')
a.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(rows[0]))
