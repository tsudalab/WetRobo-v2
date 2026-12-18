"""Guarded close or measured vertical retreat after a reviewed pregrasp.

Created 2026-10-11. Uses public gripper/Cartesian APIs and saves fresh before/after
images. An encoder opening different from empty is only a holding candidate;
the saved post-lift image must show the flask rising before success is claimed.
Never reopens the fingers at the table after an empty close.
"""
import argparse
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
    p.add_argument('--execute', action='store_true')
    p.add_argument('--include-gripper-fingers', action='store_true',
                   help='Recognize separately labelled robot fingers in the depth exclusion')
    p.add_argument('--close-duration-s', type=float, default=1.0,
                   help='Closing command ramp duration, separate from feedback settling (default: 1 second)')
    p.add_argument('--axis', nargs=3, type=float,
                   help='Explicit retreat tool direction; recomputes flange offset to preserve jaw lift')
    p.add_argument('--retreat-m',type=float,default=.05,
                   help='Measured relative lift, 30–100 mm; default 50 mm')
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
            report['path'] = clearance.check_path(arm, [goal], camera=obs['camera'],
                final_ignore=geometry_ignore, allow_table_contact=True, **support_options)
            if not report['path']['ok']:
                raise RuntimeError('Vertical retreat geometry refused; predicted animation saved')
            report['sweep'] = audit_sweep(arm, report['pose'], obs['camera'], True,
                geometry_ignore, folder, **support_options)
            if not report['sweep']['ok']:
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
        report['image_after'] = capture(obs['camera'], folder, args.action+'-after')
        if report['image_after']['image_quality']['near_black']:
            report['visual_verification'] = 'unknown_post_action_RGB_near_black'
        else:
            report['visual_verification'] = 'pending_image_review_not_automatically_confirmed'
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if guard is not None:
            report['contact_load'] = guard.report()
        report['after'] = arm.state()
        (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({'report': str(folder/'report.json'), **report}, indent=2))
    if 'error' in report:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
