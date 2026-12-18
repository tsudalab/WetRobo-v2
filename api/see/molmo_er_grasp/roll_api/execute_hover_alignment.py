"""Replan a tool-axis hover adjustment from measured pose, checked 2026-10-12.

Uses only public move_to with one Cartesian pass. Checks hub straight path plus
the exact nominal articulated tool sweep. Keeps the current jaw point as goal,
recomputes the flange offset, and retains native torque/tracking guards. This is
empty-hand hover alignment only: no descent or gripper close is performed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET
import numpy as np


def validate_stationary_views(views, arm_name, camera, q, opening, now):
    """Bind actual image evidence to both stationary states; no hardware reads."""
    if views.get('kind')!='stationary_multicamera_RGB_review' or views.get('stationary') is not True:
        raise ValueError('Stationary multicamera image review required')
    for name in ('before','after'):
        state=views[name]; saved=np.asarray(state['q_rad'],float)
        ratio=float(state['gripper_ratio'])
        if state.get('arm')!=arm_name or saved.shape!=(6,) or not np.isfinite(saved).all():
            raise ValueError('Reviewed state arm/shape mismatch')
        if not np.isfinite(ratio) or np.max(abs(saved-q))>.0015 or abs(ratio-opening)>.002:
            raise ValueError('Reviewed pose/aperture changed')
    frames=[f for f in views['frames'] if f.get('camera')==camera and f.get('raw') and f.get('image')]
    if not frames:raise ValueError('Requested camera image evidence missing')
    frame=max(frames,key=lambda f:float(f['frame_unix_s']))
    if not 0<=now-float(frame['frame_unix_s'])<300:raise ValueError('Reviewed image aged out')
    return frame


def corrected_current_sweep(source, review, tool, origins, rotations, margin_m, distance_fn):
    """Exact reviewed cloud, regenerated current geometry; no hardware reads.

    Checked offline 2026-10-12. Saved NPZ geometry is never used for clearance.
    Source JSON is bound to its original metadata; pixels/hash bind the cloud.
    """
    from scipy.spatial.transform import Rotation
    sweep=source['sweep']; path=Path(sweep['evidence']['arrays_path'])
    meta=json.loads(Path(sweep['evidence']['metadata_path']).read_text())
    if meta['plan']!=source['pose'] or meta['result']!=sweep:
        raise ValueError('Source plan/sweep metadata mismatch')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=review['arrays_sha256']:
        raise ValueError('Reviewed arrays changed')
    if review['classification']!='visually_reviewed_phantom_or_robot_self_depth':
        raise ValueError('Explicit self-depth classification required')
    with np.load(path,allow_pickle=False) as data:
        cloud=data['cloud'].copy(); transform=data['transform']; intrinsics=data['intrinsics']
        cam=(cloud-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
    if not np.isfinite(cam).all() or np.any(cam[:,2]<=0):raise ValueError('Invalid saved camera points')
    uv=cam[:,:2]/cam[:,2,None]*intrinsics[:2]+intrinsics[2:]
    pixels=np.asarray(review['raw_pixels'],float)
    if pixels.ndim!=2 or pixels.shape[1]!=2 or not len(pixels) or not np.isfinite(pixels).all():
        raise ValueError('Explicit finite reviewed pixels required')
    removed=[]
    for pixel in pixels:
        indices=np.flatnonzero(np.linalg.norm(uv-pixel,axis=1)<.01)
        if len(indices)!=1 or int(indices[0]) in removed:raise ValueError('Reviewed pixels not unique')
        removed.append(int(indices[0]))
    keep=np.ones(len(cloud),bool);keep[removed]=False
    if not keep.any():raise ValueError('Review removed every obstacle')
    distances,_,_=distance_fn(tool,origins,rotations,cloud[keep])
    radius=float(np.linalg.norm(tool,axis=1).max())
    angles=Rotation.from_matrix(np.einsum('nji,njk->nik',rotations[:-1],rotations[1:])).magnitude() if len(origins)>1 else np.array([])
    allowance=float(np.max(np.linalg.norm(np.diff(origins,axis=0),axis=1)+radius*angles,initial=0))
    required=float(margin_m+allowance)
    return {'ok':bool(distances.min()>=required),'minimum_clearance_m':float(distances.min()),
            'required_clearance_m':required,'margin_m':margin_m,'sampling_allowance_m':allowance,
            'removed_point_count':len(removed),'removed_indices':removed,'removed_raw_pixels':uv[removed].tolist(),
            'removed_robot_points_m':cloud[removed].tolist(),'source_arrays_sha256':review['arrays_sha256'],
            'geometry_source':'regenerated current public plan and runtime tool_model (1 mm rounded vertices)',
            'sample_count':len(origins),'tool_vertices':len(tool)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--direction-report',type=Path,required=True)
    p.add_argument('--axis',type=float,nargs=3,required=True)
    p.add_argument('--source-audit',type=Path,default=Path(__file__).resolve().parents[1]/'run09_alignment/joint6_limit_audit.json')
    p.add_argument('--arm',default='arm1');p.add_argument('--camera',default='side')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--include-gripper-fingers',action='store_true',
                   help='Recognize the separately labelled robot fingers in fresh hub self-depth exclusion')
    p.add_argument('--reviewed-sweep',type=Path,
                   help='Explicit hash/pixel-bound self-depth review of this exact saved articulated pose plan')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from hub import clearance,identity,motion
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep,nominal_commands,sweep_distances,_pose
    from scipy.spatial.transform import Rotation
    from rank_closing_alignment import alignment
    arm=Arm(a.arm)
    report={'kind':'measured_hover_pointing_alignment','motion_requested':False,'before':arm.state()}
    try:
        if a.execute and not identity.load_token(a.arm):raise RuntimeError('Lease required')
        views=json.loads(a.reviewed_views.read_text())
        start=arm.q().copy()
        opening=arm.gripper()
        frame=validate_stationary_views(views,a.arm,a.camera,start,opening,time.time())
        if opening<.45:raise RuntimeError('Expected reviewed open empty jaws')
        axis=np.array(a.axis,float);axis/=np.linalg.norm(axis)
        mounted,origin=clearance.link6_pose(arm)
        offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
        if np.linalg.norm(offset[:2])>1e-8:raise RuntimeError('This planner needs axial jaw offset')
        jaw=origin+mounted@offset;goal=jaw-axis*offset[2]
        up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
        desired=np.array(json.loads(a.direction_report.read_text())['desired_closing_direction_robot'])
        report.update(jaw_goal_m=jaw.tolist(),tool_axis=axis.tolist(),flange_goal_m=goal.tolist(),
                      before_alignment=alignment(mounted[:,1],desired,up),
                      direction_source=str(a.direction_report),reviewed_views=str(a.reviewed_views))
        plan=report['pose']=plan_pose(arm,goal,axis)
        if not plan['valid']:raise RuntimeError('Public pose plan invalid: '+str(plan['reasons']))
        source=json.loads(a.source_audit.read_text())
        urdf_path=Path(source['driver_urdf']['path'])
        if source['arm_side']!=arm.side or hashlib.sha256(urdf_path.read_bytes()).hexdigest()!=source['driver_urdf']['sha256']:
            raise RuntimeError('Runtime URDF provenance changed; repeat source audit')
        root=ET.parse(urdf_path).getroot()
        urdf=np.array([[float(root.find(f"joint[@name='joint{i}']/limit").get(k)) for k in ('lower','upper')] for i in range(1,7)])
        model=np.asarray(arm.ik.model.jnt_range[arm.ik.dof_ids])
        bounds=np.column_stack([np.maximum(urdf[:,0],model[:,0]),np.minimum(urdf[:,1],model[:,1])])
        # Native nominal component-clipped interpolation remains inside endpoint bounds.
        qpoints=np.array([plan['start_q'],plan['predicted_q'],plan['nominal_terminal_q']])
        margins=np.minimum(qpoints.min(axis=0)-bounds[:,0],bounds[:,1]-qpoints.max(axis=0))
        report['joint_bounds_audit']={'intersection_rad':bounds.tolist(),'minimum_margin_rad':margins.tolist(),'source':str(a.source_audit)}
        if np.any(margins<0):raise RuntimeError('Planned pose exceeds conservative runtime joint bounds')
        self_labels=['gripper_finger'] if a.include_gripper_fingers else []
        report['self_depth_labels']=self_labels
        if a.reviewed_sweep is None:
            report['path']=clearance.check_path(arm,[goal],camera=a.camera,ignore=self_labels)
            # Retain both diagnostics even when the fixed-orientation proxy refuses.
            report['sweep']=audit_sweep(arm,plan,a.camera,False,self_labels,a.output)
            if not report['path']['ok']:raise RuntimeError('Hub path refused before motion')
            if not report['sweep']['ok']:raise RuntimeError('Articulated sweep refused before motion')
            if not 0<=time.time()-report['sweep']['frame_unix_s']<15:raise RuntimeError('Sweep scene aged out')
        else:
            from hub import vision
            review=json.loads(a.reviewed_sweep.read_text())
            report['review_source_path']=str(a.reviewed_sweep.resolve())
            report['explicit_pixel_review']=review
            original=json.loads(Path(review['source_report']).read_text())
            old=original['sweep'];old_plan=original['pose']
            if original['before']['arm']!=a.arm or old_plan['arm']!=a.arm:
                raise RuntimeError('Original review belongs to another arm')
            if original.get('path',{}).get('ok') is not True:
                raise RuntimeError('Original hub path must pass before reviewing the additional articulated audit')
            if original.get('motion_requested') is not False or old['camera']!=a.camera:
                raise RuntimeError('Review must be of this camera and an undispatched plan')
            if old['reasons']!=['tool_obstacle_clearance']:
                raise RuntimeError('Only geometric self-depth classification can be reviewed')
            if not 0<=time.time()-old['frame_unix_s']<=300:
                raise RuntimeError('Frozen reviewed depth aged out')
            if old_plan['tool_profile']!=arm.profile['tool'] or not old_plan['valid']:
                raise RuntimeError('Tool model or original pose plan invalid')
            for key in ('start_q','predicted_q','nominal_terminal_q'):
                if np.max(abs(np.array(plan[key])-old_plan[key]))>.001:
                    raise RuntimeError('Reviewed public pose plan changed: '+key)
            if np.linalg.norm(np.array(plan['goal'])-old_plan['goal'])>1e-6 or np.linalg.norm(np.array(plan['tool_axis'])-old_plan['tool_axis'])>1e-6:
                raise RuntimeError('Reviewed Cartesian goal changed')
            if abs(arm.gripper()-old['opening_ratio'])>.002:
                raise RuntimeError('Reviewed aperture changed')
            basis=vision.to_robot(a.camera,np.vstack([np.zeros(3),np.eye(3)]))
            data=np.load(old['evidence']['arrays_path'],allow_pickle=False)
            if not np.allclose(basis[0],data['transform'][:3,3],atol=1e-6,rtol=0) or not np.allclose((basis[1:]-basis[0]).T,data['transform'][:3,:3],atol=1e-6,rtol=0):
                raise RuntimeError('Registered camera transform changed')
            q,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],motion.MAX_SEGMENT_RAD,motion.DEADBAND_RAD)
            fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
            mount=Rotation.from_euler('z',arm.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
            try:
                poses=[_pose(arm,row) for row in q]
            finally:
                arm.ik.update_configuration(start)
            origins=np.asarray([p[0] for p in poses]);rotations=np.asarray([p[1]@fixed@mount for p in poses])
            if np.any(origins<arm.wmin) or np.any(origins>arm.wmax):raise RuntimeError('Regenerated sweep leaves workspace')
            report['reviewed_sweep']=corrected_current_sweep(original,review,clearance.tool_model(plan['opening_ratio']),
                origins,rotations,clearance.DEFAULT_MARGIN_M,sweep_distances)
            report['original_path']=original['path']
            report['original_sweep']=old
            report['explicit_context_exception']='Original hub path passed; only reviewed robot-self pixels excluded from additional full articulated sweep. Native guards unchanged.'
            if not report['reviewed_sweep']['ok']:raise RuntimeError('Unreviewed obstacle still blocks full sweep')
            if not 0<=time.time()-frame['frame_unix_s']<30:raise RuntimeError('Fresh visual review needed before dispatch')
        if np.max(abs(arm.q()-start))>.0015:raise RuntimeError('Arm changed during planning')
        if abs(arm.gripper()-plan['opening_ratio'])>.002:raise RuntimeError('Aperture changed during planning')
        if a.execute:
            report['motion_requested']=True
            report['motion']=arm.move_to(goal,tool_axis=axis,tolerance_m=.0015,passes=1)
        mounted,origin=clearance.link6_pose(arm)
        report['after_alignment']=alignment(mounted[:,1],desired,up)
        report['jaw_drift_m']=float(np.linalg.norm(origin+mounted@offset-jaw))
    except BaseException as exc:
        report.update(error=str(exc),error_type=type(exc).__name__)
        if hasattr(exc,'report'):report['refusal_report']=exc.report
    finally:
        report['after']=arm.state()
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:v for k,v in report.items() if k not in ('sweep','path','pose')}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
