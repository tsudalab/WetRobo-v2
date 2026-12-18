"""One own-lease guarded calibration translation with native path preflight.

First checked 2026-10-16. Displacements are run inputs from inspected free space.
Uses public Arm.move_to, one predicted pass, unchanged native guards, and
saves measured states and fresh images before/after final hold cleanup.
"""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image

def monotonic_retreat_ok(check,audit,samples):
    """Narrow geometric review, never an override of runtime actuator guards."""
    distances=np.array([v['clearance_m'] for v in samples],float)
    return bool(audit.get('ok') is True and len(check.get('segments',[]))==1 and check['segments'][0]['inside_workspace']
        and len(distances)>2 and np.isfinite(distances).all() and 0<distances[0]<check['margin_m']
        and np.all(distances[1:]>=check['margin_m']) and np.all(np.diff(distances)>0))


def move_level_reference(args):
    """Compose native level closing and the existing observation writer.

    Reuse audit2026-11-07: move_path_and_capture already owns Cartesian rotation
    objectives and guarded travel. Full rotation and level closing are separate
    objectives: level closing can change pitch while retaining horizontal jaws.
    The physical full-rotation trial on 2026-11-07 stopped on wrist torque and
    did not preserve orientation; it is not validated for level-jaw tasks.
    No camera transform is fit;
    RGB observations may track motion while another registered view supplies
    metric target evidence. This branch is for inspected empty free space.
    """
    sys.path.insert(0, str(args.hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    from move_reviewed import move_path_and_capture
    from empirical_motion import capture
    from types import SimpleNamespace
    reference = json.loads(args.level_reference.read_text())
    level = json.loads(args.level_config.read_text())
    # Collector deltas are flange displacements. Keep that target point
    # while using the same level objective as the sample approach.
    level.pop('target_point', None)
    level.pop('point_offset_site_m', None)
    result = move_path_and_capture(hub_root=args.hub_root, output=args.output,
        arm=args.arm, camera=args.camera, duration_s=4.,
        waypoint_deltas=[args.delta], level_closing=level, tool_axis=reference['tool_axis'],
        execute=args.execute, motion_phase='empty_free',
        authorization='Inspected empty local-image calibration excursion with explicit baseline orientation objective')
    if args.execute and result.get('status') == 'needs_image_review' and args.observation_output:
        capture(SimpleNamespace(hub_root=args.hub_root, arm=args.arm,
                                camera=args.camera, output=args.observation_output))
        observed = json.loads((args.observation_output/'report.json').read_text())
        # Keep the established collector/probe receipt contract; all native
        # motion and capture evidence remains under stages as well.
        result.update(result=result['stages']['motion']['result'],
            after_frame_s=observed['frame_s'], capture_gate=observed['settling'],
            observation=dict(path=str(args.observation_output), frame_s=observed['frame_s']))
        (args.output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    destination=p.add_mutually_exclusive_group(required=True)
    destination.add_argument('--delta',type=float,nargs=3)
    destination.add_argument('--approach-report',type=Path,
        help='Previously reviewed empty-tool hover audit; fresh replan and both checks still required')
    destination.add_argument('--jaw-target-report',type=Path,
        help='Reviewed measured target hypothesis with selections[key].point_robot_m; uses measured tool direction and runtime jaw offset')
    p.add_argument('--jaw-target-key',default='body_front_hypothesis')
    p.add_argument('--jaw-lift-m',type=float,default=0,
        help='Reviewed vertical standoff above jaw target; target uncertainty remains caller responsibility')
    p.add_argument('--candidate',type=int,help='Original candidate index in approach-report')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--observation-output',type=Path,help='Export this same settled image as a calibration observation')
    p.add_argument('--self-review',type=Path,help='Explicit pose-bound attached-part review; masks only that part in fresh geometry')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--settle-record-s',type=float,default=0,help='Record fresh images and joints after final hold; no extra motion')
    p.add_argument('--axis-reference',type=Path,help='Observation report with runtime measured tool_axis')
    p.add_argument('--level-reference',type=Path,help='Baseline pointing objective for level-closing calibration')
    p.add_argument('--level-config',type=Path,help='Runtime level-closing configuration; required with --level-reference')
    p.add_argument('--down',action='store_true',help='Use runtime down_axis and public move_to_down; reject conflicting orientation input')
    p.add_argument('--table-point',type=float,nargs=2,
        help='Explicit fresh raw normalized support point for a guarded near-table approach; preserves absolute native guards')
    p.add_argument('--contact-target',action='append',default=[],
        help='Visually reviewed native target label permitted for contact in a bounded final approach; requires table point and <=50 mm displacement')
    p.add_argument('--review-monotonic-retreat',action='store_true',help='Reviewed exception: only the occupied start is below static margin and the entire path increases clearance; articulated audit must pass')
    p.add_argument('--review-empty-upward-retreat',action='store_true',help='Explicit geometric review of an empty upward escape: clearance increases until it clears the existing margin, then stays clear')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    if a.level_reference:
        if a.delta is None or a.axis_reference or a.down or a.table_point or a.contact_target:
            p.error('--level-reference is an empty-space delta mode, separate from pointing/contact modes')
        if not a.level_config:
            p.error('A level reference requires its configuration')
        print(json.dumps(move_level_reference(a), indent=2))
        return
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import identity,leases,vision,clearance
    from validate_pose import plan_pose,audit_sweep
    token=identity.load_token(a.arm)
    if not token:
        raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    a.output.mkdir(parents=True,exist_ok=False)
    preflight_started=time.time()
    before=arm.state()
    reviewed=None
    if a.approach_report:
        rows=json.loads(a.approach_report.read_text())
        selected=[x for x in rows if x['candidate_index']==a.candidate]
        if len(selected)!=1:raise RuntimeError('Unique reviewed candidate required')
        reviewed=selected[0]
        if not(reviewed['hover_plan']['valid'] and reviewed['audit']['ok']):
            raise RuntimeError('Reviewed hover must pass plan and articulated audit')
        if time.time()-reviewed['audit']['frame_unix_s']>300:raise RuntimeError('Reviewed hover aged out')
        if np.max(abs(np.array(reviewed['hover_plan']['start_q'])-arm.q()))>.0015:
            raise RuntimeError('Arm changed since reviewed hover')
        if arm.gripper()<.9:raise RuntimeError('Reviewed empty open gripper required')
        goal=np.array(reviewed['hover_plan']['goal']);a.delta=(goal-arm.ee()).tolist()
    elif a.jaw_target_report:
        target_data=json.loads(a.jaw_target_report.read_text())
        jaw=np.array(target_data['selections'][a.jaw_target_key]['point_robot_m'],float)
        up=np.array(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
        offset=np.array(arm.profile['tool']['jaw_point_link6_m'],float)
        if np.linalg.norm(offset[:2])>1e-9:raise RuntimeError('Axial runtime jaw required')
        if not np.isfinite(a.jaw_lift_m) or a.jaw_lift_m<0:raise ValueError('Nonnegative target standoff required')
        goal=jaw+a.jaw_lift_m*up-offset[2]*np.array(arm.tool_axis())
        a.delta=(goal-arm.ee()).tolist()
    else:
        goal=arm.ee()+np.array(a.delta)
    axis=json.loads(a.axis_reference.read_text())['tool_axis'] if a.axis_reference else None
    if a.jaw_target_report:axis=np.array(arm.tool_axis()).tolist()
    if reviewed is not None:axis=reviewed['hover_plan']['tool_axis']
    if a.down:
        down=arm.down_axis()
        if axis is not None and not np.allclose(axis,down,atol=1e-6):
            raise ValueError('Reviewed/reference orientation conflicts with down_axis')
        axis=down.tolist()
    # An explicit pointing goal uses the public solver that preserves the
    # measured wrist even when axial roll is enabled. Keep dispatch identical
    # to preflight; move_by historically discarded solver options.
    plan=plan_pose(arm,goal,tool_axis=axis,solver='position_axis' if axis is not None else 'legacy')
    support_options={} if a.table_point is None else dict(allow_table_contact=True,table_point=a.table_point)
    if a.contact_target and (a.table_point is None or np.linalg.norm(a.delta)>.05):
        raise ValueError('Target contact requires explicit support and a bounded final approach')
    if a.table_point is not None and (not np.isfinite(a.table_point).all() or min(a.table_point)<0 or max(a.table_point)>1):
        raise ValueError('Support point must be normalized raw-image fractions')
    from reviewed_self import reviewed_self
    with reviewed_self(arm,a.camera,a.self_review,a.output/'self_review') if a.self_review else nullcontext():
        check=clearance.check_path(arm,[goal],camera=a.camera,final_ignore=a.contact_target,**support_options)
        audit=audit_sweep(arm,plan,a.camera,a.table_point is not None,a.contact_target,a.output/'sweep',table_point=a.table_point)
    report=dict(before=before,delta_m=a.delta,plan=plan,path=check,audit=audit,
        started_s=time.time(),preflight_started_s=preflight_started,motion_commanded=False,
        self_review=str(a.self_review) if a.self_review else None,support_options=support_options,contact_targets=a.contact_target)
    if reviewed is not None:report['reviewed_approach']=dict(path=str(a.approach_report),candidate=a.candidate)
    if a.jaw_target_report:report['jaw_target']=dict(source=str(a.jaw_target_report),key=a.jaw_target_key,vertical_standoff_m=a.jaw_lift_m)
    path_accepted=bool(check['ok'])
    audit_accepted=bool(audit['ok'])
    if a.review_empty_upward_retreat and plan['valid'] and not a.contact_target and a.table_point is None:
        from clearance_retreat import review_empty_upward_retreat
        native_evidence=check.get('refusal_evidence',{}).get('arrays_path')
        sweep_evidence=audit.get('evidence',{}).get('arrays_path')
        if sweep_evidence and (check['ok'] or native_evidence):
            native_samples=[] if check['ok'] else [x['clearance_m'] for x in json.loads(Path(native_evidence).with_suffix('.json').read_text())['samples']]
            accepted=review_empty_upward_retreat(report,arm.profile['frame']['vertical_m'],native_samples,np.load(sweep_evidence))
            report['empty_retreat_review']=dict(accepted=accepted,runtime_guards_unchanged=True,
                reason='Empty upward escape; clearance must increase until the existing margin is cleared and remain clear thereafter')
            if accepted:path_accepted=audit_accepted=True
    if a.review_monotonic_retreat and not path_accepted and audit['ok']:
        evidence=check.get('refusal_evidence',{}).get('arrays_path')
        if evidence:
            saved=json.loads(Path(evidence).with_suffix('.json').read_text())
            path_accepted=monotonic_retreat_ok(check,audit,saved['samples'])
            report['path_review']=dict(accepted=path_accepted,reason='Occupied start below static margin; every subsequent sample clears margin and distance strictly increases; full articulated audit passed',
                evidence=str(Path(evidence).with_suffix('.json')),runtime_guards_unchanged=True)
    def save():
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    save()
    f=vision.snapshot(a.camera)
    if f.age_s>1:
        raise RuntimeError('Stale camera')
    Image.fromarray(f.rgb).save(a.output/'before.png')
    if not(plan['valid'] and path_accepted and audit_accepted):
        print(json.dumps(report,indent=2));return
    if a.execute:
        if np.max(abs(arm.q()-np.array(plan['start_q'])))>.0015:
            raise RuntimeError('Measured pose changed during preflight; no dispatch')
        if abs(arm.gripper()-plan['opening_ratio'])>.002:
            raise RuntimeError('Opening changed during preflight; no dispatch')
        try:
            report['motion_commanded']=True;report['motion_started_s']=time.time();save()
            with arm.tabletop_contact('approach') if a.table_point is not None else nullcontext() as contact_guard:
                try:
                    report['public_api']='move_to_down' if a.down else 'move_to'
                    report['result']=(arm.move_to_down(goal,passes=1,solver=plan['solver']) if a.down else
                        arm.move_to(goal,passes=1,tool_axis=axis,solver=plan['solver']))
                finally:
                    if contact_guard is not None:report['contact_load']=contact_guard.report()
            report['motion_returned_s']=time.time()
        finally:
            report['hold_started_s']=time.time()
            arm.hold()
            report['hold_completed_s']=time.time();save()
            if a.settle_record_s>0:
                from settling import record
                report['settling']=record(arm,a.camera,a.output/'settling',a.settle_record_s,report['hold_completed_s'])
            from settling import wait_capture
            capture_before=arm.state()
            f,report['capture_gate']=wait_capture(arm,a.camera,after_s=report['hold_completed_s'])
            report['after']=arm.state()
            if np.max(np.abs(np.array(report['capture_gate']['q_after'])-report['after']['q_rad']))>.0008:
                raise RuntimeError('Joint drift resumed after settled capture')
            if a.observation_output:
                from empirical_motion import save_observation
                observed=save_observation(arm,a.camera,a.observation_output,a.hub_root,f,
                    report['capture_gate'],capture_before,report['after'])
                report['observation']=dict(path=str(a.observation_output),frame_s=observed['frame_s'],same_as_after_frame=True)
            Image.fromarray(f.rgb).save(a.output/'after.png')
            report['after_frame_s']=f.unix_s;report['completed_s']=time.time();save()
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
