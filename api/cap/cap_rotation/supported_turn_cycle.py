"""Compose reviewed turn, supported release and empty move; created 2026-10-22.

One resumable command owns file handoffs and cumulative stage results. A Python
reviewer(stage, result) callback can complete the same function call; without it,
return the actual images for review and resume this command. Never invent future
image judgments or replay an uncertain dispatch. No hardware constants stored.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

import turn_and_review as turning
from reviewed_vertical_move import reviewed_vertical_move, validate as validate_move

read, save = turning.read, turning.save


def snapshot(result):
    return (result.get('snapshot') or result.get('capture', {}).get('snapshot')
            or result.get('multiview', {}).get('snapshot'))


def validate_review(review, evidence, *, empty=False):
    """Bind an actual all-camera interpretation to the exact returned capture."""
    snap = snapshot(evidence)
    if not snap or review.get('views') != snap.get('source'):
        raise ValueError('Review must identify the exact returned views')
    views = read(snap['source'])
    frames = views.get('frames', [])
    if (not frames or not views.get('stationary') or
            set(review.get('reviewed_cameras', [])) != {f['camera'] for f in frames} or
            any(not 0 <= time.time()-f['frame_unix_s'] < 120 for f in frames)):
        raise ValueError('Fresh stationary all-camera review required')
    fields = ('empty_gripper', 'bottle_supported', 'whole_empty_sweep_clear') if empty else (
        'upright', 'base_on_table', 'stable', 'opening_sweep_clear')
    if not all(review.get(k) is True for k in fields) or not review.get('evidence', '').strip():
        raise ValueError('Explicit actual support/sweep evidence required')
    return views


def check_current(config, views, *, empty=False):
    """Refuse a changed review pose before planning another physical stage."""
    sys.path.insert(0, config['hub_root'])
    from hub.motion import Arm
    arm = Arm(views['after']['arm'])
    now = arm.state()
    if (max(abs(a-b) for a, b in zip(now['q_rad'], views['after']['q_rad'])) > .0015 or
            abs(now['gripper_ratio']-views['after']['gripper_ratio']) > .002):
        raise RuntimeError('Pose or aperture changed since image review')
    if empty and now['gripper_ratio'] < .9:
        raise RuntimeError('Empty open gripper required before empty move')


def release(config, views, review_path, output):
    """Delegate supported release and capture to the existing guarded adapter."""
    camera = read(config['grasp'])['camera']
    observation = next(f['observation'] for f in views['frames'] if f['camera'] == camera)
    script = Path(__file__).resolve().parents[2]/'carry/bottle_to_front/release_supported.py'
    with output.with_suffix('.log').open('x') as log:
        process = subprocess.run([sys.executable, str(script), '--hub-root', config['hub_root'],
            '--observation', observation, '--review', str(review_path), '--output', str(output),
            '--capture-all'], stdout=log, stderr=subprocess.STDOUT)
    receipt = output/'report.json'
    if not receipt.exists():
        raise RuntimeError(f'Release receipt absent; inspect {output.with_suffix(".log")} before recovery')
    result = read(receipt)
    result.update(receipt=str(receipt), returncode=process.returncode)
    if not result.get('after'):
        raise RuntimeError('Release completion unknown; do not replay')
    return result


def advance(run, *, session=None, turn_session=None, vertical_session=None, angle_deg=None, maximum_direction=None,
            turn_review=None, record_reviewed=False, release_review=None,
            empty_review=None, distance_m=None, toward_down_deg=0., yaw_deg=0., reviewer=None,
            grasp=None, views=None, attachment_motion=None, contact_labels=None, refresh=False):
    """Advance safe stages; return all verdicts, numbers and image links together."""
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    path = run/'cycle.json'
    with turning.session_lock(path):
        if path.exists():
            data = read(path)
            if any(v is not None for v in (turn_session, vertical_session, angle_deg, maximum_direction, turn_review,
                    distance_m, grasp, views, attachment_motion, contact_labels)) or record_reviewed:
                raise ValueError('Resume with only the new image review; configuration is already stored')
        else:
            common = read(session) if session else {}
            turn_session = turn_session or common.get('turn_session')
            vertical_session = vertical_session or common.get('vertical_session')
            if not turn_session or not vertical_session or distance_m is None:
                raise ValueError('New cycle needs turn session, vertical session and empty move distance')
            turn_state = read(turn_session)
            vertical_config = read(vertical_session)['config']
            grasp_receipt = read(grasp or turn_state['state']['grasp'])
            if (vertical_config['arm'] != grasp_receipt['arm'] or
                    Path(vertical_config['hub_root']).resolve() != Path(turn_state['config']['hub_root']).resolve()):
                raise ValueError('Both sessions must use the same arm and hub')
            validate_move(dict(hub_root=vertical_config['hub_root'], arm=vertical_config['arm'],
                camera=vertical_config.get('camera', grasp_receipt['camera']), motion_phase='empty_free',
                distance_m=distance_m, toward_down_deg=toward_down_deg, yaw_deg=yaw_deg,
                lateral_delta=vertical_config.get('lateral_delta',[0.,0.,0.]),
                planning_margin_m=vertical_config.get('planning_margin_m',.02),
                scene_review='Configuration validation only; actual review required before dispatch'))
            if turn_state.get('inflight'):
                raise RuntimeError('Turn dispatch unresolved')
            wants_turn = angle_deg is not None or maximum_direction is not None
            if angle_deg is not None and maximum_direction is not None:
                raise ValueError('Choose angle or maximum direction')
            if maximum_direction is not None and (type(maximum_direction) is not int or maximum_direction not in (-1,1)):
                raise ValueError('Maximum direction must be -1 or 1')
            if (wants_turn or record_reviewed) and not turn_review:
                raise ValueError('Actual turn/credit review required')
            if wants_turn and record_reviewed:
                raise ValueError('Choose turn or record-reviewed')
            data = dict(status='source', stages={}, config=dict(
                turn_session=str(turn_session), vertical_session=str(vertical_session),
                hub_root=turn_state['config']['hub_root'], grasp=str(grasp or turn_state['state']['grasp']),
                angle_deg=angle_deg, maximum_direction=maximum_direction, turn_review=str(turn_review) if turn_review else None,
                record_reviewed=record_reviewed, distance_m=distance_m,
                toward_down_deg=toward_down_deg, yaw_deg=yaw_deg,
                turn_options={k:str(v) for k,v in dict(grasp=grasp,views=views,attachment_motion=attachment_motion).items() if v is not None}),
                created_s=time.time())
            if contact_labels is not None:
                data['config']['turn_options']['contact_labels'] = contact_labels
            save(path, data)
        if data.get('inflight'):
            raise RuntimeError('Cycle dispatch unresolved; inspect receipts before recovery')
        config = data['config']
        if refresh:
            stage={'needs_support_review':'support','needs_empty_review':'empty'}.get(data['status'])
            if stage is None:raise ValueError('Refresh requires an idle image-review boundary')
            evidence=turning.observe(config['turn_session'],output=run/('refresh-'+str(time.time_ns())))
            data.setdefault('review_evidence',{})[stage]=evidence
            save(path,data);return data

        def dispatch(stage, action):
            data['inflight'] = dict(stage=stage, started_s=time.time())
            save(path, data)
            start = time.monotonic()
            result = action()  # Unexpected interruption keeps the durable marker.
            data['stages'][stage] = dict(result=result, elapsed_s=time.monotonic()-start)
            # Keep intent until result AND next stage are committed atomically.
            save(path, data)
            return result

        def finish(status):
            data['status'] = status
            data.pop('inflight', None)
            data['elapsed_wall_s'] = time.time()-data['created_s']
            save(path, data)

        def reviewed(stage, supplied, evidence):
            if supplied is not None:
                return read(supplied) if isinstance(supplied, (str, Path)) else supplied
            return reviewer(stage, evidence) if reviewer else None

        if data['status'] == 'source':
            def source():
                if config['angle_deg'] is not None or config.get('maximum_direction') is not None:
                    return turning.turn(config['turn_session'], angle_deg=config['angle_deg'],
                        maximum_direction=config.get('maximum_direction'),
                        review=config['turn_review'], output=run/'turn', **config.get('turn_options', {}))
                if config['record_reviewed']:
                    return turning.record_reviewed(config['turn_session'], config['turn_review'])
                return turning.observe(config['turn_session'], output=run/'before-release')
            result = dispatch('source', source)
            if read(config['turn_session']).get('inflight'):
                data.update(status='source_unresolved', inflight={'stage': 'source'})
                save(path, data)
                return data
            finish('needs_support_review')

        if data['status'] == 'needs_support_review':
            evidence = data.get('review_evidence',{}).get('support',data['stages']['source']['result'])
            review = reviewed('support', release_review, evidence)
            if review is None:
                return data
            views = validate_review(review, evidence)
            check_current(config, views)
            review_path = run/'support-review.json'
            save(review_path, review)
            # Review/accounting and release share this call, but unreviewed motion
            # cannot be silently credited or forgotten before detaching the bottle.
            state = read(config['turn_session'])
            if state.get('journey_pending'):
                started = time.monotonic()
                accounting = turning.record_reviewed(config['turn_session'], review_path)
                data['stages']['accounting'] = dict(result=accounting, elapsed_s=time.monotonic()-started)
                save(path, data)
            if review.get('empty_gripper') is True and views['after']['gripper_ratio'] >= .9:
                # An already-open empty gripper needs no repeated endpoint command.
                # This branch is before dispatch and never clears a native fault.
                result = dict(status='already_open_verified', motion_commanded=False,
                              after=views['after'], multiview=views)
                data['stages']['release'] = dict(result=result, elapsed_s=0.)
            else:
                result = dispatch('release', lambda: release(config, views, review_path, run/'release'))
            finish('release_failed' if result.get('error') or result.get('returncode') or
                result['after'].get('gripper_ratio', 0) < .9 else 'needs_empty_review')

        if data['status'] == 'needs_empty_review':
            evidence = data.get('review_evidence',{}).get('empty',data['stages']['release']['result'])
            review = reviewed('empty', empty_review, evidence)
            if review is None:
                return data
            views = validate_review(review, evidence, empty=True)
            check_current(config, views, empty=True)
            save(run/'empty-review.json', review)
            result = dispatch('empty_move', lambda: reviewed_vertical_move(
                config['vertical_session'], distance_m=config['distance_m'],
                toward_down_deg=config['toward_down_deg'], yaw_deg=config['yaw_deg'],
                motion_phase='empty_free', scene_review=review['evidence'], output=str(run/'empty-move')))
            if result.get('motion_outcome_unknown'):
                data['status'] = 'empty_move_stopped'
                save(path, data)
            else:
                finish('needs_final_image_review' if result.get('status') == 'needs_image_review' else 'empty_move_stopped')
        data['elapsed_wall_s'] = time.time()-data['created_s']
        save(path, data)
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    for name in ('session', 'turn-session', 'vertical-session', 'turn-review', 'release-review',
                 'empty-review', 'grasp', 'views', 'attachment-motion'):
        parser.add_argument('--'+name, type=Path)
    parser.add_argument('--contact-label', dest='contact_labels', action='append')
    goal = parser.add_mutually_exclusive_group()
    goal.add_argument('--angle-deg', type=float)
    goal.add_argument('--maximum-direction', type=int, choices=(-1,1))
    parser.add_argument('--record-reviewed', action='store_true')
    parser.add_argument('--distance-m', type=float)
    parser.add_argument('--toward-down-deg', type=float, default=0.)
    parser.add_argument('--yaw-deg', type=float, default=0.)
    parser.add_argument('--refresh',action='store_true')
    print(json.dumps(advance(**vars(parser.parse_args()))))


if __name__ == '__main__':
    main()
