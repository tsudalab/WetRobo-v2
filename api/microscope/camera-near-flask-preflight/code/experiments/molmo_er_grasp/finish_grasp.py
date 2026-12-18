"""Guarded close or measured vertical retreat after a reviewed pregrasp.

Created 2026-10-11. Uses public gripper/Cartesian APIs and saves fresh before/after
images. An encoder opening different from empty is only a holding candidate;
the saved post-lift image must show the flask rising before success is claimed.
Never reopens the fingers at the table after an empty close.
"""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image

from validate_pose import plan_pose, audit_sweep
from table_point_options import table_point_options
from resume_validation import canonical_axis


def retreat_goal(jaw, ee, offset, up, requested_axis=None, lift_m=.05):
    """Preserve a measured 30–100 mm jaw lift (default 50); checked 2026-10-12."""
    if not np.isfinite(lift_m) or not .03 <= lift_m <= .1:
        raise ValueError('Retreat lift must be 30–100 mm')
    up = np.asarray(up, float)
    up = up/np.linalg.norm(up)
    axis = canonical_axis(requested_axis)
    if axis is None:
        return np.asarray(ee)+lift_m*up, None
    offset = np.asarray(offset, float)
    if offset.shape != (3,) or not np.isfinite(offset).all() or np.linalg.norm(offset[:2]) > 1e-9:
        raise ValueError('Explicit direction retreat requires runtime axial jaw offset')
    return np.asarray(jaw)+lift_m*up-axis*offset[2], axis


def image_quality(rgb):
    """Reject the previously observed all-black failure; not a visual grasp test."""
    rgb = np.asarray(rgb)
    black_fraction = float(np.mean(rgb.max(axis=2) < 8))
    return {'mean': float(rgb.mean()), 'fraction_pixels_below_8': black_fraction,
            'near_black': black_fraction > .99}


def validate_review(prior, current_q, arm_name, now, camera=None):
    """Validate measured state and image timestamp, never file modification time.

    Accepts assess_pregrasp's frames, or a reviewed execution report's fresh
    image_after/target_after. Unknown height metrology is not an automatic veto.
    """
    previous = prior.get('after', prior.get('before'))
    if not previous or previous.get('arm') != arm_name:
        raise RuntimeError('Reviewed pregrasp belongs to another or unknown arm')
    q = np.asarray(previous.get('q_rad'), float)
    current = np.asarray(current_q, float)
    if q.shape != (6,) or not np.isfinite(q).all() or np.max(abs(current-q)) > .0015:
        raise RuntimeError('Arm no longer matches the reviewed pregrasp')
    if prior.get('camera') is not None and camera is not None and prior['camera'] != camera:
        raise RuntimeError('Reviewed pregrasp belongs to another camera')
    frames = prior.get('frames') or []
    if prior.get('kind') == 'stationary_multicamera_RGB_review' and prior.get('stationary') is not True:
        raise RuntimeError('Multicamera review was not stationary')
    times = [frame.get('frame_unix_s') for frame in frames
             if (camera is None or frame.get('camera') in (None, camera))
             and (frame.get('raw_image') or frame.get('annotated_image')
                  or (prior.get('kind') == 'stationary_multicamera_RGB_review'
                      and frame.get('raw') and frame.get('image')))]
    for key in ('image_after', 'target_after'):
        evidence = prior.get(key) or {}
        if evidence.get('local') or evidence.get('url') or evidence.get('images'):
            times.append(evidence.get('frame_unix_s'))
    times = [float(value) for value in times if value is not None and np.isfinite(value)]
    if not times:
        raise RuntimeError('Reviewed pregrasp has no timestamped image evidence')
    latest = max(times)
    if not -2 <= now-latest <= 120:
        raise RuntimeError('Review a new pregrasp image before closure')
    return {'latest_review_image_unix_s': latest, 'image_age_s': now-latest,
            'state_matches': True, 'note': 'Fresh evidence/state only; caller still reviews target and grasp geometry.'}


def capture(camera, folder, label):
    from hub import identity, registry, vision
    frame = vision.snapshot(camera)
    if not 0 <= frame.age_s < 2:
        raise RuntimeError('Fresh image required')
    name = f'er-{label}-{time.time_ns()}.jpg'
    pic = Image.fromarray(frame.rgb)
    pic.save(folder/name)
    member = identity.current_member()
    published = registry.ROOT/'state/analysis'/member
    published.mkdir(parents=True, exist_ok=True)
    pic.save(published/name)
    return {'frame_unix_s': frame.unix_s, 'local': str(folder/name),
            'url': f'{registry.MONITOR_URL}/analysis/{member}/{name}', 'raw_unrotated': True,
            'image_quality': image_quality(frame.rgb)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['close', 'retreat'])
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--reviewed-pregrasp', type=Path)
    p.add_argument('--contact-review', type=Path,
                   help='Hash-bound per-finger visual review; must permit a bounded closure candidate')
    p.add_argument('--execute', action='store_true')
    p.add_argument('--include-gripper-fingers', action='store_true',
                   help='Recognize separately labelled robot fingers in the depth exclusion')
    p.add_argument('--reviewed-robot-part',action='append',default=[],
                   help='Freshly identified attached robot part, excluded from stationary obstacles only')
    p.add_argument('--review-positive-lift',type=Path,
                   help='Explicit reviewed geometric exception for a 30--50 mm initial upward lift from an occupied grasp; runtime guards unchanged')
    p.add_argument('--self-review',type=Path,help='Pose-bound image review identifying attached robot parts only')
    p.add_argument('--close-duration-s', type=float, default=1.0,
                   help='Closing command ramp duration, separate from feedback settling (default: 1 second)')
    p.add_argument('--axis', nargs=3, type=float,
                   help='Explicit retreat tool direction; recomputes flange offset to preserve jaw lift')
    p.add_argument('--retreat-m',type=float,default=.05,
                   help='Measured relative lift, 30–100 mm; default 50 mm')
    p.add_argument('--cap-axis-source',nargs=3,type=float,
                   help='Reviewed cap direction at this grasp; reject predicted downward rotation during initial lift')
    p.add_argument('--table-point', nargs=2, type=float, metavar=('U', 'V'),
                   help='Fresh visible support point, raw unrotated image fractions [0,1]; retreat only; requires optional public Hub capability')
    args = p.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import clearance
    from hub.motion import Arm
    if args.table_point is not None and args.action != 'retreat':
        raise ValueError('--table-point is only used for retreat geometry')
    if args.axis is not None and args.action != 'retreat':
        raise ValueError('--axis is only used for retreat geometry')
    support_options = table_point_options(clearance, args.table_point)
    obs = json.loads((args.run_dir/'observation.json').read_text())
    arm = Arm(obs['arm'])
    folder = args.run_dir/f'{args.action}-{time.time_ns()}'
    folder.mkdir()
    report = {'action': args.action, 'before': arm.state(), 'dispatch_attempted': False,
              'grasp_confirmed': False, 'reviewed_pregrasp': None if args.reviewed_pregrasp is None else str(args.reviewed_pregrasp)}
    guard = None
    if support_options:
        report['support_selection'] = {'raw_normalized_table_point': support_options['table_point'],
            'note': 'Each geometric check selects the measured support on its own fresh frame; load guards and margins unchanged.'}
    try:
        report['image_before'] = capture(obs['camera'], folder, args.action+'-before')
        if report['image_before']['image_quality']['near_black']:
            raise RuntimeError('Live RGB is near-black; no close or retreat dispatched from unusable image evidence')
        report['jaw_before'] = clearance.jaw_point(arm)
        if args.action == 'close':
            report['requested_close_duration_s'] = args.close_duration_s
            if args.reviewed_pregrasp is None:
                raise RuntimeError('A reviewed fresh pregrasp report is required before closure')
            prior = json.loads(args.reviewed_pregrasp.read_text())
            report['review_validation'] = validate_review(prior, arm.q(), obs['arm'], time.time(), obs['camera'])
            if args.contact_review:
                sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/review-grasp-contact/scripts'))
                from contact_review import evaluate_contact_review
                report['per_finger_review'] = evaluate_contact_review(
                    json.loads(args.contact_review.read_text()), now_s=time.time())
                if not report['per_finger_review'].get('closure_candidate'):
                    raise RuntimeError('Per-finger review does not permit closure')
            if args.execute:
                report['dispatch_attempted'] = True
                with arm.tabletop_contact('close') as guard:
                    report['gripper_result'] = arm.grip(0, duration_s=args.close_duration_s)
                baseline = float(arm.profile['gripper']['empty_closed_ratio'])
                measured = float(arm.gripper())
                report['empty_baseline_ratio'] = baseline
                report['measured_ratio'] = measured
                report['holding_candidate_threshold_ratio'] = baseline+.05
                report['encoder_holding_candidate'] = measured > baseline+.05
                report['interpretation'] = 'Encoder opening is not flask identity or grasp proof; inspect before lifting.'
        else:
            geometry_ignore = ['culture_flask', obs['object']]
            geometry_ignore.extend(args.reviewed_robot_part)
            report['reviewed_robot_parts'] = args.reviewed_robot_part
            if args.include_gripper_fingers:
                geometry_ignore.append('gripper_finger')
            up = np.asarray(arm.profile['frame']['vertical_m'], float)
            up /= np.linalg.norm(up)
            goal, axis = retreat_goal(report['jaw_before']['jaw_point_m'], arm.ee(),
                arm.profile['tool']['jaw_point_link6_m'], up, args.axis, args.retreat_m)
            report['requested_tool_axis'] = None if axis is None else axis.tolist()
            report['requested_jaw_goal_m'] = (np.asarray(report['jaw_before']['jaw_point_m'])+args.retreat_m*up).tolist()
            report['pose'] = plan_pose(arm, goal, axis)
            if not report['pose']['valid']:
                raise RuntimeError('Vertical retreat public-API pose failed')
            if args.cap_axis_source is not None:
                from validate_pose import _pose, nominal_commands
                from hub.motion import MAX_SEGMENT_RAD, DEADBAND_RAD
                cap = np.asarray(args.cap_axis_source, float)
                if not np.isfinite(cap).all() or np.linalg.norm(cap)<1e-9:
                    raise ValueError('Finite cap direction required')
                cap /= np.linalg.norm(cap)
                plan = report['pose']
                qs,_,_ = nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
                local = _pose(arm,np.asarray(plan['start_q']))[1].T @ cap
                elevations = [float(np.degrees(np.arcsin(np.clip((_pose(arm,q)[1]@local)@up,-1,1)))) for q in qs]
                report['cap_orientation'] = dict(minimum_elevation_deg=min(elevations),required_elevation_deg=10,samples=len(elevations),rigid_attachment_hypothesis=True)
                if min(elevations)<10:
                    raise RuntimeError('Predicted cap direction violates elevation margin')
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'position_calibration'))
            from reviewed_self import reviewed_self
            with reviewed_self(arm,obs['camera'],args.self_review,folder/'self_review') if args.self_review else nullcontext():
                report['path'] = clearance.check_path(arm, [goal], camera=obs['camera'],
                    final_ignore=geometry_ignore, allow_table_contact=True, **support_options)
                report['sweep'] = audit_sweep(arm, report['pose'], obs['camera'], True,
                    geometry_ignore, folder, **support_options)
            reviewed_lift=False
            if args.review_positive_lift:
                prior=json.loads(args.review_positive_lift.read_text())
                same_pose=np.max(abs(np.asarray(prior['before']['q_rad'])-report['before']['q_rad']))<.01
                evidence=report['path'].get('refusal_evidence',{}).get('arrays_path')
                native_min=min(s['min_clearance_m'] for s in report['path']['segments'])
                if evidence:
                    samples=json.loads(Path(evidence).with_suffix('.json').read_text())['samples']
                    native_end=samples[-1]['clearance_m']
                else:native_end=native_min
                distances=np.load(report['sweep']['evidence']['arrays_path'])['distances']
                required=report['sweep']['margin_m']+report['sweep'].get('sampling_allowance_m',0)
                reviewed_lift=bool(same_pose and args.retreat_m<=.05 and args.cap_axis_source is not None
                    and report['cap_orientation']['minimum_elevation_deg']>=60
                    and all(s['inside_workspace'] for s in report['path']['segments'])
                    and native_min>=.01 and native_end>=report['path']['margin_m']
                    and distances.min()>=.01 and distances[-1]>=required)
                report['positive_lift_review']=dict(accepted=reviewed_lift,source=str(args.review_positive_lift),
                    native_min_m=native_min,native_end_m=native_end,articulated_min_m=float(distances.min()),
                    articulated_end_m=float(distances[-1]),required_end_m=required,
                    reason='Reviewed actual images show occupied grasp and robot-finger edge depth; bounded upward departure retains positive >=10mm geometric separation and clears ordinary margin. All runtime guards remain unchanged.')
            if not report['path']['ok'] and not reviewed_lift:
                raise RuntimeError('Vertical retreat geometry refused; predicted animation saved')
            if not report['sweep']['ok'] and not reviewed_lift:
                raise RuntimeError('Vertical retreat articulated sweep refused; predicted animation saved')
            if args.execute:
                if np.max(abs(arm.q()-report['before']['q_rad'])) > .0015:
                    raise RuntimeError('Arm moved during retreat planning')
                report['dispatch_attempted'] = True
                with arm.tabletop_contact('retreat') as guard:
                    report['motion'] = arm.move_to(goal, tool_axis=axis, tolerance_m=.0015, passes=1)
                report['jaw_after'] = clearance.jaw_point(arm)
                achieved = np.asarray(report['jaw_after']['jaw_point_m'])-report['jaw_before']['jaw_point_m']
                vertical = float(achieved @ up)
                report['measured_jaw_retreat'] = {'vertical_m': vertical,
                    'lateral_m': float(np.linalg.norm(achieved-up*vertical)),
                    'requested_vertical_m': args.retreat_m}
                report['object_lift_proof'] = 'pending_visual_review_of_flask_rising_with_gripper; jaw motion alone is not proof'
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        from settled_observation import attach_settled_observation
        attach_settled_observation(report, arm,
            lambda: capture(obs['camera'], folder, args.action+'-after'))
        if report.get('image_after', {}).get('image_quality', {}).get('near_black'):
            report['visual_verification'] = 'unknown_post_action_RGB_near_black'
        else:
            report['visual_verification'] = 'pending_image_review_not_automatically_confirmed'
        (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(folder/'report.json'), **report}, indent=2))
    if 'error' in report:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
