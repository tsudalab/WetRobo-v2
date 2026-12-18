"""Lower a carried flask toward this episode's measured support height.

Created 2026-10-13. Runtime jaw height determines descent on the same support;
no saved joint command is replayed. A load event never authorizes release. Caller
must review the supported flask and use the separate guarded release adapter.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--lift-report',type=Path,required=True)
    p.add_argument('--carry-report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--settled-carry-views',type=Path,
                   help='Fresh reviewed stationary evidence to reconcile small post-cleanup carry settling')
    p.add_argument('--max-placement-height-m',type=float,default=.15,
                   help='Explicit initial-height policy bound, at most 150 mm; each native descent is at most 40 mm')
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance
    from finish_grasp import capture,validate_review
    lift=json.loads(a.lift_report.read_text());carry=json.loads(a.carry_report.read_text())
    obs=json.loads(Path(carry['payload_assumptions']['source_observation']).read_text())
    camera=obs['camera']
    arm=Arm(lift['before']['arm']);report={'before':arm.state(),'dispatch_attempted':False,'camera':camera,
          'lift_report':str(a.lift_report),'carry_report':str(a.carry_report)}
    try:
        if carry.get('error') or not carry.get('dispatch_attempted') or carry.get('lift_report')!=str(a.lift_report.resolve()):
            raise RuntimeError('Matching completed carry required')
        q_difference=np.asarray(arm.q())-np.asarray(carry['after']['q_rad'])
        aperture_drift=abs(arm.gripper()-carry['after']['gripper_ratio'])
        if not np.isfinite(q_difference).all() or not np.isfinite(aperture_drift):
            raise RuntimeError('Non-finite carry pose/aperture comparison; inspect before placement')
        # Aperture continuity is required even when joints remained within the
        # stricter ordinary pose tolerance. It never proves retained payload.
        report['carry_aperture_change_ratio']=float(aperture_drift)
        if aperture_drift>.01:
            raise RuntimeError('Carry aperture change exceeds bounded reconciliation; inspect/replan')
        q_drift=float(max(abs(q_difference)))
        if q_drift>.0015:
            if a.settled_carry_views is None:
                raise RuntimeError('Arm changed since carry')
            views=json.loads(a.settled_carry_views.read_text())
            report['settled_carry_review']=validate_review(views,arm.q(),arm.name,time.time(),camera)
            jaw_now=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
            jaw_drift=float(np.linalg.norm(jaw_now-carry['jaw_after']['jaw_point_m']))
            # Explicit commissioning policy bounds, not improved sensor accuracy.
            if not np.isfinite(jaw_drift) or q_drift>.005 or jaw_drift>.003:
                raise RuntimeError('Carry settling exceeds bounded reconciliation; inspect/replan')
            report['settled_carry_reconciliation']={'max_q_change_rad':q_drift,
                'jaw_change_m':jaw_drift,'aperture_change_ratio':aperture_drift,
                'policy_bounds':{'q_rad':.005,'jaw_m':.003,'aperture_ratio':.01},
                'source':str(a.settled_carry_views),
                'action':'Replan bounded descent from current measured pose; do not repeat carry'}
        up=np.asarray(arm.profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
        current=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
        prior=np.asarray(lift['jaw_before']['jaw_point_m'])
        distance=float((current-prior)@up)
        report['measured_height_above_episode_grasp_m']=distance
        if not np.isfinite(a.max_placement_height_m) or not .01<a.max_placement_height_m<=.15:
            raise ValueError('Maximum placement height must be greater than 10 mm and at most 150 mm')
        if not np.isfinite(distance) or not .01<distance<=a.max_placement_height_m:
            raise RuntimeError('Placement requires a different bounded approach')
        segment_budget=min(4,int(np.ceil(distance/.04)))
        report['descent_policy']={'maximum_initial_height_m':a.max_placement_height_m,
            'maximum_native_segment_m':.04,'segment_budget':segment_budget,
            'remaining_height_stop_m':.01,
            'status':'explicit commissioning bounds; support still requires independent review'}
        report['image_before']=capture(camera,a.output,'place-before')
        action=arm.descend_until_contact if a.execute else arm.plan_contact_descent
        report['dispatch_attempted']=a.execute
        report['operations']=[]
        report['operation_feedback']=[]
        # Bound count from the initial measured height, but recompute every
        # command from fresh feedback. A load event/fault ends this sequence.
        report['descent_stop_reason']='segment_budget_exhausted'
        for index in range(segment_budget):
            measured_before=arm.state()
            current=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
            remaining=float((current-prior)@up)
            if not np.isfinite(remaining):
                report['descent_stop_reason']='invalid_measured_height'
                raise RuntimeError('Non-finite measured placement height')
            if remaining<=.01:
                report['descent_stop_reason']='remaining_height_within_bound'
                break
            try:
                operation=action(min(.04,remaining),camera,duration_s=5.,ignore=['culture_flask',obs['object'],'gripper_finger'])
            except Exception:
                report['descent_stop_reason']='native_exception'
                raise
            report['operations'].append(operation);report['operation']=operation
            measured_after=arm.state()
            jaw_after=np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
            remaining_after=float((jaw_after-prior)@up)
            report['operation_feedback'].append({'segment':index,'before':measured_before,
                'after':measured_after,'jaw_before_m':current.tolist(),'jaw_after_m':jaw_after.tolist(),
                'remaining_before_m':remaining,'remaining_after_m':remaining_after})
            if not a.execute:
                report['descent_stop_reason']='preview_only'
                break
            if operation.get('status')!='contact_not_detected':
                report['descent_stop_reason']='native_load_event_or_noncontinuable_status'
                break
            if not np.isfinite(remaining_after):
                report['descent_stop_reason']='invalid_measured_height'
                raise RuntimeError('Non-finite placement feedback after descent')
            if remaining_after<=.01:
                report['descent_stop_reason']='remaining_height_within_bound'
                break
            if remaining_after>=remaining:
                report['descent_stop_reason']='no_measured_downward_progress'
                raise RuntimeError('No measured downward progress; inspect before another descent')
        report['remaining_height_above_episode_grasp_m']=float(
            (np.asarray(clearance.jaw_point(arm)['jaw_point_m'])-prior)@up)
        report['support_confirmed']=False
    except Exception as exc:
        report['error']=str(exc);report['error_report']=getattr(exc,'report',{})
    finally:
        from settled_observation import attach_settled_observation
        report['finished_unix_s']=time.time()
        attach_settled_observation(report, arm, lambda: capture(camera,a.output,'place-after'))
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:report.get(k) for k in ('error','dispatch_attempted','measured_height_above_episode_grasp_m','after')}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
