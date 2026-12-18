"""Predict empty-tool withdrawal along its horizontal reverse, 2026-10-19.

Read-only public-IK prediction. Caller must review actual clear space and run
fresh native and articulated collision checks before any public motion.
Distances, drops and pointing angles are bounded hypotheses supplied at run time.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--distances',type=float,nargs='+',required=True)
p.add_argument('--drops',type=float,nargs='+',required=True)
p.add_argument('--turns',type=float,nargs='+',required=True)
p.add_argument('--azimuths',type=float,nargs='+',default=[0.])
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();opening=arm.gripper()
axis=np.array(arm.tool_axis());up=np.array(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
direction=-axis+up*(axis@up);direction/=np.linalg.norm(direction)
turn_axis=np.cross(axis,up);turn_axis/=np.linalg.norm(turn_axis)
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation())
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only predictor: '+name)
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:opening;arm._gain=lambda i,s:gains[i,s]
rows=[];rejected=[]
for azimuth in a.azimuths:
    lateral_direction=Rotation.from_rotvec(up*np.radians(azimuth)).apply(direction)
    for distance in a.distances:
        for drop in a.drops:
            delta=distance*lateral_direction-drop*up
            for turn in a.turns:
                target_axis=Rotation.from_rotvec(turn_axis*np.radians(turn)).apply(axis)
                plan=plan_pose(arm,origin+delta,target_axis)
                reasons=list(plan['reasons'])
                bounds=None
                if plan['valid']:
                    commands,_,_=nominal_commands(q,plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
                    positions=[]
                    for sample in commands:
                        arm.ik.update_configuration(sample)
                        positions.append(np.array(arm.ik.forward_kinematics().translation()))
                    positions=np.array(positions)
                    bounds=dict(minimum=positions.min(axis=0).tolist(),maximum=positions.max(axis=0).tolist())
                    if np.any(positions<arm.wmin) or np.any(positions>arm.wmax):reasons.append('intermediate_workspace')
                if reasons:
                    rejected.append(dict(distance=distance,drop=drop,turn=turn,azimuth=azimuth,reasons=reasons,bounds=bounds));continue
                jaw_delta=delta+arm.profile['tool']['jaw_point_link6_m'][2]*(target_axis-axis)
                rows.append(dict(delta_m=delta.tolist(),tool_axis=target_axis.tolist(),distance_m=distance,
                    drop_m=drop,turn_deg=turn,azimuth_deg=azimuth,jaw_vertical_change_hypothesis_m=float(jaw_delta@up),
                    jaw_withdrawal_hypothesis_m=float(jaw_delta@direction),plan=plan))
rows.sort(key=lambda r:(abs(r['turn_deg']),r['drop_m'], -r['distance_m']))
result=dict(start_q=q.tolist(),origin_m=origin.tolist(),opening_ratio=opening,
    horizontal_withdrawal=direction.tolist(),candidates=rows,rejected=rejected,motion_commanded=False)
a.output.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps([{k:r[k] for k in ('delta_m','tool_axis','distance_m','drop_m','turn_deg','jaw_vertical_change_hypothesis_m')} for r in rows],indent=2))
