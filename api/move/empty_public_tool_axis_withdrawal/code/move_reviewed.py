"""Execute one measured target pose with explicitly authorized contact objects.

Created 2026-10-19 for bottle retrieval: adjacent box movement is authorized.
Only named, image-reviewed contact objects enter native ignore lists. Geometry
checks honor site policy; public load/tracking/workspace/lease guards remain.
This is not grasp or placement certification. Fresh image review follows.
"""
import argparse
import json
import sys
import time
import subprocess
from contextlib import nullcontext
from pathlib import Path
import numpy as np

from types import SimpleNamespace

def move_reviewed(*, hub_root, candidate, output, arm, camera, authorization,
                  contact_label=None, execute=False, self_review=None, duration_s=None,
                  start_recovery_tolerance_deg=.5, planning_margin_m=None,
                  motion_phase='approach', review_empty_escape=False,
                  review_native_contact_box=None):
    """Replan a candidate, optionally move once, and return settled observations."""
    a=SimpleNamespace(**locals())
    for key in ["hub_root","candidate","output","self_review"]:
        value=getattr(a,key)
        if value is not None:setattr(a,key,Path(value))
    a.contact_label=list(a.contact_label or [])
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[1]/'molmo_er_grasp'))
    sys.path.insert(0,str(Path(__file__).parents[1]/'position_calibration'))
    from hub.motion import Arm
    from hub import clearance,identity,leases
    from validate_pose import plan_reviewed_approach as plan_pose,audit_sweep
    from empirical_motion import save_observation
    from settling import wait_capture
    from reviewed_self import reviewed_self
    margin=clearance.DEFAULT_MARGIN_M if a.planning_margin_m is None else a.planning_margin_m
    if not np.isfinite(margin) or margin<=0:raise ValueError('Finite positive planning margin required')
    if a.planning_margin_m is not None and not a.authorization.strip():raise ValueError('Planning-margin review required')
    token=identity.load_token(a.arm);leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    candidate=json.loads(a.candidate.read_text())
    solver=candidate['plan'].get('solver','legacy')
    goal=np.array(candidate['plan']['goal']);axis=candidate.get('tool_axis',candidate['plan']['tool_axis'])
    a.output.mkdir(parents=True,exist_ok=False)
    before=arm.state();plan=plan_pose(arm,goal,axis,duration_s=a.duration_s,solver=solver,
        start_settle_tolerance_rad=np.radians(a.start_recovery_tolerance_deg))
    if a.motion_phase=='empty_free' and before['gripper_ratio']<.95:
        raise RuntimeError('Reviewed empty free-space mode requires open empty gripper')
    with reviewed_self(arm,a.camera,a.self_review,a.output/'self_review') if a.self_review and clearance.path_check_enabled() else nullcontext():
        path=clearance.check_path(arm,[goal],camera=a.camera,ignore=a.contact_label,margin_m=margin) if plan['valid'] else {'ok':False}
        audit=audit_sweep(arm,plan,a.camera,False,a.contact_label,a.output/'sweep',margin_m=margin) if plan['valid'] else {'ok':False}
    r=dict(before=before,plan=plan,path=path,audit=audit,contact_labels=a.contact_label,
           authorization=a.authorization,motion_commanded=False,runtime_guards_unchanged=True,
           planning_margin_m=margin,default_planning_margin_m=clearance.DEFAULT_MARGIN_M)
    escape_review=False
    if a.review_empty_escape and clearance.path_check_enabled() and plan['valid'] and before['gripper_ratio']>=.95:
        from clearance_retreat import clears_occupied_margin
        if np.linalg.norm(goal-np.array(plan['start_m']))>.08:raise RuntimeError('Escape exceeds 80 mm')
        if set(audit.get('reasons',[]))-{'tool_obstacle_clearance'}:raise RuntimeError('Non-proximity refusal')
        if path['ok']:native_escape=True
        else:
            evidence=Path(path['refusal_evidence']['arrays_path'])
            samples=json.loads(evidence.with_suffix('.json').read_text())['samples']
            native_escape=clears_occupied_margin([s['clearance_m'] for s in samples],path['margin_m'])
        sweep=np.load(audit['evidence']['arrays_path'])
        articulated_escape=audit['ok'] or clears_occupied_margin(sweep['distances'],audit['margin_m']+audit['sampling_allowance_m'])
        escape_review=native_escape and articulated_escape and all(s['inside_workspace'] for s in path['segments'])
        r['empty_escape_review']=dict(native=bool(native_escape),articulated=bool(articulated_escape),accepted=bool(escape_review),
            criterion='Positive initial clearance increases until ordinary margin, then remains clear; no obstacle/cloud/actuator guards changed')
    native_contact_review=False
    if a.review_native_contact_box and not path['ok'] and audit['ok']:
        evidence=Path(path['refusal_evidence']['arrays_path'])
        arrays=np.load(evidence);meta=json.loads(evidence.with_suffix('.json').read_text())
        transform=arrays['transform'];fx,fy,cx,cy=meta['intrinsics']
        x0,y0,x1,y1=a.review_native_contact_box
        reviewed=[]
        for sample in meta['samples']:
            if sample['clearance_m']>=path['margin_m']:continue
            point=(np.array(sample['obstacle_m'])-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
            u,v=point[:2]/point[2]*[fx,fy]+[cx,cy]
            x,y=arrays['rgb'].shape[0]-1-v,u
            if not x0<=x<=x1 or not y0<=y<=y1:raise RuntimeError('Unreviewed native contact point')
            reviewed.append([float(x),float(y)])
        native_contact_review=bool(reviewed) and all(s['inside_workspace'] for s in path['segments'])
        r['native_target_contact_review']=dict(box=a.review_native_contact_box,points=reviewed,
            accepted=native_contact_review,authorization=a.authorization)
    def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    save()
    if plan['valid'] and not audit['ok'] and audit.get('evidence',{}).get('arrays_path'):
        # Keep failure localization in the same workflow; never retry motion here.
        helper=Path(__file__).parents[1]/'molmo_er_grasp/inspect_sweep_blockers.py'
        inspection=subprocess.run([sys.executable,str(helper),'--hub-root',str(a.hub_root),
            '--report',str(a.output/'report.json')],capture_output=True,text=True)
        r['blocker_inspection']={'exit_code':inspection.returncode,
            'report':str(a.output/'blockers.json')}
        if inspection.returncode:r['blocker_inspection']['error']=inspection.stderr[-2000:]
        save()
    if a.execute and plan['valid'] and (((path['ok'] or native_contact_review) and audit['ok']) or escape_review):
        if np.max(abs(arm.q()-np.array(plan['start_q'])))>.0015:raise RuntimeError('Pose changed')
        if abs(arm.gripper()-plan['opening_ratio'])>.002:raise RuntimeError('Aperture changed')
        try:
            with (arm.tabletop_contact('approach') if a.motion_phase=='approach' else nullcontext()) as guard:
                try:
                    r['motion_commanded']=True;r['started_s']=time.time();save()
                    with arm.attached_payload() if a.motion_phase=='payload' else nullcontext() as attachment_guard:
                        try:
                            r['result']=arm.move_to(goal,passes=1,tool_axis=axis,duration_s=a.duration_s,solver=solver)
                        finally:
                            if attachment_guard is not None:r['attachment_guard']=attachment_guard.report()
                finally:
                    r['motion_phase']=a.motion_phase
                    r['contact_load']=guard.report() if guard is not None else {'mode':'standard public torque/tracking/workspace/lease guards','motion_phase':a.motion_phase,'review':a.authorization}
        except Exception as exc:r['error']=str(exc)
        finally:
            arm.hold();r['hold_completed_s']=time.time();save()
            pre=arm.state();f,gate=wait_capture(arm,a.camera,after_s=r['hold_completed_s'])
            r['after']=arm.state();r['observation']=save_observation(arm,a.camera,a.output/'observation',a.hub_root,f,gate,pre,r['after'])
            save()
            from hub.multiview import snapshot_all
            try:r['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
            except Exception as exc:r['multiview_error']=str(exc)
            save()
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','candidate','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
    p.add_argument('--contact-label',action='append',default=[])
    p.add_argument('--authorization',required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--self-review',type=Path)
    p.add_argument('--duration-s',type=float)
    p.add_argument('--start-recovery-tolerance-deg',type=float,default=.5,
                   help='Reviewed measured start overshoot only; monotonic recovery and in-range target required, maximum2degrees')
    p.add_argument('--planning-margin-m',type=float,
                   help='Explicit reviewed planning buffer, used consistently by native and articulated checks; default is the hub buffer')
    p.add_argument('--motion-phase',choices=['approach','payload','empty_free'],default='approach',help='Payload or visually reviewed empty free-space motion uses standard public guards; contact-search baseline-rise monitor applies only to approach')
    p.add_argument('--review-empty-escape',action='store_true',help='Accept only initially occupied margins with increasing clearance to a clear endpoint; open empty gripper required')
    p.add_argument('--review-native-contact-box',type=float,nargs=4,
                   help='Visually reviewed CW90 target contact region; every native below-margin sample must lie inside it')
    print(json.dumps(move_reviewed(**vars(p.parse_args())),indent=2))

if __name__=='__main__':main()
