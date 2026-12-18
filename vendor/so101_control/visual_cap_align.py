"""Local pink-cap alignment experiment; API only, no direct device access.

Uses measured probe motion to fit an image Jacobian. It never closes the jaws,
declares a grasp, clears STOP after a fault, or changes hardware protections.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np

from api_client import Arm


def cap_feature(path, reference):
    im = cv2.imread(str(path))
    if im is None:
        raise RuntimeError('Camera image cannot be read')
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    mask = (((hsv[:, :, 0] > 145) | (hsv[:, :, 0] < 12))
            & (hsv[:, :, 1] > 45) & (hsv[:, :, 2] > 65)).astype('uint8') * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if not (area > 500 and 20 < w < 250 and 15 < h < 250):
            continue
        if x < 4 or y < 4 or x + w > im.shape[1] - 4 or y + h > im.shape[0] - 4:
            continue
        distance = float(np.linalg.norm(centers[i] - reference))
        if distance < 150:
            candidates.append((distance, centers[i], int(w), int(area)))
    candidates.sort(key=lambda item: item[0])
    if not candidates or (len(candidates) > 1 and candidates[1][0] - candidates[0][0] < 25):
        raise RuntimeError('Pink cap lost, clipped, or ambiguous; no further motion')
    _, center, width, area = candidates[0]
    return np.r_[center, 100 * np.log(width)], {'center': center.tolist(),
                                             'width': width, 'area': area}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--key', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if not args.execute:
        parser.error('This experimental routine requires explicit --execute')
    arm = Arm()
    report = {'key': args.key, 'started_unix_s': time.time(), 'moves': []}
    reference = np.array([524., 129.])
    goal = np.array([320., 370., 100 * np.log(120.)])
    origin = None

    def observe():
        nonlocal reference
        view = arm.observe()
        feature, description = cap_feature(view['images']['wrist']['path'], reference)
        reference = feature[:2]
        point = np.array(view['state']['tip_model_m'])
        report.update(overview=view['overview'], feature=description,
                      state=view['state'])
        return point, feature

    def move(delta, key):
        state = arm.state()
        if state['stopped'] or state['active_job'] is not None:
            raise RuntimeError('STOP or another active job; not resuming automatically')
        current = np.array(state['tip_model_m'])
        delta = np.array(delta, dtype=float)
        if np.linalg.norm(delta) > .04501 or np.linalg.norm(current + delta - origin) > .18:
            raise RuntimeError('Image correction exceeds the reviewed region')
        if current[2] + delta[2] < .025:
            raise RuntimeError('Image correction would cross the hover floor')
        step = {'op': 'move_by', **dict(zip(('dx', 'dy', 'dz'), delta.tolist())),
                'keep_pitch': True, 'tip_floor_z_m': .015,
                'tolerance_m': .008, 'max_passes': 2}
        arm.preview(step)
        job = arm.run([step], idempotency_key=key)
        report['moves'].append({k: job.get(k) for k in ('id', 'status', 'elapsed_s', 'error')})
        if job['status'] != 'completed':
            raise RuntimeError('Motion did not complete; no automatic continuation')
        return observe()

    try:
        origin, feature = observe()
        point = origin.copy()
        ds, df = [], []
        # Lower first to leave wrist-flex travel for the horizontal probes.
        for i, delta in enumerate(([0, 0, -.020], [.012, 0, 0], [0, .012, 0])):
            p2, f2 = move(delta, f'{args.key}-probe-{i}')
            if np.linalg.norm(p2 - point) < .004:
                raise RuntimeError('Probe motion too small for a useful image model')
            ds.append(p2 - point)
            df.append(f2 - feature)
            point, feature = p2, f2
        displacement = np.column_stack(ds)
        if np.linalg.cond(displacement) > 30:
            raise RuntimeError('Measured probes do not span three independent directions')
        jacobian = np.column_stack(df) @ np.linalg.inv(displacement)
        if np.linalg.cond(jacobian) > 100:
            raise RuntimeError('Image geometry is poorly conditioned')
        report['initial_jacobian'] = jacobian.tolist()
        for i in range(5):
            error = goal - feature
            if np.linalg.norm(error[:2]) < 22 and abs(error[2]) < 18:
                report['aligned'] = True
                break
            delta = np.linalg.lstsq(jacobian, error, rcond=None)[0]
            delta *= min(1., .045 / max(np.linalg.norm(delta), 1e-9))
            # Stop at the hover floor; never let visual error push through it.
            if delta[2] < 0 and point[2] + delta[2] < .025:
                delta *= max(0., (point[2] - .025) / -delta[2])
            if np.linalg.norm(delta) < .009:
                raise RuntimeError('Insufficient movement within the reviewed hover region')
            previous_error = np.linalg.norm(error)
            p2, f2 = move(delta, f'{args.key}-align-{i}')
            actual_delta = p2 - point
            if np.linalg.norm(goal - f2) > previous_error * 1.2:
                raise RuntimeError('Visual error increased; no further correction')
            if np.dot(actual_delta, actual_delta) > .00001:
                jacobian += np.outer(f2 - feature - jacobian @ actual_delta, actual_delta) / np.dot(actual_delta, actual_delta)
            point, feature = p2, f2
        else:
            report['aligned'] = False
    except Exception as exc:
        report.update(error=str(exc), aligned=False)
    finally:
        arm.stop('Local cap alignment ended; visual review before any grasp')
        view = arm.observe()
        report.update(overview=view['overview'], state=view['state'],
                      finished_unix_s=time.time())
        Path(args.output).write_text(json.dumps(report, indent=2))
        print(json.dumps({k: v for k, v in report.items() if k != 'state'}))


if __name__ == '__main__':
    main()
