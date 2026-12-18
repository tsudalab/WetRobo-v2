"""Search public Cartesian cap-grasp poses and modeled closing directions.

Created 2026-10-19. Uses current measured target/arm and runtime geometry.
Candidate standoffs and cap-center correction are explicit hypotheses.
No motion; fresh collision audits and finger review are required before grasp.

2026-11-10 reuse audit: find_api found this candidate search,
review_body_vertical and plan_vertical_translation. Extend this search with
reviewed held-body direction and native level-closing endpoints; call the hub
solver rather than copying IK. Endpoint feasibility is not a swept path.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

from types import SimpleNamespace

def plan_grasp(*, hub_root, target, output, arm, solver='legacy',
               from_home_hypothesis=False, lifts=(.06,.03,0.), yaws=(0.,),
               destination_support=None, attachment=None, target_current_jaw=False,
               jaw_shift=(0.,0.,0.), tilts=(0,20,40,60), horizontal_axis=None,
               reachable_hover_fallback=False, toward_candidate=None,
               toward_table_target=None, horizontal_step=0., tool_axis=None,
               body_axis_review=None, body_axis_sign=1., level_config=None):
    """Run the read-only stage and return its durable measured report."""
    a=SimpleNamespace(**locals())
    for key in ('hub_root','target','output','destination_support','attachment','toward_candidate','toward_table_target'):
        value=getattr(a,key)
        if value is not None:setattr(a,key,Path(value))
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm,SITE_IN_LINK6
    from validate_pose import plan_reviewed_approach as plan_pose,_pose
    arm=Arm(a.arm)
    q=arm.q();opening=arm.gripper();pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
    measured_q=q.copy()
    if a.from_home_hypothesis:
        driven=arm.profile['driven_joints']
        q[driven]=np.asarray(arm.profile['home_q_rad'])[driven]
        arm.ik.init(q)
        pose=arm.ik.forward_kinematics()
    origin=np.array(pose.translation());current_axis=np.array(arm.tool_axis())
    if a.from_home_hypothesis:
        current_axis=np.asarray(pose.rotation().as_matrix())@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T[:,2]
    gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    class Frozen:
        def __getattr__(self,name):
            if name==f'get_{arm.side}_ee_pose':return lambda:pose
            raise RuntimeError('Read-only planning')
    arm.rpc=Frozen();arm.q=lambda:q.copy();arm.gripper=lambda:opening;arm._gain=lambda i,s:gains[i,s]
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=arm.profile['tool']['jaw_point_link6_m'][2]
    data=json.loads(a.target.read_text());cap=np.array(data['selections']['cap']['point_robot_m'])
    if a.target_current_jaw:cap=origin+offset*current_axis
    cap+=np.array(a.jaw_shift)
    if a.toward_candidate or a.toward_table_target:
        if a.toward_candidate:
            dest=json.loads(a.toward_candidate.read_text())
            dest_jaw=np.array(dest['plan']['goal'])+offset*np.array(dest['tool_axis'])
        else:
            dest=json.loads(a.toward_table_target.read_text())
            dest_jaw=np.array(dest['base_robot_m'])
        direction=dest_jaw-cap;direction-=up*(direction@up)
        if not 0<a.horizontal_step<=.10:raise ValueError('Reviewed supported segment must be in (0,100] mm')
        cap+=a.horizontal_step*direction/np.linalg.norm(direction)
    body_up_local=None
    if a.attachment:
        attached=json.loads((a.attachment/'report.json').read_text())
        _,source_rotation=_pose(arm,np.array(attached['after']['q_rad']))
        body_up_local=source_rotation.T@up
    if a.body_axis_review is not None:
        review=json.loads(Path(a.body_axis_review).read_text())
        observation=json.loads((Path(review['source'])/'report.json').read_text())
        _,source_rotation=_pose(arm,np.asarray(observation['after']['q_rad']))
        body_up_local=source_rotation.T @ (a.body_axis_sign*np.asarray(review['axis_robot_hypothesis']))
        body_up_local/=np.linalg.norm(body_up_local)
    level_options=None
    if a.level_config is not None:
        from hub.pointing import level_closing_settings,solve_position_axis
        level_options=level_closing_settings(arm,json.loads(Path(a.level_config).read_text()))
    if a.destination_support:
        support=json.loads(a.destination_support.read_text())
        destination=np.array(support['selections']['support_surface']['point_robot_m'])
        cap=destination+((cap-destination)@up)*up
    rows=[];rejected=[]
    orientations = [(None, None)] if a.tool_axis is not None else [(y,t) for y in a.yaws for t in a.tilts]
    for yaw,tilt in orientations:
        if a.tool_axis is not None:
            requested_axis = np.asarray(a.tool_axis, float)
            if requested_axis.shape != (3,) or not np.isfinite(requested_axis).all() or np.linalg.norm(requested_axis) == 0:
                raise ValueError('Explicit tool_axis must be a finite nonzero 3D direction')
            requested_axis = requested_axis/np.linalg.norm(requested_axis)
        else:
            reference=current_axis if a.horizontal_axis is None else np.asarray(a.horizontal_axis,float)
            horizontal=reference-up*(reference@up);horizontal/=np.linalg.norm(horizontal)
            horizontal=Rotation.from_rotvec(up*np.radians(yaw)).apply(horizontal)
            requested_axis=np.cos(np.radians(tilt))*horizontal-np.sin(np.radians(tilt))*up
        for lift in a.lifts:
            axis=requested_axis.copy()
            jaw=cap+lift*up;goal=jaw-offset*axis
            if level_options is None:
                plan=plan_pose(arm,goal,axis,solver=a.solver)
            else:
                endpoint=solve_position_axis(arm,q,jaw,axis,level_closing=level_options)
                plan=dict(endpoint,goal=endpoint['flange_m'],
                          nominal_terminal_q=endpoint['q'],opening_ratio=opening,
                          endpoint_only=True)
            fallback=None
            if a.reachable_hover_fallback and not plan['valid'] and lift>=.04:
                nearby_origin,nearby_rotation=_pose(arm,np.array(plan['nominal_terminal_q']))
                nearby_axis=nearby_rotation@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T[:,2]
                angle=float(np.degrees(np.arccos(np.clip(nearby_axis@axis,-1,1))))
                if np.linalg.norm(nearby_origin-goal)<=.02 and angle<=20:
                    retry=plan_pose(arm,nearby_origin,nearby_axis,solver=a.solver)
                    if retry['valid']:
                        fallback=dict(original_goal=goal.tolist(),original_axis=axis.tolist(),
                            original_reasons=plan['reasons'],position_shift_m=float(np.linalg.norm(nearby_origin-goal)),axis_shift_deg=angle,
                            criterion='Nearby empty hover hypothesis only; fresh native path and actual-image review required')
                        goal=nearby_origin;axis=nearby_axis;plan=retry;jaw=goal+offset*axis
            _,rot=_pose(arm,np.array(plan['nominal_terminal_q']))
            mounted=rot@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T@Rotation.from_euler('z',arm.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
            elevation=float(np.degrees(np.arcsin(abs(mounted[:,1]@up))))
            row=dict(yaw_deg=yaw,tilt_deg=tilt,lift_m=lift,closing_elevation_deg=elevation,jaw_goal_m=jaw.tolist(),tool_axis=axis.tolist(),delta_m=(goal-origin).tolist(),plan=plan)
            if fallback is not None:row['reachable_hover_fallback']=fallback
            if body_up_local is not None:row['upright_error_deg']=float(np.degrees(np.arccos(np.clip((rot@body_up_local)@up,-1,1))))
            (rows if plan['valid'] else rejected).append(row)
    rows.sort(key=lambda row:row.get('upright_error_deg',row['closing_elevation_deg']))
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(target=str(a.target),start_q=q.tolist(),measured_q=measured_q.tolist(),from_home_hypothesis=a.from_home_hypothesis,candidates=rows,rejected=rejected,motion_commanded=False,
                body_axis_review=None if a.body_axis_review is None else str(a.body_axis_review),
                body_axis_sign=a.body_axis_sign,level_options=level_options)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    for i,row in enumerate(rows): (a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','target','output'): p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--solver',choices=['legacy','position_axis'],default='legacy')
    p.add_argument('--from-home-hypothesis',action='store_true',help='Read-only preview from runtime home; does not move')
    p.add_argument('--lifts',type=float,nargs='+',default=[.06,.03,0.])
    p.add_argument('--yaws',type=float,nargs='+',default=[0.])
    p.add_argument('--destination-support',type=Path,help='Preview same observed cap height over this measured destination support')
    p.add_argument('--attachment',type=Path,help='Supported source observation for rigid-body upright preview')
    p.add_argument('--body-axis-review',type=Path,help='Existing review_body_vertical receipt for the actually held body')
    p.add_argument('--body-axis-sign',type=float,choices=[-1.,1.],default=1.,help='Reviewed sign selecting base-to-cap direction; default upward hemisphere')
    p.add_argument('--level-config',type=Path,help='Use existing native level solver for read-only endpoint ranking; still plan a full path before execution')
    p.add_argument('--target-current-jaw',action='store_true')
    p.add_argument('--jaw-shift',type=float,nargs=3,default=[0.,0.,0.],help='Explicit measured-frame jaw correction hypothesis in metres')
    p.add_argument('--tilts',type=float,nargs='+',default=[0,20,40,60])
    p.add_argument('--horizontal-axis',type=float,nargs=3,
                   help='Measured object-axis heading hypothesis, projected into runtime horizontal plane')
    p.add_argument('--reachable-hover-fallback',action='store_true',
                   help='For >=40mm hover only, replan a nearby reachable FK pose within20mm/20deg; never dispatch failed IK')
    p.add_argument('--toward-candidate',type=Path)
    p.add_argument('--toward-table-target',type=Path)
    p.add_argument('--horizontal-step',type=float,default=0.)
    p.add_argument('--tool-axis', type=float, nargs=3,
                   help='Explicit current aligned direction; bypass tilt/yaw search for final approach')
    result=plan_grasp(**vars(p.parse_args()))
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    main()
