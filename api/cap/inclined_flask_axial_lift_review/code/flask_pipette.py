"""Compose reviewed flask standing, cap phases and a marked pipette return.

Reuse audit 2026-12-11: find_api and the preceding two flask trials selected
right_capped_tube/microtube_transfer for body handling and measured points,
NativeCapPhases for cap actions, and hub.routes for retracing. This runner
only orders those calls and saves their receipts; no new motion guard or IK.
2026-12-11: body lifting, relocation, righting and independent standing worked
under visual review. Cap removal failed; pipette mark/return remain untried.
Run inputs, including all positions, are explicit; saved poses are evidence,
not reusable destinations. Native receipts need review between dependent phases.
Snapshots/review use the existing reviewed_phase.js tool-host wrapper.

Answering "why did it fail?" (Slack, under the 2026-12-11 video): the cap was
turned once, -59.05 of the several hundred degrees a threaded cap needs, and
the run then lifted; the flask hung from its still-threaded cap. Nothing in the
report said how much of the opening angle had been applied, so every phase
receipt looked successful. Every phase now carries `cap_rotation`: degrees
turned, degrees left, strokes nobody compared against the body, and each arm's
grip-width trend. It records and reports only -- it refuses no turn, lift or
release. 2026-12-11, asked in the same thread ("全てのキャップ回すタスクでそうして"):
the accounting itself moved to `cap/cap_rotation/cap_rotation_ledger.py`, which
every cap-turning API now shares; this runner calls it and hands its native cap
phases the same ledger path, so one task keeps one record.
2026-12-11, same thread, on when to lift: 「今後、閉める場合は逆に、もういいかなと
思ったら一回持ち上げてみる。それまでは持ち上げずにその場で回す」. Put
`cap_operation` ('open' or 'close') in the config and every phase's
`cap_rotation.lift` says which case this run is in: while closing, turn in place
and do not lift until the turning says the cap may be home, then lift once and
let the flask answer -- it is closed only if the body comes up with the cap
(`judge_ready` / `record_lift` on the ledger, run as a step by
`threaded_cap.close_cap`). Opening keeps its per-stroke lift.
2026-12-11, same thread, the opening cycle itself: 「開ける: その場で少し回す→
掴んだまま上げる→上がらなかったら元の位置に戻る→開いて戻す→つかみなおす。
カメラの確認はもちろんいつもする」. With `cap_operation: 'open'` every phase's
`cap_rotation.lift.cycle` carries those five steps and `look_every_cycle`, and
the opening advice names any lift that went unreviewed. Run the cycle through
`threaded_cap.open_cap` (its `LoopAdapter.open_lift_test` lifts, reviews the
pictures on every stroke, loaded or not, and sets the cap back down by its
measured rise) rather than dispatching a single `native` turn and a lift here,
which is what this runner did on 2026-12-11.
2026-12-11, same thread, on where the body was held: 「あと全体的に胴体を持つ位置が
ちょっと上すぎると思う」. It was: `jaw_target` took the standing flask 40 mm below
its cap, which on a cap measured 85 mm above the table is 45 mm up -- past half
the body, on the shoulder. `jaw_target` now asks `body_hold.body_hold` for the
height, as a share of the body's own measured top (`body_grip_fraction`,
0.3 by default, so about 26 mm here), and the step's `body_hold` record says in
millimetres where it put the fingers. `body_grip_height_m` (explicit measured
height) and the old `body_below_cap_m` still work and are reported with the
share of the body they land on.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3]/'cap/cap_rotation'))
sys.path.append(str(Path(__file__).resolve().parent))
import body_hold
import cap_rotation_ledger as ledger_api


def save(path, value):
    path.write_text(json.dumps(value, indent=2, default=lambda v:
        v.tolist() if hasattr(v, 'tolist') else str(v)))


def ledger_path(config, output):
    """One cumulative cap-rotation record per task, shared by its phase runs.

    Each phase is its own `--output` directory, so the ledger lives beside them
    (the task folder) or at an explicit `cap_rotation_ledger` path.
    """
    return ledger_api.ledger_path(config, Path(output).parent)


def record_rotation(path, receipt, cfg, run_id, phase=''):
    """Add this phase's measured angles and grip widths to the task ledger."""
    return ledger_api.record_receipt(path, receipt, cfg, run_id, phase)


def phase_config(config, step):
    """Resolve the current measured cap and upright-flask approach defaults."""
    cfg = dict(config, **step.get('config', {}))
    phase = step['phase']
    if (phase.startswith('cap_') or phase == 'aim_by_eye') and 'cap_report' in cfg:
        cfg['cap_m'] = json.loads(Path(cfg['cap_report']).read_text())['points']['cap']['point_m']
    if phase == 'cap_hover':
        # Standing first made a vertical approach possible. Relocate a distant
        # flask rather than silently selecting a different lean for its neck.
        cfg.setdefault('lean_deg', 0.)
    return cfg


def run(config, output, dry_run=False):
    root = Path(config['hub_root'])
    workspace = Path(__file__).resolve().parents[3]
    sys.path[:0] = [str(root), str(workspace/'carry/right-bottle-from-reviewed-cap'),
                   str(workspace/'cap/supported-cap-loop/scripts')]
    import microtube_transfer
    import right_capped_tube
    import native_cap_phases
    from hub import routes
    from hub.motion import Arm
    from hub.calibrate_tip import TableFrame
    import numpy as np
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    result = {'dry_run': dry_run, 'steps': [], 'hardware_verified': False}
    for index, step in enumerate(config['steps']):
        cfg = phase_config(config, step)
        if cfg.get('side_radial') and step['phase'] == 'approach':
            arm = Arm(cfg['arm'], token=cfg['token'])
            frame = TableFrame(arm)
            target = np.asarray(cfg['cap_m'])
            radial = target-frame.origin
            radial -= frame.up*(radial@frame.up)
            radial /= np.linalg.norm(radial)
            cfg.update(body_direction=radial.tolist(), approach_tool_axis=radial.tolist(),
                       cap_m=(target-radial*cfg.get('side_standoff_m', 0.)).tolist(),
                       grasp_reference='mounted_y')
        if 'jaw_table_m' in cfg:
            arm = Arm(cfg['arm'], token=cfg['token'])
            cfg['jaw_m'] = TableFrame(arm).robot(*cfg['jaw_table_m']).tolist()
        folder = output/f'{index:02d}-{step["phase"]}'
        phase = step['phase']
        row = {'phase': phase, 'arm': cfg['arm'], 'dispatch': 'pending'}
        result['steps'].append(row)
        save(output/'report.json', result)
        if phase == 'prepare_retrieval':
            measured = json.loads(Path(cfg['points_report']).read_text())['points']
            arm = Arm(cfg['arm'], token=cfg['token'])
            frame = TableFrame(arm)
            cap = np.array(measured['cap']['point_m'])
            bottom = np.array(measured['bottom']['point_m'])
            jaw = cap + cfg['body_fraction'] * (bottom-cap)
            # How far up the lying body the fingers close, against its own
            # measured top: `jaw_height_m` is still used as given, and the
            # receipt now says what share of the object that is (2026-12-11
            # Slack). Omit it to take the low default share instead.
            top = max(float(frame.table(cap)[2]), float(frame.table(bottom)[2]))
            hold = body_hold.body_hold(top, height_m=cfg.get('jaw_height_m'),
                                       fraction=cfg.get('body_grip_fraction'))
            row['body_hold'] = dict(hold, says=body_hold.sentence(hold))
            jaw += frame.up * (hold['height_above_support_m']-frame.table(jaw)[2])
            radial = jaw-frame.origin
            radial -= frame.up * (radial@frame.up)
            radial /= np.linalg.norm(radial)
            if cfg.get('tilt_along_body'):
                radial = cap-bottom
                radial -= frame.up * (radial@frame.up)
                radial /= np.linalg.norm(radial)
            tilt = np.deg2rad(cfg['retrieval_tilt_deg'])
            axis = radial*np.sin(tilt)-frame.up*np.cos(tilt)
            hover = dict(cfg, cap_m=(jaw+frame.up*cfg['hover_height_m']).tolist(),
                body_direction=(bottom-cap).tolist(), approach_tool_axis=axis.tolist(),
                hover_m=0, grasp_reference='mounted_y')
            right_capped_tube.save(output/'retrieval_hover.json', hover)
            right_capped_tube.save(output/'retrieval_grasp.json', dict(hover, cap_m=jaw.tolist()))
            receipt = right_capped_tube.run(hover, 'approach', folder, True)
            receipt['source_body_jaw_m'] = jaw.tolist()
        elif phase == 'table_translate':
            frame_arm = cfg.get('delta_frame_arm', cfg['arm'])
            arm = Arm(frame_arm, token=cfg.get('delta_frame_token', cfg['token']))
            frame = TableFrame(arm)
            forward, left, height = cfg['table_delta_m']
            delta = forward*frame.forward + left*frame.left + height*frame.up
            if frame_arm != cfg['arm']:
                import top_down_reach as reach
                delta = reach.arm_to_arm(frame_arm, cfg['arm'])['transform'][:3, :3] @ delta
            receipt = microtube_transfer.run(dict(cfg, delta_m=delta.tolist()), 'translate', folder, dry_run)
        elif phase == 'aim_by_eye':
            sys.path.insert(0, str(root/'api/see/tip-in-cameras'))
            import tip_in_cameras as tic
            arm = Arm(cfg['arm'], token=cfg['token'])
            folder.mkdir(parents=True, exist_ok=False)
            target = cfg.get('aim_point_m')
            if target is None:
                target = np.asarray(cfg['cap_m']) + TableFrame(arm).up * cfg['aim_above_cap_m']
            receipt = tic.toward_by_eye(arm, target, cameras=cfg['cameras'], save_to=folder)
            save(folder/'report.json', receipt)
        elif phase in ('tip_target', 'jaw_target'):
            from hub.clearance import jaw_point
            arm = Arm(cfg['arm'], token=cfg['token'])
            geometry = jaw_point(arm)
            key = 'jaw_tip_m' if phase == 'tip_target' else 'jaw_point_m'
            if phase == 'jaw_target' and 'cap_report' in cfg:
                # Where to take the standing body: a share of its own measured
                # height, low on it, not a drop below the cap (see body_hold).
                cap = json.loads(Path(cfg['cap_report']).read_text())['points']['cap']['point_m']
                frame = TableFrame(arm)
                top = frame.table(np.asarray(cap))[2]
                hold = body_hold.body_hold(top, fraction=cfg.get('body_grip_fraction'),
                                           height_m=cfg.get('body_grip_height_m'),
                                           below_top_m=cfg.get('body_below_cap_m'))
                row['body_hold'] = dict(hold, says=body_hold.sentence(hold))
                target = np.asarray(cap) + frame.up*(hold['height_above_support_m']-top)
            else:
                target = np.asarray(cfg[phase+'_m'])
            if 'target_table_height_m' in cfg:
                frame = TableFrame(arm)
                target += frame.up*(cfg['target_table_height_m']-frame.table(target)[2])
            goal = arm.ee() + target - np.asarray(geometry[key])
            receipt = right_capped_tube.run(dict(cfg, goal_m=goal.tolist()), 'correct', folder, dry_run)
        elif phase == 'native':
            # Hand the native phases this task's ledger, not their own folder's:
            # one opening is one record, whichever API dispatched its strokes.
            receipt = native_cap_phases.run(
                dict(cfg, cap_rotation_ledger=str(ledger_path(cfg, output))),
                step['actions'], folder, dry_run)
        elif phase == 'mark' and dry_run:
            receipt = {'planned_mark': cfg['mark_name']}
        elif phase == 'back':
            # Only route phases need a mark store. The mark phase delegates
            # its identical setting to microtube_transfer; use the same store.
            if cfg.get('marks_dir'):
                routes.MARKS = Path(cfg['marks_dir'])
            receipt = {'planned_mark': 'pipette_pick'} if dry_run else routes.back(
                Arm(cfg['arm'], token=cfg['token']), 'pipette_pick')
        elif phase == 'preview_yaws':
            receipt = right_capped_tube.preview_yaws(cfg, folder)
        else:
            receipt = microtube_transfer.run(cfg, phase, folder, dry_run)
        row.update(dispatch='returned', result=receipt)
        # Carry the cumulative cap rotation into every later phase, so a lift or
        # a release shows how much of the opening angle has actually been turned.
        ledger = ledger_path(cfg, output)
        if dry_run:
            if ledger.exists():
                row['cap_rotation'] = json.loads(ledger.read_text()).get('summary')
        elif phase == 'native' or ledger.exists() or 'close' in phase or phase == 'grip':
            row['cap_rotation'] = record_rotation(ledger, receipt, cfg, output.name, phase)
        save(output/'report.json', result)
    return result


def summary(row):
    """Keep complete native receipts on disk and expose their actual verdicts."""
    value = row['result']
    if not isinstance(value, dict):
        return value
    if row['phase'] == 'native':
        import native_cap_phases
        return native_cap_phases.console_report(value, '')
    return value.get('execution_summary', value)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    receipt = run(json.loads(Path(args.config).read_text()), args.output, args.dry_run)
    print(json.dumps({'report': str(Path(args.output)/'report.json'),
        'steps': [{'phase': row['phase'], 'arm': row['arm'],
                   'summary': summary(row),
                   **({'cap_rotation': row['cap_rotation']} if 'cap_rotation' in row else {}),
                   **({'body_hold': row['body_hold']['says']} if 'body_hold' in row else {})}
                  for row in receipt['steps']]}, default=lambda v:
        v.tolist() if hasattr(v, 'tolist') else str(v)))
