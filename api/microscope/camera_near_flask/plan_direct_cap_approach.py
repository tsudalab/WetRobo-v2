"""Plan an empty approach on the measured current-jaw to cap line, 2026-10-19.

Standoffs stay on the operator-selected approach side. Pointing changes are
explicit candidate hypotheses. No motion; fresh geometry and contact review
remain required. Actual articulated sweeps need not be Cartesian straight lines.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','target','paired','output'):p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--standoffs',type=float,nargs='+',default=[.04,.06,.08])
p.add_argument('--axis-fractions',type=float,nargs='+',default=[1.])
p.add_argument('--target-key',default='cap',help='Reviewed cap or authorized body target')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();opening=arm.gripper();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation());axis=np.array(arm.tool_axis());offset=arm.profile['tool']['jaw_point_link6_m'][2]
cap=np.array(json.loads(a.target.read_text())['selections'][a.target_key]['point_robot_m']);jaw=origin+offset*axis
back=jaw-cap
back=back/np.linalg.norm(back) if np.linalg.norm(back)>1e-9 else -axis
limits=arm.joint_ranges();driven=arm.profile['driven_joints']
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('Read-only planning')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:opening;arm._gain=lambda i,s:gains[i,s]
rows=[];rejected=[]
sources=json.loads(a.paired.read_text())['candidates']
for source_index,fraction in [(i,f) for i in range(len(sources)) for f in a.axis_fractions]:
 source=sources[source_index]
 target_axis=(1-fraction)*axis+fraction*np.array(source['axis']);target_axis/=np.linalg.norm(target_axis)
 for distance in a.standoffs:
  target_jaw=cap+distance*back;goal=target_jaw-offset*target_axis
  plan=plan_pose(arm,goal,target_axis);reasons=plan['reasons'].copy()
  terminal=np.array(plan['nominal_terminal_q']);margin=float(np.min(np.minimum(terminal-limits[:,0],limits[:,1]-terminal)[driven]))
  if margin<.025:reasons.append('endpoint_near_joint_bound')
  if not reasons:
   commands,_,_=nominal_commands(q,plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
   points=[]
   for sample in commands:
    arm.ik.update_configuration(sample);points.append(np.array(arm.ik.forward_kinematics().translation()))
   if np.any(np.array(points)<arm.wmin) or np.any(np.array(points)>arm.wmax):reasons.append('intermediate_workspace')
  if reasons:rejected.append(dict(source_index=source_index,axis_fraction=fraction,standoff_m=distance,reasons=reasons));continue
  rows.append(dict(source_index=source_index,axis_fraction=fraction,standoff_m=distance,delta_m=(goal-origin).tolist(),tool_axis=target_axis.tolist(),jaw_goal_m=target_jaw.tolist(),endpoint_joint_margin_rad=margin,plan=plan))
a.output.mkdir(parents=True,exist_ok=False)
report=dict(before_q=q.tolist(),target_key=a.target_key,target_m=cap.tolist(),jaw_start_m=jaw.tolist(),approach_back=back.tolist(),candidates=rows,rejected=rejected,motion_commanded=False)
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
for i,row in enumerate(rows):(a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
print(json.dumps([{k:v for k,v in row.items() if k!='plan'} for row in rows],indent=2))
