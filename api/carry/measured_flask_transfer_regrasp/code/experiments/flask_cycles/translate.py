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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--lift-report',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--raw-box',type=float,nargs=4,required=True)
    p.add_argument('--object-height-bound-m',type=float,required=True)
    p.add_argument('--direction',type=float,nargs=3,required=True)
    p.add_argument('--distance-m',type=float,default=.05)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance,vision
    from validate_pose import plan_pose,audit_sweep,_pose,_animate
    from finish_grasp import capture,validate_review
    obs=json.loads(a.observation.read_text());lift=json.loads(a.lift_report.read_text())
    arm=Arm(obs['arm']);before=arm.state();q0=arm.q().copy()
    report={'before':before,'dispatch_attempted':False,'distance_requested_m':a.distance_m,
            'lift_report':str(a.lift_report.resolve()),
            'payload_assumptions':{'height_bound_m':a.object_height_bound_m,
              'height_status':'operator approximately 30 mm; conservative 40 mm hypothesis',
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
        lower,upper=local.min(axis=0),local.max(axis=0)
        # Keep the ray/support volume, rather than an axis-aligned flange box
        # that invents payload below the table when the flange is tilted.
        vertices=local
        hull=ConvexHull(vertices)
        direction=np.asarray(a.direction,float);direction-=up*(direction@up)
        if np.linalg.norm(direction)<1e-6:raise ValueError('No horizontal direction')
        direction/=np.linalg.norm(direction)
        delta=direction*a.distance_m
        report['requested_delta_m']=delta.tolist()
        arm.ik.update_configuration(q0)
        goal=arm.ee()+delta
        report['pose']=plan_pose(arm,goal)
        if not report['pose']['valid']:raise RuntimeError('Carry pose refused')
        ignore=['culture_flask',obs['object'],'gripper_finger']
        report['path']=clearance.check_path(arm,[goal],camera=obs['camera'],final_ignore=ignore,allow_table_contact=True)
        if not report['path']['ok']:raise RuntimeError('Carry tool path refused; see predicted video')
        report['sweep']=audit_sweep(arm,report['pose'],obs['camera'],True,ignore,a.output)
        if not report['sweep']['ok']:raise RuntimeError('Carry articulated sweep refused; see predicted video')
        arrays=dict(np.load(report['sweep']['evidence']['arrays_path']))
        distances=[];near_payload=[];near_obstacle=[];site_rotations=[]
        # Max signed face distance is a conservative LOWER bound on separation.
        # Interior cloud points therefore have zero gap (not distance to skin).
        for q,origin in zip(arrays['q'],arrays['origins']):
            _,rotation=_pose(arm,q);site_rotations.append(rotation)
            cloud_local=(arrays['cloud']-origin)@rotation
            faces=cloud_local@hull.equations[:,:3].T+hull.equations[:,3]
            face_indices=np.argmax(faces,axis=1)
            gap=np.maximum(0,np.max(faces,axis=1))
            # The hull is contained in this AABB, so distance to the AABB is
            # another valid lower bound. Taking their maximum is conservative
            # and avoids arbitrarily small face bounds near acute hull corners.
            box_gap=np.linalg.norm(cloud_local-np.clip(cloud_local,lower,upper),axis=1)
            gap=np.maximum(gap,box_gap)
            idx=int(np.argmin(gap));distances.append(float(gap[idx]))
            closest=cloud_local[idx]-gap[idx]*hull.equations[face_indices[idx],:3]
            near_obstacle.append(arrays['cloud'][idx]);near_payload.append(closest@rotation.T+origin)
        sample=int(np.argmin(distances));margin=report['sweep']['margin_m']
        world=np.array([vertices@r.T+o for r,o in zip(site_rotations,arrays['origins'])])
        allowance=float(np.max(np.linalg.norm(np.diff(world,axis=0),axis=2),initial=0))
        minimum_height=float(np.min(world@normal+offset))
        report['payload_sweep']={'ok':min(distances)>=margin+allowance and minimum_height>=margin+allowance,
           'geometry':'convex hull of source rays at measured support and declared height bound',
           'distance':'max of signed face and containing-AABB distances; conservative lower bound; interior points zero',
           'minimum_clearance_m':min(distances),'margin_m':margin,'sampling_allowance_m':allowance,
           'box_lower_local_m':lower.tolist(),'box_upper_local_m':upper.tolist(),
           'box_dimensions_m':(upper-lower).tolist(),'minimum_sample':sample,
           'lowest_payload_height_m':minimum_height,
           'source_height_is_hypothesis':True,'object_slip_not_modelled':True}
        payload_arrays={**arrays,'tool_local':vertices,'rotations':np.array(site_rotations),
           'distances':np.array(distances),'closest_tool':np.array(near_payload),'closest_obstacles':np.array(near_obstacle)}
        np.savez_compressed(a.output/'payload-sweep.npz',**payload_arrays)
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
            if np.max(abs(arm.q()-q0))>.0015:raise RuntimeError('Arm changed during carry planning')
            report['dispatch_attempted']=True
            report['motion']=arm.move_to(goal,tolerance_m=.0015,passes=1)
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
