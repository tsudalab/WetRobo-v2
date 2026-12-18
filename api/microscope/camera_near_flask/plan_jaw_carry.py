"""Read-only cap-up jaw transport candidates toward measured support, 2026-10-18.

Distances/rises are run hypotheses; public pose and full payload clearance must
pass separately. Uses runtime jaw offset, vertical and actual attachment pose.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source','cap-reference','destination','axis-reference','output'):
 p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--distances',type=float,nargs='+',default=[.06,.09,.12])
p.add_argument('--rises',type=float,nargs='+',default=[.035,.06,.08])
p.add_argument('--axis-samples',type=int,default=0,help='Additional read-only pointing hypotheses on unit sphere')
p.add_argument('--body-inward',action='store_true',help='Rank cap-away/body-toward-support tilt before translational progress')
p.add_argument('--continue-rotation-from',type=Path,help='Previous observed pose: rank further rotation in the measured direction, not body/support surrogate')
p.add_argument('--image-bottom-reference',type=Path,help='Rank actual cap-to-bottom image direction toward reviewed fixture anchor')
p.add_argument('--bottom-away-reference',type=Path,help='Rank bottom farther from camera for every explicit uncertain depth hypothesis')
p.add_argument('--preserve-rotation-deg',type=float,help='Maximum full flange rotation relative to current operator-reviewed pose throughout nominal path')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import plan_pose,_pose,nominal_commands
from scipy.spatial.transform import Rotation
arm=Arm(a.arm);q=arm.q();ratio=arm.gripper();axis=np.array(arm.tool_axis());up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
offset=np.array(arm.profile['tool']['jaw_point_link6_m']);assert np.linalg.norm(offset[:2])<1e-9
source=json.loads((a.source/'report.json').read_text());cap=json.loads(a.cap_reference.read_text())
sr=_pose(arm,np.array(source['after']['q_rad']))[1];local=sr.T@np.array(cap['cap_axis_source_robot']);local/=np.linalg.norm(local)
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();origin=np.array(pose.translation());jaw=origin+offset[2]*axis
dest=json.loads(a.destination.read_text());target=np.array(dest['selections']['support_surface']['point_robot_m'])
direction=target-jaw;direction-=up*(direction@up);direction/=np.linalg.norm(direction)
targetaxis=np.array(json.loads(a.axis_reference.read_text())['tool_axis']);targetaxis/=np.linalg.norm(targetaxis)
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class FrozenRPC:
 def __getattr__(self,name):
  if name==f'get_{arm.side}_ee_pose':return lambda:pose
  raise RuntimeError('No physical commands')
arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
rows=[]; rejected=[]
if a.bottom_away_reference:
 depthref=json.loads(a.bottom_away_reference.read_text());away=np.array(depthref['camera_away_robot']);bodylocal=np.array(depthref['bottom_axes_source_robot'])@sr
 before_depth=(bodylocal@_pose(arm,q)[1].T)@away
if a.image_bottom_reference:
 imref=json.loads(a.image_bottom_reference.read_text());camrot=np.array(imref['camera_rotation_robot']);camt=np.array(imref['camera_translation_robot']);fx,fy,cx,cy=imref['intrinsics'];imageh=imref['image_height']
 refobs=json.loads((Path(imref['observation'])/'report.json').read_text());rp,rr=_pose(arm,np.array(refobs['after']['q_rad']))
 local_cap=rr.T@(np.array(imref['cap_robot_hypothesis'])-rp);local_bottom=rr.T@(np.array(imref['bottom_robot_hypothesis'])-rp)
 image_desired=np.array(imref['destination_upright'])-imref['cap_upright'];image_desired/=np.linalg.norm(image_desired)
 def project(p):
  c=(p-camt)@camrot
  return np.array([imageh-1-(c[1]/c[2]*fy+cy),c[0]/c[2]*fx+cx])
axes=[((1-f)*axis+f*targetaxis,f) for f in (0,.2,.4,.6,.8,1)]
current_rotation=_pose(arm,q)[1]
if a.continue_rotation_from:
 previous=json.loads(a.continue_rotation_from.read_text())
 previous_rotation=_pose(arm,np.array(previous['after']['q_rad']))[1]
 rv=Rotation.from_matrix(current_rotation@previous_rotation.T).as_rotvec()
 if np.linalg.norm(rv)<np.radians(2):raise ValueError('Measured previous rotation too small')
 continue_axis=rv/np.linalg.norm(rv)
 axes=[(Rotation.from_rotvec(continue_axis*np.radians(deg)).apply(axis),None) for deg in (8,15,25,35,45)]
for i in range(a.axis_samples):
 z=1-2*(i+.5)/a.axis_samples;theta=i*np.pi*(3-np.sqrt(5))
 axes.append((np.array([np.sqrt(1-z*z)*np.cos(theta),np.sqrt(1-z*z)*np.sin(theta),z]),None))
for distance in a.distances:
 for rise in a.rises:
  jd=distance*direction+rise*up
  for candidate,fraction in axes:
   candidate=candidate/np.linalg.norm(candidate)
   delta=jd+offset[2]*(axis-candidate)
   if not .01<=np.linalg.norm(delta)<=.12:continue
   plan=plan_pose(arm,origin+delta,candidate)
   if not plan['valid']:
    rejected.append(dict(axis_fraction=fraction,delta_m=delta.tolist(),tool_axis=candidate.tolist(),reasons=plan['reasons'],predicted_q=plan.get('predicted_q')))
    continue
   qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
   maximum_rotation=None
   if a.preserve_rotation_deg is not None:
    maximum_rotation=max(float(np.degrees(Rotation.from_matrix(_pose(arm,v)[1]@current_rotation.T).magnitude())) for v in qs)
    if maximum_rotation>a.preserve_rotation_deg:continue
   cap_axes=np.array([_pose(arm,v)[1]@local for v in qs])
   elevation=np.degrees(np.arcsin(np.clip(cap_axes@up,-1,1))).tolist()
   if min(elevation)<cap['minimum_elevation_deg']:
    rejected.append(dict(axis_fraction=fraction,delta_m=delta.tolist(),tool_axis=candidate.tolist(),reasons=['cap_elevation'],cap_minimum_elevation_deg=min(elevation)))
    continue
   row=dict(delta_m=delta.tolist(),tool_axis=candidate.tolist(),jaw_delta_m=jd.tolist(),plan=plan,cap_minimum_elevation_deg=min(elevation),cap_terminal_elevation_deg=elevation[-1],cap_terminal_robot=cap_axes[-1].tolist(),body_inward_projection=float(-cap_axes[-1]@direction),inward_distance_m=distance,rise_m=rise,axis_fraction=fraction)
   if maximum_rotation is not None:row['maximum_rotation_from_review_deg']=maximum_rotation
   if a.bottom_away_reference:
    allbody=np.array([bodylocal@_pose(arm,v)[1].T for v in qs])
    if np.min(np.degrees(np.arcsin(np.clip(-allbody@up,-1,1)))) < cap['minimum_elevation_deg']:continue
    depths=allbody[-1]@away;progress=depths-before_depth
    if min(progress)<.15:continue
    row.update(bottom_away_before=before_depth.tolist(),bottom_away_after=depths.tolist(),minimum_away_progress=float(min(progress)),minimum_bottom_away=float(min(depths)))
   if a.image_bottom_reference:
    ep,er=_pose(arm,qs[-1]);cp=project(ep+er@local_cap);bp=project(ep+er@local_bottom);d=bp-cp;d/=np.linalg.norm(d)
    row.update(predicted_cap_upright=cp.tolist(),predicted_bottom_upright=bp.tolist(),image_bottom_error_deg=float(np.degrees(np.arccos(np.clip(d@image_desired,-1,1)))))
   if a.continue_rotation_from:
    achieved=Rotation.from_matrix(_pose(arm,qs[-1])[1]@current_rotation.T).as_rotvec()
    signed=float(achieved@continue_axis)
    row.update(continued_rotation_deg=float(np.degrees(signed)),off_direction_rotation_deg=float(np.degrees(np.linalg.norm(achieved-signed*continue_axis))))
    if signed<np.radians(5):continue
   rows.append(row)
if a.bottom_away_reference:rows.sort(key=lambda r:(-r['minimum_bottom_away']+np.linalg.norm(r['jaw_delta_m'])*2,np.linalg.norm(r['delta_m'])))
elif a.image_bottom_reference:rows.sort(key=lambda r:(r['image_bottom_error_deg']+np.linalg.norm(r['jaw_delta_m'])*100,np.linalg.norm(r['delta_m'])))
elif a.continue_rotation_from:rows.sort(key=lambda r:(r['off_direction_rotation_deg']+abs(r['continued_rotation_deg']-20),np.linalg.norm(r['jaw_delta_m'])))
elif a.body_inward:rows.sort(key=lambda r:(-r['body_inward_projection'],abs(r['rise_m']-.025),np.linalg.norm(r['delta_m'])))
else:rows.sort(key=lambda r:(abs(r['cap_terminal_elevation_deg']-15)*.001-r['inward_distance_m'],abs(r['rise_m']-.06)))
current_cap=_pose(arm,q)[1]@local
a.output.write_text(json.dumps(dict(current_q=q.tolist(),target=target.tolist(),direction=direction.tolist(),current_cap_robot=current_cap.tolist(),current_body_inward_projection=float(-current_cap@direction),hypotheses='Rigid cap/body axis is approximate; operator visual direction overrides this surrogate. Verify actual bottom-face visibility in real images.',candidates=rows,rejected=rejected),indent=2)+'\n')
print(json.dumps([dict(index=i,**{k:v for k,v in row.items() if k!='plan'}) for i,row in enumerate(rows[:24])],indent=2))
