"""Read-only paired grasp/stack reach hypotheses, first reviewed 2026-10-17.

Select fresh source-bottom and destination-top body centres as raw normalized
pixels. Intersect their rays with separately measured support hypotheses, then
translate the cap goal by the body-centre displacement. This assumes unchanged
flask attitude; estimate actual attitude change from both predicted tool frames.
No lease, motion, calibration edits, collision waiver, or support certification.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import numpy as np


def attitude_evidence(rotations, source_rotation, source_normal, *,
                      target_normal=None, max_plane_tilt_deg=10.):
    """Separate preservation from an explicitly requested attitude change.

    Reuse audit2026-10-28: find_api returned this paired-transfer preview and
    level_destination. The fitter already accepts a changed target normal;
    its caller incorrectly tested preservation of the source normal instead.
    Preserve full-path deviations as evidence. With an explicit target, test
    the final attitude against that target; intermediate angles describe the
    transition, not support or clearance. No physical execution occurs here.
    """
    source = np.asarray(source_normal, float)
    source = source/np.linalg.norm(source)
    target = source if target_normal is None else np.asarray(target_normal, float)
    target = target/np.linalg.norm(target)
    normals = np.asarray(rotations) @ np.asarray(source_rotation).T @ source
    source_errors = np.degrees(np.arccos(np.clip(normals @ source, -1., 1.)))
    target_errors = np.degrees(np.arccos(np.clip(normals @ target, -1., 1.)))
    preserving = target_normal is None
    criterion = float(max(source_errors) if preserving else target_errors[-1])
    return dict(sampled_max_plane_tilt_deg=float(max(source_errors)),
        sampled_source_deviation_deg=source_errors.tolist(),
        sampled_target_error_deg=target_errors.tolist(),
        terminal_target_error_deg=float(target_errors[-1]),
        attitude_criterion='preserve_source_along_path' if preserving else 'reach_target_at_endpoint',
        plane_tilt_candidate=criterion <= max_plane_tilt_deg,
        intermediate_clearance_verified=False)


def preview_transfer(arm, source_plan, jaw_waypoints, *, tool_axis,
                     max_plane_tilt_deg=10., solver='position_axis',
                     optimize_pointing=False, max_jaw_error_m=.005,
                     source_normal=None, target_normal=None, max_nfev=45):
    """Preview successive public plans from a grasp hypothesis, never actuate.

    Added 2026-10-24 after a cap slipped during fixed-axis carrying. The initial
    supported object's normal is hypothesized to be runtime up. Sampled nominal
    rotation is not actual attachment, collision clearance or support evidence.
    """
    from validate_pose import plan_pose, _pose, nominal_commands
    from hub import motion
    if not np.isfinite(max_plane_tilt_deg) or not 0 < max_plane_tilt_deg <= 90:
        raise ValueError('Finite plane tilt criterion in (0,90] required')
    if not np.isfinite(max_jaw_error_m) or max_jaw_error_m <= 0:
        raise ValueError('Positive jaw error criterion required')
    if not source_plan.get('valid'):
        raise ValueError('Valid source hypothesis required')
    waypoints = np.asarray(jaw_waypoints, float)
    axis = np.asarray(tool_axis, float)
    if waypoints.ndim != 2 or waypoints.shape[1] != 3 or not len(waypoints) or not np.isfinite(waypoints).all():
        raise ValueError('Finite jaw waypoints required')
    if axis.shape != (3,) or not np.isfinite(axis).all() or np.linalg.norm(axis) < 1e-8:
        raise ValueError('Finite nonzero tool axis required')
    axis = axis / np.linalg.norm(axis)
    measured_q = np.asarray(arm.q(), float).copy()
    q = np.asarray(source_plan['nominal_terminal_q'], float).copy()
    if q.shape != (6,) or not np.isfinite(q).all():
        raise ValueError('Finite source joint hypothesis required')
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up = up / np.linalg.norm(up)
    normal = up if source_normal is None else np.asarray(source_normal, float)
    if normal.shape != (3,) or not np.isfinite(normal).all() or np.linalg.norm(normal) < 1e-8:
        raise ValueError('Finite nonzero source normal required')
    normal = normal / np.linalg.norm(normal)
    desired_normal = normal if target_normal is None else np.asarray(target_normal, float)
    if desired_normal.shape != (3,) or not np.isfinite(desired_normal).all() or np.linalg.norm(desired_normal) < 1e-8:
        raise ValueError('Finite nonzero target normal required')
    desired_normal = desired_normal / np.linalg.norm(desired_normal)
    offset = np.asarray(arm.profile['tool']['jaw_point_link6_m'], float)
    if np.linalg.norm(offset[:2]) > 1e-9:
        raise ValueError('Axial jaw offset adapter required')
    gains = {(i, s): arm._gain(i, s) for i in range(3) for s in (True, False)}
    opening = float(arm.gripper())
    class FrozenRPC:
        def __getattr__(self, name):
            if name == f'get_{arm.side}_ee_pose':
                def pose():
                    arm.ik.update_configuration(q)
                    return arm.ik.forward_kinematics()
                return pose
            raise RuntimeError('Read-only transfer preview refuses RPC '+name)
    frozen = SimpleNamespace(name=arm.name, side=arm.side, profile=arm.profile,
        ik=arm.ik, wmin=arm.wmin, wmax=arm.wmax, rpc=FrozenRPC(),
        joint_ranges=arm.joint_ranges, _fk_pose=arm._fk_pose,
        q=lambda: q.copy(), gripper=lambda: opening,
        _gain=lambda i, s: gains[i, s])
    stages = []
    try:
        _, initial_rotation = _pose(frozen, q)
        for jaw in waypoints:
            fitted = None
            if optimize_pointing:
                from level_destination import plan_level_destination
                fitted = plan_level_destination(frozen, source_rotation=initial_rotation,
                    body_goal=jaw, initial_axis=axis, source_normal=normal,
                    target_normal=desired_normal, solver=solver, max_nfev=max_nfev)
                plan = fitted['plan']
                axis = np.asarray(fitted['axis'])
            else:
                plan = plan_pose(frozen, jaw-offset[2]*axis, axis, solver=solver)
            row = dict(jaw_goal_hypothesis_m=jaw.tolist(), plan=plan, tool_axis=axis.tolist())
            if fitted is not None:
                row['pointing_fit'] = {k:v for k,v in fitted.items() if k != 'plan'}
                row['jaw_goal_candidate'] = fitted['body_error_m'] <= max_jaw_error_m
            else:
                row['jaw_goal_candidate'] = True
            stages.append(row)
            if not plan['valid'] or not row['jaw_goal_candidate']:
                break
            commands, _, _ = nominal_commands(plan['start_q'], plan['predicted_q'],
                plan['duration_s_per_segment'], motion.MAX_SEGMENT_RAD, motion.DEADBAND_RAD)
            rotations = []
            for command in commands:
                _, rotation = _pose(frozen, command)
                rotations.append(rotation)
            row.update(attitude_evidence(rotations, initial_rotation, normal,
                target_normal=None if target_normal is None else desired_normal,
                max_plane_tilt_deg=max_plane_tilt_deg))
            q = np.asarray(plan['nominal_terminal_q'], float).copy()
        return dict(motion_commanded=False, measured_start_q=measured_q.tolist(),
            source_plan=source_plan, stages=stages, max_plane_tilt_deg=max_plane_tilt_deg,
            optimize_pointing=optimize_pointing, max_jaw_error_m=max_jaw_error_m,
            source_normal=normal.tolist(), source_normal_is_hypothesis=True,
            source_normal_input='runtime_up_assumption' if source_normal is None else 'caller_supplied',
            target_normal=desired_normal.tolist(),
            reachable=len(stages)==len(waypoints) and all(r['plan']['valid'] and r['jaw_goal_candidate'] for r in stages),
            plane_tilt_candidate=len(stages)==len(waypoints) and all(r.get('plane_tilt_candidate', False) for r in stages),
            limitation='Hypothetical source, initially level attached object, nominal feedback. No motion authority, collision audit, support proof or measured timing.')
    finally:
        arm.ik.update_configuration(measured_q)


def preview_current_transfer(arm, waypoint_deltas, *, max_pose_change_rad=.0015,
                             max_plane_tilt_deg=10., optimize_pointing=False,
                             max_jaw_error_m=.005, source_normal=None, target_normal=None, max_nfev=45):
    """Seed the existing read-only preview from measured current jaw geometry."""
    deltas = np.asarray(waypoint_deltas, float)
    if (deltas.ndim != 2 or deltas.shape[1] != 3 or not len(deltas)
            or not np.isfinite(deltas).all()):
        raise ValueError('Finite nonempty Nx3 current-jaw offsets required')
    if not np.isfinite(max_pose_change_rad) or max_pose_change_rad <= 0:
        raise ValueError('Finite positive pose threshold required')
    before = arm.state()
    q = np.asarray(before['q_rad'], float)
    axis = np.asarray(arm.tool_axis(), float)
    source = dict(valid=True, nominal_terminal_q=q.tolist())
    jaw = np.asarray(before['ee_xyz_m'])+arm.profile['tool']['jaw_point_link6_m'][2]*axis
    result = preview_transfer(arm, source, jaw+deltas, tool_axis=axis,
        max_plane_tilt_deg=max_plane_tilt_deg, optimize_pointing=optimize_pointing,
        max_jaw_error_m=max_jaw_error_m, source_normal=source_normal,
        target_normal=target_normal, max_nfev=max_nfev)
    after = arm.state()
    unchanged = bool(np.max(abs(np.asarray(after['q_rad'])-q)) <= max_pose_change_rad)
    result.update(before=before, after=after, current_jaw_model_m=jaw.tolist(),
        waypoint_deltas_m=deltas.tolist(), pose_unchanged=unchanged,
        max_pose_change_rad=max_pose_change_rad,
        attachment_basis='Current visual attachment must be reviewed separately; no stored grasp pose replay')
    if not unchanged:
        result.update(reachable=False, plane_tilt_candidate=False)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--source',type=Path)
    p.add_argument('--destination',type=Path)
    p.add_argument('--source-centre',nargs=2,type=float)
    p.add_argument('--destination-centre',nargs=2,type=float)
    p.add_argument('--grasp-candidates',type=Path,help='Preview existing source candidates through jaw waypoint hypotheses')
    p.add_argument('--current',action='store_true',help='Start at the measured current held pose, not a historical grasp candidate')
    p.add_argument('--waypoint-deltas',type=Path,help='Robot-frame jaw offsets from the current measured model jaw')
    p.add_argument('--waypoints',type=Path,help='JSON list of robot-frame jaw waypoint hypotheses')
    p.add_argument('--max-plane-tilt-deg',type=float,default=10.)
    p.add_argument('--max-pose-change-rad',type=float,default=.0015)
    p.add_argument('--optimize-pointing',action='store_true',help='Import existing level-destination fit at each waypoint')
    p.add_argument('--max-jaw-error-m',type=float,default=.005)
    p.add_argument('--max-nfev',type=int,default=45)
    p.add_argument('--source-normal',type=float,nargs=3)
    p.add_argument('--target-normal',type=float,nargs=3,
                   help='Explicit destination attitude; omit to preserve source attitude')
    p.add_argument('--candidate-indices',type=int,nargs='+')
    p.add_argument('--samples',type=int,default=256)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import vision
    from validate_pose import plan_pose
    if a.current:
        if not a.waypoint_deltas or a.grasp_candidates or a.waypoints or any(v is not None for v in (a.source,a.destination,a.source_centre,a.destination_centre)):
            p.error('--current requires waypoint-deltas and excludes other source/waypoint modes')
        result=preview_current_transfer(Arm(a.arm),json.loads(a.waypoint_deltas.read_text()),
            max_pose_change_rad=a.max_pose_change_rad,
            max_plane_tilt_deg=a.max_plane_tilt_deg,optimize_pointing=a.optimize_pointing,
            max_jaw_error_m=a.max_jaw_error_m,source_normal=a.source_normal,
            target_normal=a.target_normal,max_nfev=a.max_nfev)
        with a.output.open('x') as handle:handle.write(json.dumps(result,indent=2)+'\n')
        print(json.dumps(dict(reachable=result['reachable'],plane_tilt_candidate=result['plane_tilt_candidate'],
            pose_unchanged=result['pose_unchanged'],stages=[dict(valid=s['plan']['valid'],
            reasons=s['plan']['reasons'],axis=s['tool_axis'],jaw_error=s.get('pointing_fit',{}).get('body_error_m'),
            tilt_deg=s.get('sampled_max_plane_tilt_deg')) for s in result['stages']]),indent=2))
        return
    if a.grasp_candidates:
        if not a.waypoints:
            p.error('--waypoints required with --grasp-candidates')
        if any(v is not None for v in (a.source,a.destination,a.source_centre,a.destination_centre)):
            p.error('Choose source-candidate preview or legacy paired ray search')
        arm=Arm(a.arm)
        candidates=json.loads(a.grasp_candidates.read_text())['candidates']
        waypoints=json.loads(a.waypoints.read_text())
        rows=[]
        for index,candidate in enumerate(candidates):
            if a.candidate_indices is not None and index not in a.candidate_indices:
                continue
            if candidate.get('lift_m') != 0:
                continue
            result=preview_transfer(arm,candidate['plan'],waypoints,
                tool_axis=candidate['tool_axis'],max_plane_tilt_deg=a.max_plane_tilt_deg,
                optimize_pointing=a.optimize_pointing, max_jaw_error_m=a.max_jaw_error_m,
                source_normal=a.source_normal, target_normal=a.target_normal, max_nfev=a.max_nfev)
            rows.append(dict(index=index,grasp=candidate,transfer=result))
        report=dict(created_s=time.time(),source=str(a.grasp_candidates),
            waypoints=str(a.waypoints),motion_commanded=False,candidates=rows)
        with a.output.open('x') as handle:
            handle.write(json.dumps(report,indent=2)+'\n')
        print(json.dumps([dict(index=r['index'],reachable=r['transfer']['reachable'],
            plane_tilt_candidate=r['transfer']['plane_tilt_candidate'],
            stages=[dict(valid=s['plan']['valid'],reasons=s['plan']['reasons'],
                tilt_deg=s.get('sampled_max_plane_tilt_deg')) for s in r['transfer']['stages']]) for r in rows],indent=2))
        return
    if any(v is None for v in (a.source,a.destination,a.source_centre,a.destination_centre)):
        p.error('Legacy paired search requires source/destination and both centres')
    source=json.loads(a.source.read_text());destination=json.loads(a.destination.read_text())
    def intersect(report,uv,offset):
        obs=Path(report['observation']);data=np.load(obs/'frame.npz')
        fx,fy,cx,cy=data['intrinsics'];h,w=data['rgb'].shape[:2]
        ray=np.array([(uv[0]*(w-1)-cx)/fx,(uv[1]*(h-1)-cy)/fy,1.])
        normal=np.array(report['camera_normal_from_registered_vertical'])
        point=ray*(offset/(normal@ray))
        camera=json.loads((obs/'report.json').read_text())['camera']
        return vision.to_robot(camera,point[None])[0]
    sbody=intersect(source,a.source_centre,source['pooled_offset_median_m'])
    dheight=destination['selections']['body_front_hypothesis']['body_height_m']
    dbody=intersect(destination,a.destination_centre,destination['pooled_offset_median_m']+dheight)
    scap=np.array(source['selections']['body_front_hypothesis']['point_robot_m'])
    dcap=scap+dbody-sbody
    arm=Arm(a.arm);q=arm.q().copy();state=arm.state()
    pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
    ratio=arm.gripper();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    class FrozenRPC:
        def __getattr__(self,name):
            if name==f'get_{arm.side}_ee_pose':return lambda:pose
            raise RuntimeError('Read-only adapter refuses '+name)
    arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=arm.profile['tool']['jaw_point_link6_m'];assert np.linalg.norm(offset[:2])<1e-9
    candidates=[]
    for i in range(a.samples):
        z=1-2*(i+.5)/a.samples;t=i*np.pi*(3-np.sqrt(5))
        axis=np.array([np.sqrt(1-z*z)*np.cos(t),np.sqrt(1-z*z)*np.sin(t),z])
        goals=[point-axis*offset[2] for point in (scap,dcap)]
        if np.any(goals[0]<arm.wmin) or np.any(goals[0]>arm.wmax):continue
        sp=plan_pose(arm,goals[0],axis)
        if not sp['valid']:continue
        arm.ik.update_configuration(sp['nominal_terminal_q']);sr=arm.ik.forward_kinematics().rotation().as_matrix()
        # Destination IK starts from the predicted source, never a replayed joint command.
        original_q=q.copy();original_pose=pose
        q=np.array(sp['nominal_terminal_q']);pose=arm.ik.forward_kinematics()
        dp=plan_pose(arm,goals[1],axis)
        arm.ik.update_configuration(dp['nominal_terminal_q']);dr=arm.ik.forward_kinematics().rotation().as_matrix()
        q=original_q;pose=original_pose;arm.ik.update_configuration(q)
        tilt=float(np.degrees(np.arccos(np.clip(up@(dr@sr.T@up),-1,1))))
        candidates.append(dict(axis=axis.tolist(),source_plan=sp,destination_plan=dp,carried_plane_tilt_deg=tilt))
    report=dict(created_s=time.time(),before=state,motion_commanded=False,
        source_centre_robot_m=sbody.tolist(),destination_centre_robot_m=dbody.tolist(),
        source_cap_robot_m=scap.tolist(),destination_cap_robot_m=dcap.tolist(),
        source_centre_raw_norm=a.source_centre,destination_centre_raw_norm=a.destination_centre,
        source=str(a.source),destination=str(a.destination),candidates=candidates,
        limitation='Cap-height and selected support-centre hypotheses; no obstacle/payload/footprint certification.')
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    ranked=sorted(enumerate(candidates),key=lambda x:(not x[1]['destination_plan']['valid'],x[1]['carried_plane_tilt_deg']))
    print(json.dumps({k:v for k,v in report.items() if k!='candidates'},indent=2))
    print(json.dumps([dict(index=i,axis=c['axis'],destination_valid=c['destination_plan']['valid'],tilt=c['carried_plane_tilt_deg'],reasons=c['destination_plan']['reasons']) for i,c in ranked[:12]],indent=2))


if __name__=='__main__':main()
