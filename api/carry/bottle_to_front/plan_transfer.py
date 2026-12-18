"""Preview cap carry reachability from a measured or candidate grasp, 2026-10-19.

Uses the observed cap height over the measured destination support. Rigid upright
attachment and equal source/destination table height are explicit hypotheses.
Only Cartesian pose feasibility is checked; payload sweeps remain mandatory.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','target','support','grasp','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--lift',type=float,default=.12)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
arm=Arm(a.arm);source=json.loads(a.grasp.read_text());q=np.array(source['plan']['nominal_terminal_q'])
axis=np.array(source.get('tool_axis',source['plan']['tool_axis']))
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
arm._gain=lambda i,s:gains[i,s]
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
target=json.loads(a.target.read_text());cap=np.array(target['selections']['cap']['point_robot_m'])
support=json.loads(a.support.read_text());dest=np.array(support['selections']['support_surface']['point_robot_m'])
height=float((cap-dest)@up);offset=arm.profile['tool']['jaw_point_link6_m'][2]
goals=[('lift',cap+a.lift*up),('transfer',dest+(height+a.lift)*up),('place',dest+height*up)]
rows=[]
for phase,jaw in goals:
    arm.ik.update_configuration(q);pose=arm.ik.forward_kinematics()
    class Frozen:
        def __getattr__(self,name):
            if name==f'get_{arm.side}_ee_pose':return lambda:pose
            raise RuntimeError('Read-only preview')
    arm.rpc=Frozen();arm.q=lambda:q.copy()
    arm.gripper=lambda:float(source['plan']['opening_ratio'])
    plan=plan_pose(arm,jaw-offset*axis,axis)
    rows.append(dict(phase=phase,plan=plan,jaw_goal_m=jaw.tolist(),tool_axis=axis.tolist()))
    if not plan['valid']:break
    q=np.array(plan['nominal_terminal_q'])
r=dict(source_cap_height_m=height,lift_hypothesis_m=a.lift,phases=rows,
       pose_feasible=len(rows)==3 and all(x['plan']['valid'] for x in rows),motion_ready=False,
       limitations='No payload sweep; axis preservation does not prove full bottle orientation preservation')
a.output.write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps(dict(pose_feasible=r['pose_feasible'],height_m=height,phases=[dict(phase=x['phase'],valid=x['plan']['valid'],reasons=x['plan']['reasons']) for x in rows]),indent=2))
