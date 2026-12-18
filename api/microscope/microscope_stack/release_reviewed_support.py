"""Release only after a fresh explicit visual support review; 2026-10-17.

Uses public guarded gripper opening, then captures the stationary scene. A load
event or opening encoder is not support proof. Post-release object retention on
the support must be reviewed before any retract or success claim.

Reuse audit 2026-10-24: find_api found supported-turn-cycle and the upright
bottle release adapter. This existing fixture adapter already owns public
opening/capture. Extend it with an explicit current operator support quote;
do not invent a metric-contact result when the person confirms actual support.
The ordinary metric evidence route is retained. No controller is duplicated.

Reuse audit 2026-10-24 (support504): contact_seek supplies the measured descent
and signed-load event; release_supported requires unrelated upright/tag evidence.
Extend this existing fixture release with visual-contact evidence. The original
native classification is retained, including unclassified events; current image
review supplies the support judgment. A new operator quote is not required.

2026-10-28 failure evidence: body154 accepted an image interpretation of upright
end-face support at a stage edge. Opening tilted the flask onto a finger;
body156 withdrawal dropped it to the table. The review was wrong. Neither an
approach-load receipt nor projected end/stage overlap demonstrates independent
support. This run does not qualify the monitored-approach extension as a proven
placement method. Preserve the failed release and withdrawal evidence together.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
import numpy as np

def opening_arguments(arm, *, workspace_root, open_remaining_fraction=1., duration_s=1., settle_s=None):
    """Reuse current-aperture resolution; return public grip arguments and evidence.

    Reuse audit2026-10-27: find_api returned supported-turn-cycle and
    release_supported. This existing visual-support adapter owns this release;
    move_reviewed._resolve_grip_arguments already implements relative opening.
    Import it so a partial release follows the current held width, not run822's
    width. Fraction/timing are trial inputs, never support certification.
    """
    sys.path.insert(0, str(Path(workspace_root)/'carry/bottle_to_front'))
    from move_reviewed import _resolve_grip_arguments
    options = dict(open_remaining_fraction=open_remaining_fraction, duration_s=duration_s)
    if settle_s is not None:
        options['settle_s'] = settle_s
    return _resolve_grip_arguments(arm, options)

def visual_contact_evidence(contact, source):
    """Retain native load evidence without promoting it to support certification."""
    return dict(matched=None,
        reason='Current visual support review with native load evidence; no force-only support inference',
        source=str(source), native_operation=contact.get('operation'),
        native_motion=contact.get('stages', {}).get('motion'),
        contact_load=contact.get('contact_load'),
        measured_after=contact.get('after'))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','views','review','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--workspace-root',type=Path,default=Path.cwd())
    evidence=p.add_mutually_exclusive_group(required=True)
    evidence.add_argument('--metric-support',type=Path,
                   help='Independent current 3D footprint/projection audit required after run09 failure')
    evidence.add_argument('--operator-support',help='Actual current operator quote confirming object rests on support')
    evidence.add_argument('--visual-contact-support',type=Path,
        help='Native contact-search or monitored approach receipt accompanying the current visual support judgment; preserves unclassified load evidence')
    p.add_argument('--capture-all',action='store_true')
    p.add_argument('--open-remaining-fraction',type=float,default=1.,
        help='Fraction of current remaining jaw travel to open; one retains full-opening behavior')
    p.add_argument('--duration-s',type=float,default=1.)
    p.add_argument('--settle-s',type=float)
    a=p.parse_args(argv);sys.path.insert(0,str(a.hub_root))
    root=a.workspace_root
    sys.path.insert(0,str(root/'microscope/stage_support_review'))
    from contact_timing import evaluate_contact_timing
    for name in ('see/molmo_er_grasp','calibrate/position_calibration'):sys.path.insert(0,str(root/name))
    from hub import identity,leases
    from hub.motion import Arm
    from finish_grasp import validate_review
    from settling import wait_capture
    from empirical_motion import save_observation

    views=json.loads(a.views.read_text());review=json.loads(a.review.read_text())
    name=views['after']['arm'];token=identity.load_token(name)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(name,token);arm=Arm(name,token=token)
    camera=review['camera'];now=time.time();state=arm.state()
    validation=validate_review(views,arm.q(),name,now,camera)
    metric=None
    if a.metric_support:
        metric=json.loads(a.metric_support.read_text())
        if metric.get('release_candidate') is not True:
            raise RuntimeError('Metric support audit does not permit release')
        if metric.get('camera')!=camera or not 0<=now-float(metric.get('frame_s',0))<120:
            raise RuntimeError('Fresh matching metric support evidence required')
        metric_q=np.asarray(metric.get('q_rad',[]),float)
        if metric_q.shape!=(6,) or not np.isfinite(metric_q).all() or np.max(abs(metric_q-arm.q()))>.0015:
            raise RuntimeError('Metric support pose changed')
        if not metric.get('projection_review_passed') or not metric.get('uncertainty_contained'):
            raise RuntimeError('Metric containment and actual image agreement both required')
    frame=next(f for f in views['frames'] if f['camera']==camera)
    image=Path(review['image_path'])
    if image.resolve()!=Path(frame['image']).resolve():raise RuntimeError('Review image does not match views')
    if hashlib.sha256(image.read_bytes()).hexdigest()!=review['image_sha256']:raise RuntimeError('Review image changed')
    if not 0<=now-review['frame_s']<120 or abs(review['frame_s']-frame['frame_unix_s'])>.001:raise RuntimeError('Review timestamp mismatch')
    for key in ('object_supported','footprint_inside_support','support_is_object_not_finger','no_unresolved_obstruction'):
        if review.get(key) is not True:raise RuntimeError('Support review incomplete: '+key)
    for key in ('support_evidence','limitations'):
        if not isinstance(review.get(key),str) or not review[key].strip():raise RuntimeError('Missing support review evidence')
    contact=None
    if a.visual_contact_support:
        contact=json.loads(a.visual_contact_support.read_text())
        timing=visual_contact_evidence(contact,a.visual_contact_support)
    elif a.operator_support:
        timing=dict(matched=None,reason='Support confirmed by current operator observation, not inferred from load timing')
    else:
        timing=evaluate_contact_timing(review.get('contact_timing',{}))
        if timing['matched'] is not True:
            raise RuntimeError('Support arrival and load onset do not match: '+timing['reason'])
    if state['gripper_ratio']<=arm.profile['gripper']['empty_closed_ratio']+.05:raise RuntimeError('No held-object candidate')
    if abs(state['gripper_ratio']-views['after']['gripper_ratio'])>.01:raise RuntimeError('Opening changed since review')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=state,review=review,review_validation=validation,metric_support=metric,contact_timing=timing,
        operator_support_quote=a.operator_support,source_views=str(a.views),motion_commanded=False,placement_confirmed=False)
    def save(): (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    guard=None
    try:
        if a.execute:
            report['motion_commanded']=True;report['started_s']=time.time();save()
            with arm.tabletop_contact('open') as guard:
                options, measured = opening_arguments(arm, workspace_root=a.workspace_root,
                    open_remaining_fraction=a.open_remaining_fraction,
                    duration_s=a.duration_s, settle_s=a.settle_s)
                report.update(opening_options=options, opening_measured_before=measured,
                    open_remaining_fraction=a.open_remaining_fraction)
                save()
                report['opening_result']=arm.grip(**options)
    except BaseException as exc:
        report['error']=repr(exc)
    finally:
        if guard is not None:report['contact_load']=guard.report()
        if a.execute:arm.hold()
        before=arm.state();frame,gate=wait_capture(arm,camera,after_s=time.time())
        report['after']=arm.state()
        report['observation']=save_observation(arm,camera,a.output/'observation',a.hub_root,frame,gate,before,report['after'])
        if a.capture_all:
            from hub.multiview import snapshot_all
            report['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
        report['finished_s']=time.time()
        save();print(json.dumps({k:report.get(k) for k in ('motion_commanded','error','after','placement_confirmed')},indent=2))
    if report.get('error'):raise SystemExit(1)
    return report


if __name__ == '__main__':
    main()
