"""Plan image-bound cap engagement from two reviewed fingertip triangulations.

Experimental 2026-10-22. Ray disagreement up to an explicitly selected bound
supports only a coarse approach hypothesis; actual opposing pads must be reviewed
after motion. Never changes calibration or commands a robot.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','views','near','far','measurement','support','output'):
    p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--ray-tolerance-m',type=float,default=.005)
p.add_argument('--radius-m',type=float,default=.015)
p.add_argument('--hover-m',type=float,default=0.)
p.add_argument('--review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
arm=Arm(a.arm);views=json.loads((a.views/'report.json').read_text())
if max(abs(arm.q()-np.array(views['after']['q_rad'])))>.0015 or arm.gripper()<.9:
    raise RuntimeError('Reviewed open pose changed')
if not 0<a.ray_tolerance_m<=.01:raise ValueError('Coarse ray review limited to10mm')
tips=[]
for path in (a.near,a.far):
    row=json.loads(path.read_text())
    if time.time()-row['created_s']>300:raise RuntimeError('Refresh reviewed tip points')
    if max(row['ray_distance_m'])>a.ray_tolerance_m or row['condition_number']>100:
        raise RuntimeError('Ray correspondence exceeds explicit coarse review')
    tips.append(row['point_robot_m'])
tips=np.array(tips);up=np.asarray(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
axis=np.array(arm.tool_axis());ee=arm.ee();tool=arm.profile['tool']
actual_jaw=tips.mean(axis=0)+(tool['jaw_point_link6_m'][2]-tool['jaw_tip_link6_m'][2])*axis
meas=json.loads(a.measurement.read_text())
if time.time()-meas['frame_s']>300:raise RuntimeError('Refresh cap surface')
cap=np.asarray(meas['selections']['cap_upper']['point_robot_m'])-a.radius_m*up
delta=cap+a.hover_m*up-actual_jaw
if not .01<=np.linalg.norm(delta)<=.08:raise RuntimeError('Approach displacement outside10..80mm')
support=json.loads(a.support.read_text())
point=np.array(support.get('support_point_m',support.get('point_robot_m',[])))
if point.shape!=(3,):
    point=np.array(support['selections']['support_surface']['point_robot_m'])
tip_heights=(tips+delta-point)@up
if min(tip_heights)<.005:raise RuntimeError('Hypothesized tip clearance below5mm')
plan=plan_pose(arm,ee+delta,axis,solver='position_axis')
report=dict(plan=plan,tool_axis=axis.tolist(),review=a.review,motion_commanded=False,
    source_views=str(a.views),tip_reports=[str(a.near),str(a.far)],
    ray_tolerance_m=a.ray_tolerance_m,actual_jaw_hypothesis_m=actual_jaw.tolist(),
    target_cap_center_hypothesis_m=cap.tolist(),delta_m=delta.tolist(),
    final_tip_clearance_hypothesis_m=tip_heights.tolist(),radius_hypothesis_m=a.radius_m,
    limitation='Coarse manual image correspondence, not grasp proof or metric certification')
a.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
