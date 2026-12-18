"""Extract a held rack tube, seat it in another measured hole, and review release.

Reuse audit 2026-12-08: find_api selected this unit's seat/check_insertion and
see/rack-holes. This composition calls them, public Arm.move_path and the cap
unit's release. Coordinates, extraction distance and landmarks are run inputs.
Image reviews may return updated measurements for another seating attempt.
Physical validation is recorded in the run, never assumed by this module.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import right_capped_tube as tube


def lying_transfer_targets(frame, flange_m, held_middle_m, target_table_xy,
                           resting_height_m, clearance_m):
    """Translate a current measured attachment to a table point without turning.

    Centre height on support is an explicit measurement/hypothesis from caller.
    The flange-to-object offset belongs to this grasp, never to a previous run.
    """
    flange = np.asarray(flange_m, float)
    middle = np.asarray(held_middle_m, float)
    target = frame.robot(*target_table_xy, resting_height_m)
    placed = flange + target - middle
    height = max(float(frame.table(middle)[2]), resting_height_m + clearance_m)
    rise = height - float(frame.table(middle)[2])
    cruise = placed + (height-resting_height_m)*frame.up
    waypoints = ([flange+rise*frame.up] if rise > 0 else []) + [cruise]
    return dict(carry_m=[p.tolist() for p in waypoints], place_m=placed.tolist(),
                target_middle_m=target.tolist(), current_middle_m=middle.tolist(),
                attachment_offset_m=(flange-middle).tolist())


def carry_held_lying_to_table(config, output, review, *, dry_run=False):
    """Carry a verified held lying object, set it down, open and withdraw.

    Reuse audit 2026-12-08: find_api and carry/flask-cycles identified existing
    carry/place phases. This extends this unit's transfer composition by calling
    right_capped_tube.run(move/release), preserving current full orientation.
    Config: hub_root, arm, token, held_middle_m (current observation),
    target_table_xy, resting_height_m, clearance_m, retreat_m, open_ratio.
    review(label, report) supplies current image evidence and returns an action
    ('continue', 'release', or 'hold'); planned arrival alone never opens jaws.
    Physical validation: move_tube_20261208_codex, 10 mm final table error;
    requires image reviews, not an autonomous-transfer certification.
    """
    sys.path.insert(0, config['hub_root'])
    from hub.motion import Arm
    from hub.calibrate_tip import TableFrame
    arm = Arm(config['arm'], token=config['token'])
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    cfg = dict(config, verified_payload=True)
    report = dict(status='planning', phases={}, reviews={})
    report['targets'] = lying_transfer_targets(
        TableFrame(arm), arm.ee(), cfg['held_middle_m'], cfg['target_table_xy'],
        cfg['resting_height_m'], cfg['clearance_m'])
    tube.save(output/'report.json', report)
    for label, points in [('carried', report['targets']['carry_m']),
                          ('placed', [report['targets']['place_m']])]:
        row = tube.run(dict(cfg, waypoints_m=points), 'move', output/label, dry_run)
        report['phases'][label] = row
        tube.save(output/'report.json', report)
        if row.get('error'):
            report['status'] = 'motion_error'
            break
        if not dry_run:
            decision = review(label, report)
            report['reviews'][label] = decision
            tube.save(output/'report.json', report)
            expected = 'release' if label == 'placed' else 'continue'
            if decision.get('action') != expected:
                report['status'] = 'held_for_review'
                break
    else:
        if dry_run:
            report['status'] = 'preview_only'
            report['note'] = 'Plans use current state; execution replans each phase.'
        else:
            report['phases']['released'] = tube.run(cfg, 'release', output/'released')
            report['status'] = 'release_error' if report['phases']['released'].get('error') else 'released'
            tube.save(output/'report.json', report)
            report['reviews']['released'] = review('released', report)
    tube.save(output/'report.json', report)
    return report


def measure_transfer_landmarks(config, output):
    """Compose tip-in-cameras stereo picks and table reporting for rack handoffs.

    picks are normalized upright coordinates in the current image. Saves raw
    normalized points for seat/check_insertion and marked views for review.
    """
    sys.path[:0] = [config['hub_root'], str(Path(config['hub_root'])/'api/see/tip-in-cameras')]
    import tip_in_cameras as tic
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm
    from PIL import Image, ImageDraw
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    frames = tic.scene(config['cameras'])
    tf = TableFrame(Arm(config['arm']))
    report = {'measurements': {}, 'points': {}, 'images': []}
    if config.get('semantic_cap'):
        seed = config['semantic_cap']
        near = (tic.point_from_picks(config['arm'], seed['picks'], frames=frames, scale=1., on='upright')['point_m']
                if seed.get('picks') else (tf.robot(*seed['near_table'])
                if seed.get('near_table') else seed['near_m']))
        report['cap'] = tic.point_of(config['arm'], 'blue cap', near, frames=frames)
        if report['cap'].get('ok'):
            report['cap']['table_m'] = tf.table(report['cap']['point_m']).tolist()
            if config.get('reach'):
                sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'move/top-down-reach'))
                import top_down_reach
                reach = config['reach']
                grip_point = np.asarray(report['cap']['point_m']) - tf.up*reach['depth_m']
                report['top_down_reach'] = dict(
                    grip_point_m=grip_point.tolist(), depth_m=reach['depth_m'],
                    preview=top_down_reach.where(config['arm'], grip_point,
                                                lean_deg=reach.get('lean_deg', 0.)))
            if config.get('reference_cap'):
                before = json.loads(Path(config['reference_cap']).read_text())
                delta = np.asarray(report['cap']['point_m'])-before['point_m']
                report['cap_displacement_mm'] = float(np.linalg.norm(delta)*1000)
                report['cap_delta_robot_mm'] = (delta*1000).tolist()
                report['cap_delta_table_mm'] = ((tf.table(report['cap']['point_m'])-tf.table(before['point_m']))*1000).tolist()
    for name, picks in config['picks'].items():
        row = tic.point_from_picks(config['arm'], picks, frames=frames, scale=1., on='upright')
        row['table_m'] = tf.table(row['point_m']).tolist()
        report['measurements'][name] = row
        report['points'][name] = {}
        for c, uv in picks.items():
            raw = np.asarray(tic.to_sensor(c, frames[c], *uv, scale=1., on='upright'))
            report['points'][name][c] = (raw / np.array([frames[c].rgb.shape[1]-1, frames[c].rgb.shape[0]-1])).tolist()
    for c, f in frames.items():
        im = Image.fromarray(f.rgb); draw = ImageDraw.Draw(im)
        pixels = []
        for name, picks in config['picks'].items():
            if c not in picks: continue
            u, v = tic.to_sensor(c, f, *picks[c], scale=1., on='upright')
            pixels.append((u,v))
            draw.ellipse((u-4,v-4,u+4,v+4), outline='lime', width=2)
            draw.text((u+5,v), name, fill='red')
        if report.get('cap', {}).get('ok'):
            u,v = report['cap']['cameras'][c]['pixel']
            pixels.append((u,v))
            draw.ellipse((u-5,v-5,u+5,v+5), outline='lime', width=2)
            draw.text((u+6,v), '50 mL cap', fill='red')
        path=output/f'{c}-marked.png'; im.save(path); report['images'].append(str(path))
        if pixels:
            xy=np.asarray(pixels); lo=np.maximum(0,xy.min(0)-35); hi=np.minimum(im.size,xy.max(0)+35)
            crop=im.crop(tuple(lo)+tuple(hi)).rotate(-tic._rotation(c), expand=True)
            crop.resize((crop.width*3,crop.height*3)).save(output/f'{c}-detail.png')
    m = report['measurements']
    if 'hole' in m:
        report['hole'] = {**config.get('hole', {}), 'centre_m': m['hole']['point_m'], 'up': tf.up.tolist(),
                          'deck_height_mm': m['hole']['table_m'][2]*1000}
        if 'rim_a' in m and 'rim_b' in m:
            report['hole']['dia_mm'] = float(np.linalg.norm(np.asarray(m['rim_a']['point_m'])-m['rim_b']['point_m'])*1000)
    if 'held_top' in m and 'held_tip' in m:
        report['length_mm'] = float(np.linalg.norm(np.asarray(m['held_top']['point_m'])-m['held_tip']['point_m'])*1000)
        report['insertion_body_direction'] = (np.asarray(m['held_tip']['point_m'])-m['held_top']['point_m']).tolist()
    hole = report.get('hole', config.get('hole'))
    length = report.get('length_mm', config.get('length_mm'))
    if hole and 'held_top' in m and ('held_tip' in m or (length and 'held_body' in m)):
        check = tube.insertion_from_measurements(dict(config, hole=hole, length_mm=length), m)
        report['insertion'] = check['insertion']
        report['insertion_axis_point'] = check['insertion_axis_point']
    tube.save(output/'measurements.json', report)
    return report


def label_the_lift(arm, cfg, report, *, held=None, label_source='lift'):
    """Say how this grasp ended in the lab's labelled set of wrist pictures (grasp/wrist-grasp-outcome).

    The close that made this grasp was written down with the jaws' width alone as its label; the lift is
    the first word on it that owes the width nothing, so it is the label a held-versus-empty classifier
    can be trained on (labowner's reader, under the 2026-12-08 tube video: make the classifier from the
    wrist pictures of the times it held and the times it did not). `cfg['grasp_record']` is the id
    grip_cap returned at that close; without one the picture of the pads under load is written down on
    its own. `held=None` reads the aperture after the lift the way hub/motion.py reads it at a close;
    the image review's own answer arrives as held=True/False with label_source='image review'.

    Measurement only. Nothing here stops, repeats or refuses a motion, and report['holding'] is left as
    it was: a width after a lift is evidence, not a verdict.
    """
    try:
        sys.path.insert(0, str(Path(cfg['hub_root'])/'api/grasp/wrist-grasp-outcome'))
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent/'grasp/wrist-grasp-outcome'))
        import grip_cap
        import wrist_grasp_outcome as outcome
        aperture = float(arm.gripper())
        if held is None:
            empty = float((arm.profile.get('gripper') or {}).get('empty_closed_ratio', .0014))
            held = aperture > empty + .05
        facts = dict(gripper_ratio=aperture, rise_mm=report.get('rise_mm'),
                     change_ratio=(report.get('holding') or {}).get('change_ratio'))
        picture = grip_cap.wrist_picture(arm, 'after-lift')
        record = cfg.get('grasp_record')
        if record:
            record = outcome.confirm(record, held=bool(held), label_source=label_source, arm=arm.name,
                                     pictures={'after-lift': picture}, **facts)
        elif picture:
            record = outcome.note(arm.name, {'after-lift': picture}, held=bool(held),
                                  label_source=label_source, unit=Path(__file__).resolve().parent, **facts)
        return {'record': record, 'held': bool(held), 'label_source': label_source,
                'wrist_after_lift': picture} if record else {}
    except Exception as exc:                        # noqa: BLE001 - the carry never waits on its own records
        return {'why': f'{type(exc).__name__}: {str(exc)[:160]}'}


def transfer_held_tube(arm, config, output, review, *, dry_run=False):
    """Lift a verified cap grasp, call measured seating, then review insertion.

    review(label, receipt) returns config updates selected from fresh images.
    At seated it supplies current measurements (held_top plus held_tip, or
    held_body with length_mm), or image points for check_insertion to measure.
    Only this seated review's measurements are reused, never pre-carry ones.
    At checked it chooses release or retry. Extraction reads the aperture; it
    does not close an already verified grasp again. Retain the original close
    receipt for holding_something and review the carried object in the images.
    Existing guards remain in lower APIs.
    """
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    cfg = dict(config)
    sys.path.insert(0, str(Path(cfg['hub_root'])/'api/cap/grip-cap-from-above'))
    import grip_cap
    up = -np.asarray(arm.down_axis())
    start = np.asarray(arm.ee())
    goal = start + up * cfg['extraction_m']
    report = dict(start_m=start.tolist(), extraction_goal_m=goal.tolist(), rounds=[])
    if dry_run:
        report['plan'] = arm.plan_path([goal], preserve_rotation=True)
        report['next'] = 'Fresh held-tube and destination measurements feed seat after extraction.'
        tube.save(output/'report.json', report)
        return report
    report['gripper_before_ratio'] = float(arm.gripper())
    with arm.attached_payload() as monitor:
        report['lift'] = arm.move_path([goal], preserve_rotation=True, duration_s=cfg.get('duration_s', 5.))
        report['rise_mm'] = float((np.asarray(arm.ee())-start)@up*1000)
        aperture = float(arm.gripper())
        report['holding'] = dict(gripper_ratio=aperture,
            change_ratio=aperture-report['gripper_before_ratio'],
            source='read-only aperture; original close and current images establish attachment')
        report['wrist_outcome'] = label_the_lift(arm, cfg, report)
        tube.save(output/'report.json', report)
        cfg.update(review('lifted', report))
        if cfg.get('held') is not None:             # the reviewer looked at the images and said so
            report['wrist_outcome'] = label_the_lift(arm, cfg, report, held=bool(cfg['held']),
                                                     label_source='image review')
            tube.save(output/'report.json', report)
        while True:
            folder = output / ('seat%02d' % (len(report['rounds'])+1))
            folder.mkdir()
            row = {'seat': tube.seat(arm, cfg, folder, up)}
            report['rounds'].append(row)
            tube.save(output/'report.json', report)
            seated_review = review('seated', row)
            cfg.update(seated_review)
            check_dir = folder/'insertion'
            check_dir.mkdir()
            row['check'] = (tube.insertion_from_measurements(cfg, seated_review['measurements'])
                            if seated_review.get('measurements') else tube.check_insertion(cfg, check_dir))
            tube.save(check_dir/'check.json', row['check'])
            tube.save(output/'report.json', report)
            decision = review('checked', row)
            row['review_decision'] = decision
            cfg.update(decision)
            if decision.get('action') == 'release':
                break
            if decision.get('action') != 'retry':
                report['status'] = 'held_for_review'
                tube.save(output/'report.json', report)
                return report
    report['attachment'] = monitor.report()
    report['release'] = grip_cap.release(arm, up_m=cfg.get('retreat_m', .05))
    report['status'] = 'released'
    tube.save(output/'report.json', report)
    review('released', report)
    return report


def measure_and_plan(config, output):
    """Measure current landmarks, then call the existing phase planner once.

    Reuse audit 2026-12-09: find_api found this transfer unit and its lower
    right_capped_tube planners. Bind named measurements into planner arguments;
    all following phases are previews, never actuator commands.
    """
    output = Path(output)
    preceding = None
    if config.get('before_phase'):
        prior = config['before_phase']
        preceding = tube.run(prior['config'], prior['phase'], output/'before', True)
    measured = measure_transfer_landmarks(config, output/'measurement')
    planning = config['planning']
    phase = planning['phase']
    trial = dict(planning['config'])
    if planning.get('use_transfer_measurements', phase in ('seat', 'check_insertion')):
        for key in ('points', 'hole', 'length_mm', 'insertion_body_direction'):
            if key in measured:
                trial[key] = measured[key]
    for argument, landmark in planning.get('bindings', {}).items():
        trial[argument] = measured['measurements'][landmark]['point_m']
    if planning.get('use_tube_axis'):
        trial['body_direction'] = measured['insertion_body_direction']
    tube.save(output/'planned_config.json', trial)
    preview = (tube.preview_yaws(trial, output/'planning') if phase == 'preview_yaws'
               else tube.preview_approaches(trial, output/'planning') if phase == 'preview_approaches'
               else tube.insertion_from_measurements(trial, measured['measurements'])
               if phase == 'check_insertion'
               else tube.run(trial, phase, output/'planning', True))
    result = dict(before=preceding, measurement=measured, planning=preview, motion_commanded=False)
    tube.save(output/'report.json', result)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--measure-only', action='store_true')
    p.add_argument('--measure-plan', action='store_true')
    p.add_argument('--table', action='store_true', help='Carry a held lying body to target_table_xy')
    args = p.parse_args()
    config = json.loads(args.config.read_text())
    if args.measure_plan:
        result = measure_and_plan(config, args.output)
        print(json.dumps(result), flush=True)
        return
    if args.measure_only:
        result = measure_transfer_landmarks(config, args.output)
        print(json.dumps({k:v for k,v in result.items() if k not in ('points','images')}), flush=True)
        return
    sys.path.insert(0, config['hub_root'])
    from hub.motion import Arm
    def review(label, receipt):
        print(json.dumps({'review': label, 'report': str(args.output/'report.json'),
                          'rise_mm': receipt.get('rise_mm'),
                          'insertion': receipt.get('check', {}).get('insertion')}), flush=True)
        print('Supply JSON update path after current MCP image review:', flush=True)
        return json.loads(Path(input().strip()).read_text())
    result = (carry_held_lying_to_table(config, args.output, review, dry_run=args.dry_run)
              if args.table else transfer_held_tube(Arm(config['arm']), config, args.output, review, dry_run=args.dry_run))
    print(json.dumps({'status': result.get('status'), 'report': str(args.output/'report.json')}), flush=True)


if __name__ == '__main__':
    main()
