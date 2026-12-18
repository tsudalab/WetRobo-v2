"""Bounded post-cleanup encoder/image sampling; last checked 2026-10-13.

Read-only callbacks only. Preserve the first state, then compare readings at
least 0.2 s apart and bracket an image newer than the settled reading. Explicit
policy defaults match existing review bounds, not improved sensor accuracy.
The 2 s budget bounds polling/waits; hardware callback timeouts remain native.
"""
import copy
import math
import time


def _difference(a, b):
    qa, qb = a.get('q_rad'), b.get('q_rad')
    ga, gb = a.get('gripper_ratio'), b.get('gripper_ratio')
    if (not isinstance(qa, list) or not isinstance(qb, list) or len(qa) != len(qb) or
            not qa or any(not isinstance(v, (int, float)) or not math.isfinite(v)
                          for v in qa+qb+[ga, gb])):
        raise ValueError('Finite measured joints and aperture required for settling')
    return {'max_q_change_rad': max(abs(x-y) for x, y in zip(qa, qb)),
            'aperture_change_ratio': abs(ga-gb)}


def settled_observation(read_state, capture_image, *, timeout_s=2., interval_s=.2,
                        q_tolerance_rad=.0015, aperture_tolerance_ratio=.01,
                        clock=time.monotonic, wall_clock=time.time, sleep=time.sleep):
    """Return preserved initial/final state and bounded outcome evidence, no motion."""
    if not 0 < interval_s <= timeout_s <= 2:
        raise ValueError('Settling must use a positive polling interval and at most 2 seconds')
    started = clock()
    result = {'after_at_executor_return': None, 'after': None,
              'settled_observation': {'settled': False, 'samples': [], 'comparisons': [],
                  'policy': {'timeout_s': timeout_s, 'interval_s': interval_s,
                             'q_tolerance_rad': q_tolerance_rad,
                             'aperture_tolerance_ratio': aperture_tolerance_ratio},
                  'hardware_actions': False}}
    record = result['settled_observation']

    def sample():
        state = read_state()
        _difference(state, state)
        row = {'at_s': wall_clock(), 'elapsed_s': clock()-started, 'state': copy.deepcopy(state)}
        record['samples'].append(row)
        result['after'] = copy.deepcopy(state)
        return row

    def stable(a, b):
        change = _difference(a['state'], b['state'])
        record['comparisons'].append(change)
        return (change['max_q_change_rad'] <= q_tolerance_rad and
                change['aperture_change_ratio'] <= aperture_tolerance_ratio)

    def wait_interval():
        remaining = timeout_s-(clock()-started)
        if remaining < interval_s:
            return False
        sleep(interval_s)
        return True

    try:
        previous = sample()
        result['after_at_executor_return'] = copy.deepcopy(previous['state'])
        while wait_interval():
            candidate = sample()
            if not stable(previous, candidate):
                previous = candidate
                continue
            # Give the broker a publication cycle; a merely recent image can
            # precede this settled reading and is not accepted as final evidence.
            if not wait_interval():
                break
            image = capture_image()
            result['image_after'] = image
            final = sample()
            stamp = image.get('frame_unix_s')
            newer = (isinstance(stamp, (int, float)) and math.isfinite(stamp)
                     and candidate['at_s'] < stamp <= final['at_s'])
            if stable(candidate, final) and newer:
                record.update(settled=True, final_state_at_s=final['at_s'],
                              settled_reading_at_s=candidate['at_s'], image_at_s=stamp)
                break
            previous = final
        if not record['settled']:
            record['reason'] = 'No stable encoder/aperture bracket with a newer image within polling budget'
    except Exception as exc:
        record['error'] = f'{type(exc).__name__}: {exc}'
    record['elapsed_s'] = clock()-started
    result['post_action_frame_confirmed'] = record['settled']
    return result


def attach_settled_observation(report, arm, capture_image):
    """Preserve native errors and initial samples; attach final read-only evidence."""
    result = settled_observation(arm.state, capture_image)
    report.update(result)
    if not result['settled_observation']['settled']:
        report.setdefault('error', 'Post-cleanup state/image observation did not settle; execution is not retryable')
    return result
