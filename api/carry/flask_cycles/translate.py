"""Preview/execute a measured horizontal carry with a conservative payload box.

Created 2026-10-13; experimental, not certified. A caller-reviewed source-image
box is ray-projected at the declared object height bounds on the measured table.
The resulting volume is attached to the measured pre-lift flange. This assumes
no grasp slip; fresh post-lift visual review is required. Native Cartesian guards,
tool path and articulated sweep remain mandatory. No saved joint target is sent.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import itertools
import numpy as np
from scipy.spatial import ConvexHull


def ray_points(box, size, intrinsics, rotation, origin, normal, offset, height):
    """Bound a reviewed silhouette through a declared height interval."""
    fx, fy, cx, cy = intrinsics
    u0,v0,u1,v1 = box
    if not (0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1 and 0 < height <= .2):
        raise ValueError('Invalid normalized box or height envelope')
    points=[]
    for u,v,h in itertools.product((u0,u1),(v0,v1),(0.,height)):
        ray=rotation @ np.array([(u*(size[0]-1)-cx)/fx,(v*(size[1]-1)-cy)/fy,1.])
        denominator=normal@ray
        if abs(denominator)<1e-6:raise ValueError('Ray parallel to support')
        distance=(h-offset-normal@origin)/denominator
        if distance<=0:raise ValueError('Support behind camera')
        points.append(origin+distance*ray)
    return np.array(points)


def audit_payload_cloud(vertices, cloud, rotations, origins, margin):
    """Evaluate every pose/cloud point, with sampling allowance before pruning."""
    from payload_visual_hull import conservative_cloud_gap
    vertices=np.asarray(vertices);cloud=np.asarray(cloud)
    rotations=np.asarray(rotations);origins=np.asarray(origins)
    if len(rotations)==0 or len(rotations)!=len(origins):
        raise ValueError('Matching nonempty payload rotations/origins required')
    hull=ConvexHull(vertices)
    lower,upper=vertices.min(axis=0),vertices.max(axis=0)
    world=np.array([vertices@r.T+o for r,o in zip(rotations,origins)])
    allowance=float(np.max(np.linalg.norm(np.diff(world,axis=0),axis=2),initial=0))
    required=float(margin)+allowance
    distances=[];near_payload=[];near_obstacle=[];bounds=[]
    for rotation,origin in zip(rotations,origins):
        local=(cloud-origin)@rotation
        bound=conservative_cloud_gap(local,hull,lower,upper,required)
        index=bound['closest_index'];gap=bound['minimum_lower_bound_m']
        if bound['closest_face_evaluated']:
            face=int(np.argmax(local[index]@hull.equations[:,:3].T+hull.equations[:,3]))
            witness=local[index]-gap*hull.equations[face,:3]
        else:
            witness=np.clip(local[index],lower,upper)
        # These are witnesses of a lower bound, not exact points on the payload.
        near_payload.append(witness@rotation.T+origin)
        near_obstacle.append(cloud[index])
        distances.append(gap);bounds.append(bound)
    return {'distances':np.asarray(distances),'closest_tool':np.asarray(near_payload),
        'closest_obstacles':np.asarray(near_obstacle),'world_vertices':world,
        'sampling_allowance_m':allowance,'required_margin_m':required,'bounds':bounds}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--lift-report',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--reviewed-scene',type=Path,
                   help='Exact-pixel attributed frozen-scene correction; tool and payload both audited')
    p.add_argument('--raw-box',type=float,nargs=4,required=True)
    p.add_argument('--object-height-bound-m',type=float,required=True)
    p.add_argument('--current-silhouette',type=Path,
                   help='Optional fresh reviewed current raw-image silhouette JSON; clips payload only')
    p.add_argument('--object-size-prior',type=Path,
                   help='Optional cited catalogue dimension prior; requires fresh current silhouette review')
    p.add_argument('--direction',type=float,nargs=3,required=True)
    p.add_argument('--distance-m',type=float,default=.05)
    p.add_argument('--preserve-tool-axis',action='store_true',
                   help='Use the measured current tool axis for both native planning and execution')
    p.add_argument('--tool-axis',type=float,nargs=3,
                   help='Reviewed pointing direction; compensate flange goal to preserve requested jaw displacement')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance,vision
    from validate_pose import plan_pose,audit_sweep,_pose,_animate
    from finish_grasp import capture,validate_review
    obs=json.loads(a.observation.read_text());lift=json.loads(a.lift_report.read_text())
    arm=Arm(obs['arm']);before=arm.state();q0=arm.q().copy()
    report={'before':before,'dispatch_attempted':False,'distance_requested_m':a.distance_m,
            'lift_report':str(a.lift_report.resolve()),
            'payload_assumptions':{'height_bound_m':a.object_height_bound_m,
              'height_status':f'operator approximately 30 mm; configured {a.object_height_bound_m*1000:g} mm height bound is a hypothesis',
              'raw_box':a.raw_box,'source_observation':str(a.observation),
              'rigid_no_slip_attachment':'hypothesis requiring caller visual review'}}
    try:
        if not .01 <= a.distance_m <= .06:raise ValueError('Trial displacement must be 10–60 mm')
        report['review']=validate_review(json.loads(a.reviewed_views.read_text()),q0,arm.name,time.time(),obs['camera'])
        if lift.get('error') or not lift.get('dispatch_attempted') or lift.get('measured_jaw_retreat',{}).get('vertical_m',0)<.03:
            raise RuntimeError('Completed lift of at least 30 mm required')
        if abs(before['gripper_ratio']-lift['after']['gripper_ratio'])>.01:
            raise RuntimeError('Gripper opening changed since reviewed lift')
        if before['gripper_ratio']<=arm.profile['gripper']['empty_closed_ratio']+.05:
            raise RuntimeError('Empty gripper candidate')
        basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
        camera_origin=basis[0];camera_rotation=(basis[1:]-basis[0]).T
        if not np.allclose(camera_rotation,obs['camera_to_robot_rotation'],atol=1e-6) or not np.allclose(camera_origin,obs['camera_origin_robot_m'],atol=1e-6):
            raise RuntimeError('Calibration changed; remeasure payload')
        data=np.load(a.observation.parent/'frame_1.npz')
        normal=camera_rotation@np.array(obs['table_camera']['normal'])
        offset=obs['table_camera']['offset_m']-normal@camera_origin
        up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
        if normal@up<0:normal,offset=-normal,-offset
        source=ray_points(a.raw_box,data['rgb'].shape[1::-1],data['intrinsics'],camera_rotation,camera_origin,normal,offset,a.object_height_bound_m)
        source_origin,source_rotation=_pose(arm,np.array(lift['before']['q_rad']))
        local=(source-source_origin)@source_rotation
        initial_vertices=local.copy()
        # Keep the ray/support volume, rather than an axis-aligned flange box
        # that invents payload below the table when the flange is tilted.
        vertices=local
        if a.current_silhouette:
            from payload_visual_hull import refine_reviewed
            from hub import registry
            current_origin,current_rotation=_pose(arm,q0)
            intrinsics_frame=vision.snapshot(obs['camera'])
            if not 0 <= intrinsics_frame.age_s < 2:
                raise RuntimeError('Fresh current camera intrinsics required')
            vertices,refinement=refine_reviewed(vertices,a.current_silhouette,
                camera=obs['camera'],arm_name=arm.name,q=q0,
                gripper_ratio=before['gripper_ratio'],
                camera_rotation=camera_rotation,camera_origin=camera_origin,
                tool_rotation=current_rotation,tool_origin=current_origin,
                source_intrinsics=data['intrinsics'],source_size=data['rgb'].shape[1::-1],
                live_intrinsics=[intrinsics_frame.fx,intrinsics_frame.fy,intrinsics_frame.cx,intrinsics_frame.cy],
                live_size=intrinsics_frame.rgb.shape[1::-1],now=time.time(),
                calibration_path=registry.ROOT/'registry/calibration'/f"{obs['camera']}.json")
            report['payload_refinement']=refinement
            (a.output/'payload-refinement.json').write_text(json.dumps(refinement,indent=2)+'\n')
        if a.object_size_prior:
            if not a.current_silhouette:
                raise ValueError('Catalogue size bound requires fresh current silhouette/contact review')
            from payload_visual_hull import bound_catalogue
            jaw_now=clearance.jaw_point(arm)
            jaw_local=(np.asarray(jaw_now['jaw_point_m'])-current_origin)@current_rotation
            span=np.linalg.norm(np.asarray(arm.profile['tool']['jaw_tip_link6_m'])-
                                np.asarray(arm.profile['tool']['jaw_point_link6_m']))
            half_aperture=clearance.FINGER_TRAVEL_M*before['gripper_ratio']
            vertices,size_bound=bound_catalogue(vertices,a.object_size_prior,jaw_local=jaw_local,
                jaw_tip_span_m=span,half_aperture_m=half_aperture,
                geometry_source='Runtime arm tool profile and native clearance.FINGER_TRAVEL_M aperture model')
            report['payload_size_bound']=size_bound
            (a.output/'payload-size-bound.json').write_text(json.dumps(size_bound,indent=2)+'\n')
        lower,upper=vertices.min(axis=0),vertices.max(axis=0)
        direction=np.asarray(a.direction,float);direction-=up*(direction@up)
        if np.linalg.norm(direction)<1e-6:raise ValueError('No horizontal direction')
        direction/=np.linalg.norm(direction)
        delta=direction*a.distance_m
        report['requested_delta_m']=delta.tolist()
        arm.ik.update_configuration(q0)
        goal=arm.ee()+delta
        if a.tool_axis is not None and a.preserve_tool_axis:
            raise ValueError('Choose explicit tool axis or preservation, not both')
        requested_axis=(np.asarray(a.tool_axis,float) if a.tool_axis is not None else
                        arm.tool_axis().copy() if a.preserve_tool_axis else None)
        report['orientation_policy']={'preserve_tool_axis':a.preserve_tool_axis,
            'runtime_tool_axis':requested_axis.tolist() if requested_axis is not None else None,
            'limitation':'Tool-axis constraint does not command independent axial roll; full payload poses remain audited'}
        if a.tool_axis is not None:
            from carry_jaw_plan import plan_jaw_carry
            goal,report['pose'],report['jaw_goal_compensation']=plan_jaw_carry(arm,delta,requested_axis)
            if not report['jaw_goal_compensation']['ok']:raise RuntimeError('Jaw-preserving carry prediction refused')
        else:report['pose']=plan_pose(arm,goal,requested_axis)
        if not report['pose']['valid']:raise RuntimeError('Carry pose refused')
        ignore=['culture_flask',obs['object'],'gripper_finger']
        scene=None
        if a.reviewed_scene:
            from reviewed_transfer_scene import load_reviewed_scene,audit_current_tool,payload_candidates
            scene=load_reviewed_scene(arm,obs['camera'],a.reviewed_scene,a.reviewed_views,a.hub_root,a.output)
            report['reviewed_scene']=scene['evidence']
            report['path'],report['sweep'],arrays=audit_current_tool(arm,report['pose'],scene,a.output)
            payload_candidates(scene,vertices,arrays['origins'][0],_pose(arm,arrays['q'][0])[1],
                               np.asarray(clearance.jaw_point(arm)['jaw_point_m']),a.output)
            # Evaluate payload as well even if tool refused, retaining complete diagnostics.
        else:
            report['path']=clearance.check_path(arm,[goal],camera=obs['camera'],final_ignore=ignore,allow_table_contact=True)
            if not report['path']['ok']:raise RuntimeError('Carry tool path refused; see predicted video')
            report['sweep']=audit_sweep(arm,report['pose'],obs['camera'],True,ignore,a.output)
            if not report['sweep']['ok']:raise RuntimeError('Carry articulated sweep refused; see predicted video')
            arrays=dict(np.load(report['sweep']['evidence']['arrays_path']))
        if a.current_silhouette:
            initial_hull=ConvexHull(initial_vertices)
            initial_cloud=(arrays['cloud']-arrays['origins'][0])@_pose(arm,arrays['q'][0])[1]
            initial_face_gap=np.max(initial_cloud@initial_hull.equations[:,:3].T+
                                    initial_hull.equations[:,3],axis=1)
            report['payload_refinement']['initial_interior_obstacle_indices']=np.flatnonzero(
                initial_face_gap<=0).tolist()
            report['payload_refinement']['cloud_arrays_path']=report['sweep']['evidence']['arrays_path']
            (a.output/'payload-refinement.json').write_text(json.dumps(report['payload_refinement'],indent=2)+'\n')
        site_rotations=np.array([_pose(arm,q)[1] for q in arrays['q']])
        margin=report['sweep']['margin_m']
        payload_audit=audit_payload_cloud(vertices,arrays['cloud'],site_rotations,arrays['origins'],margin)
        distances=payload_audit['distances']
        near_payload=payload_audit['closest_tool'];near_obstacle=payload_audit['closest_obstacles']
        world=payload_audit['world_vertices'];allowance=payload_audit['sampling_allowance_m']
        sample=int(np.argmin(distances))
        minimum_height=float(np.min(world@normal+offset))
        report['payload_sweep']={'ok':bool(min(distances)>=margin+allowance and minimum_height>=margin+allowance),
           'geometry':('source ray/support hull intersected with reviewed current silhouette and catalogue contact bound'
                       if a.object_size_prior else
                       'source ray/support hull intersected with reviewed current silhouette'
                       if a.current_silhouette else
                       'convex hull of source rays at measured support and declared height bound'),
           'distance':'conservative containing-AABB lower bound; face bound evaluated below margin plus actual sampling allowance; interior points zero',
           'minimum_clearance_m':float(min(distances)),'margin_m':margin,'sampling_allowance_m':allowance,
           'closest_point_status':'lower-bound witness; not exact Euclidean nearest pair',
           'broad_phase':{'cloud_points_excluded':0,'cloud_points_per_pose':len(arrays['cloud']),
               'pose_count':len(site_rotations),'required_margin_m':payload_audit['required_margin_m'],
               'total_face_evaluated_points':sum(b['aabb_candidate_count'] for b in payload_audit['bounds'])},
           'box_lower_local_m':lower.tolist(),'box_upper_local_m':upper.tolist(),
           'box_dimensions_m':(upper-lower).tolist(),'minimum_sample':sample,
           'lowest_payload_height_m':minimum_height,
           'source_height_is_hypothesis':True,'object_slip_not_modelled':True}
        payload_arrays={**arrays,'tool_local':vertices,'rotations':np.array(site_rotations),
           'distances':np.array(distances),'closest_tool':np.array(near_payload),'closest_obstacles':np.array(near_obstacle),
           'broad_phase_candidate_counts':np.array([b['aabb_candidate_count'] for b in payload_audit['bounds']]),
           'closest_cloud_indices':np.array([b['closest_index'] for b in payload_audit['bounds']])}
        np.savez_compressed(a.output/'payload-sweep.npz',**payload_arrays)
        report['payload_sweep']['arrays_path']=str((a.output/'payload-sweep.npz').resolve())
        if not report['path']['ok'] or not report['sweep']['ok']:
            raise RuntimeError('Corrected full articulated tool sweep still refused; tool and payload diagnostics saved')
        if not report['payload_sweep']['ok']:
            from hub import registry,identity
            prefix=a.output/'payload-refusal'
            _animate(payload_arrays,{'minimum_sample':sample},prefix)
            name=f'payload-refusal-{time.time_ns()}.gif'
            (registry.ROOT/'state/analysis'/identity.current_member()/name).write_bytes(prefix.with_suffix('.gif').read_bytes())
            report['payload_sweep']['animation_url']=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'
            raise RuntimeError('Carried flask envelope refused; exact predicted video published')
        report['jaw_before']=clearance.jaw_point(arm)
        if a.execute:
            if scene is not None:scene['revalidate']()
            if np.max(abs(arm.q()-q0))>.0015:raise RuntimeError('Arm changed during carry planning')
            report['dispatch_attempted']=True
            report['motion']=arm.move_to(goal,tool_axis=requested_axis,tolerance_m=.0015,passes=1)
            report['jaw_after']=clearance.jaw_point(arm)
            report['measured_jaw_delta_m']=(np.asarray(report['jaw_after']['jaw_point_m'])-report['jaw_before']['jaw_point_m']).tolist()
            report['object_displacement_status']='requires fresh object localization after placement; jaw travel is not object travel'
    except Exception as exc:
        report['error']=str(exc)
    finally:
        arm.ik.update_configuration(q0)
        report['after']=arm.state()
        time.sleep(.3)
        report['image_after']=capture(obs['camera'],a.output,'carry-after')
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:report.get(k) for k in ('error','dispatch_attempted','payload_sweep','measured_jaw_delta_m','after')}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
