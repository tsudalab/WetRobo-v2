"""Preview measured-bottle upright candidates and a conservative visual hull.

First trial 2026-10-22. Two reviewed camera rays estimate neck/base direction;
this is an uncertain axis hypothesis, never an upright certificate. The actual
whole-object silhouette and height bounds constrain the carry envelope. No motion.
"""
import argparse,json,sys,itertools
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','support','neck','base','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--raw-box',type=float,nargs=4,required=True)
p.add_argument('--height-range',type=float,nargs=2,required=True)
p.add_argument('--angles',type=float,nargs='+',default=[20,35,50,70,90])
p.add_argument('--rises',type=float,nargs='+',default=[.06,.09,.12])
p.add_argument('--forward',type=float,nargs='+',default=[0,.04])
p.add_argument('--axis-reference',type=Path,help='Reuse measured source-local body axis for later moves')
p.add_argument('--source-envelope',type=Path,help='Reuse a reviewed multi-view hull in the same source frame')
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm,SITE_IN_LINK6,MAX_SEGMENT_RAD,DEADBAND_RAD
from hub import vision
from validate_pose import plan_pose,_pose,nominal_commands
arm=Arm(a.arm);q=arm.q();aperture=arm.gripper();source=json.loads((a.source/'report.json').read_text())
up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
sp,sr=_pose(arm,np.asarray(source['after']['q_rad']))
if a.axis_reference:
    local=np.asarray(json.loads(a.axis_reference.read_text())['axis_local'])
else:
    neck=json.loads(a.neck.read_text());base=json.loads(a.base.read_text())
    # Coarse direction only: <=10mm ray residual is an explicit task tolerance.
    if max(neck['ray_distance_m']+base['ray_distance_m'])>.01:raise ValueError('Axis ray mismatch exceeds10mm')
    body=np.asarray(neck['point_robot_m'])-base['point_robot_m'];body/=np.linalg.norm(body)
    local=sr.T@body
op,rot0=_pose(arm,q);body_now=rot0@local
turn_axis=np.cross(body_now,up);turn_axis/=np.linalg.norm(turn_axis)
needed=np.degrees(np.arccos(np.clip(body_now@up,-1,1)))
frame=np.load(a.source/'frame.npz');fx,fy,cx,cy=frame['intrinsics'];h,w=frame['rgb'].shape[:2]
b=vision.to_robot(source['camera'],np.vstack([np.zeros(3),np.eye(3)]));co=b[0];cr=(b[1:]-co).T
support=json.loads(a.support.read_text());table=np.asarray(support['selections']['support_surface']['point_robot_m']);level=table@up
vertices=[]
u0,v0,u1,v1=a.raw_box
for u,v,height in itertools.product((u0,u1),(v0,v1),a.height_range):
    ray=cr@np.array([(u*(w-1)-cx)/fx,(v*(h-1)-cy)/fy,1.])
    scale=(level+height-co@up)/(ray@up)
    vertices.append(co+scale*ray)
vertices=np.asarray(vertices);vlocal=(vertices-sp)@sr
if a.source_envelope:
    envelope=json.loads(a.source_envelope.read_text())
    if Path(envelope['source_observation']).resolve()!=a.source.resolve():
        raise RuntimeError('Envelope belongs to another attachment')
    vlocal=np.asarray(envelope['vertices_flange_local_m'])
pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')();axis=np.array(arm.tool_axis());jaw=op+arm.profile['tool']['jaw_point_link6_m'][2]*axis
offset=arm.profile['tool']['jaw_point_link6_m'][2]
gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
class Frozen:
    def __getattr__(self,name):
        if name==f'get_{arm.side}_ee_pose':return lambda:pose
        raise RuntimeError('Read-only preview')
arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:aperture;arm._gain=lambda i,s:gains[i,s]
forward=table-jaw;forward-=up*(forward@up);forward/=np.linalg.norm(forward)
rows=[];rejected=[]
for angle,rise,distance in itertools.product(a.angles,a.rises,a.forward):
    target_axis=Rotation.from_rotvec(turn_axis*np.radians(min(angle,needed))).apply(axis)
    goal=jaw+rise*up+distance*forward-offset*target_axis
    if not .01<=np.linalg.norm(goal-op)<=.12:continue
    plan=plan_pose(arm,goal,target_axis,solver='position_axis')
    if not plan['valid']:
        rejected.append({'angle':angle,'rise':rise,'forward':distance,'reasons':plan['reasons']});continue
    qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
    poses=[_pose(arm,x) for x in qs]
    axes=np.asarray([r@local for _,r in poses])
    heights=np.asarray([(vlocal@r.T+o)@up-level for o,r in poses])
    error=float(np.degrees(np.arccos(np.clip(axes[-1]@up,-1,1))))
    row={'tool_axis':target_axis.tolist(),'delta_m':(goal-op).tolist(),'plan':plan,
         'body_upright_error_hypothesis_deg':error,'axis_step_requested_deg':angle,
         'minimum_hull_height_m':float(heights.min()),'terminal_hull_height_m':float(heights[-1].min()),
         'rise_m':rise,'forward_m':distance}
    (rows if heights.min()>=.008 else rejected).append(row)
rows.sort(key=lambda x:(x['body_upright_error_hypothesis_deg'],-x['terminal_hull_height_m']))
a.output.mkdir(parents=True,exist_ok=False)
report={'axis_local':local.tolist(),'source_observation':str(a.source),'axis_now_robot':body_now.tolist(),
        'axis_upright_error_hypothesis_deg':float(needed),'current_q':q.tolist(),
        'hypotheses':'Manual multi-view centres, <=10mm ray residual, rigid attachment, supplied whole-object height bounds. Verify actual body after move.',
        'candidates':rows,'rejected':rejected}
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
(a.output/'envelope.json').write_text(json.dumps({'source_observation':str(a.source),'vertices_flange_local_m':vlocal.tolist(),
    'raw_box':a.raw_box,'height_range_hypothesis_m':a.height_range,'padding_required_m':.005},indent=2)+'\n')
for i,row in enumerate(rows):(a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
print(json.dumps({'current_error_deg':needed,'candidates':[{k:v for k,v in dict(index=i,**r).items() if k!='plan'} for i,r in enumerate(rows)],'rejected_count':len(rejected)},indent=2))
