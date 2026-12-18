"""Read-only upright-pickup to flat-placement endpoint search, 2026-10-18.

Uses measured source cap and stage rays with explicit hypothetical object
dimensions. A numeric result is not a collision-cleared route or support proof.
Only native public pose prediction is used; this script cannot send motion.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','paired','stage','selection','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--axis-samples',type=int,default=64)
p.add_argument('--face',type=Path,help='Reviewed standing broad-face hypothesis with normal_robot')
p.add_argument('--goal-fractions',type=float,nargs='+',default=[.65],help='Interior fractions from stage centre toward each reviewed polygon vertex')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import vision,clearance
from validate_pose import plan_pose
arm=Arm(a.arm);paired=json.loads(a.paired.read_text());stage=json.loads(a.stage.read_text())
selection=json.loads(a.selection.read_text());obs=Path(stage['observation'])
face_normal=None if a.face is None else np.array(json.loads(a.face.read_text())['normal_robot'])
meta=json.loads((obs/'report.json').read_text());data=np.load(obs/'frame.npz')
h,w=data['rgb'].shape[:2];fx,fy,cx,cy=data['intrinsics']
uv=np.array(selection['stage_polygon_raw_norm'])*[w-1,h-1]
rays=np.c_[(uv[:,0]-cx)/fx,(uv[:,1]-cy)/fy,np.ones(len(uv))]
n=np.array(stage['camera_normal_from_registered_vertical']);off=stage['pooled_offset_median_m']
polygon=vision.to_robot(meta['camera'],rays*(off/(rays@n))[:,None])
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
t=np.array([1.,0.,0.]);t-=up*(t@up);t/=np.linalg.norm(t)
basis=np.array([t,np.cross(up,t)]).T
points=polygon@basis;hull=ConvexHull(points);boundary=points[hull.vertices]
edges=np.roll(boundary,-1,axis=0)-boundary
def margin(x):
    d=x@basis-boundary
    return float(np.min((edges[:,0]*d[:,1]-edges[:,1]*d[:,0])/np.linalg.norm(edges,axis=1)))
center=polygon.mean(axis=0)
if any(not 0<f<1 for f in a.goal_fractions):raise ValueError('Interior goal fractions required')
goals=[center]+[fraction*v+(1-fraction)*center for fraction in a.goal_fractions for v in polygon]
ratio=arm.gripper();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
offset=arm.profile['tool']['jaw_point_link6_m'][2]
fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
result=dict(motion_commanded=False,selection=selection,stage_polygon_robot_m=polygon.tolist(),
    candidates=[],attempted=0,limitations='Numerical hypotheses only; source silhouette clipped, body geometry and full carry route unverified.')
for si,c in enumerate(paired['candidates']):
    q=np.array(c['source_plan']['nominal_terminal_q']);arm.ik.update_configuration(q)
    pose=arm.ik.forward_kinematics();sr=pose.rotation().as_matrix()
    close_tilt=np.degrees(np.arcsin(np.clip(abs((sr@fixed@mount)[:,1]@up),0,1)))
    if close_tilt>20:continue
    class FrozenRPC:
        def __getattr__(self,name):
            if name==f'get_{arm.side}_ee_pose':return lambda:pose
            raise RuntimeError('No physical commands: '+name)
    arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
    for gi,cap_support in enumerate(goals):
        cap=cap_support+selection['cap_height_flat_hypothesis_m']*up
        for i in range(a.axis_samples):
            z=1-2*(i+.5)/a.axis_samples;t=i*np.pi*(3-np.sqrt(5))
            axis=np.array([np.sqrt(1-z*z)*np.cos(t),np.sqrt(1-z*z)*np.sin(t),z])
            goal=cap-offset*axis
            if np.any(goal<arm.wmin) or np.any(goal>arm.wmax):continue
            result['attempted']+=1
            plan=plan_pose(arm,goal,axis)
            if not plan['valid']:continue
            arm.ik.update_configuration(plan['nominal_terminal_q']);dr=arm.ik.forward_kinematics().rotation().as_matrix()
            long_axis=dr@sr.T@up
            tilt=abs(float(np.degrees(np.arcsin(np.clip(long_axis@up,-1,1)))))
            if tilt>15:continue
            face_tilt=None if face_normal is None else float(np.degrees(np.arccos(np.clip(abs(up@(dr@sr.T@face_normal)),-1,1))))
            if face_tilt is not None and face_tilt>15:continue
            actualcap=np.array(plan['residuals']['nominal_terminal']['flange_m'])+offset*axis
            bodycenter=actualcap-selection['cap_to_body_center_hypothesis_m']*long_axis
            row=dict(source_index=si,goal_index=gi,axis=axis.tolist(),plan=plan,
                body_axis_tilt_from_horizontal_deg=tilt,body_center_margin_m=margin(bodycenter),
                broad_face_tilt_from_horizontal_deg=face_tilt,
                cap_m=actualcap.tolist(),body_center_m=bodycenter.tolist(),source_closing_tilt_deg=float(close_tilt))
            result['candidates'].append(row)
    result['candidates'].sort(key=lambda r:(-r['body_center_margin_m'],r['body_axis_tilt_from_horizontal_deg']))
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(source_index=si,attempted=result['attempted'],valid_flat_candidates=len(result['candidates']),
        best=[{k:v for k,v in r.items() if k!='plan'} for r in result['candidates'][:2]])),flush=True)
print('Finished read-only endpoint search',flush=True)
