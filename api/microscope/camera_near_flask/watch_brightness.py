"""Wait for fresh, sustained task-region brightness before visual review.

First used 2026-10-18. Thresholds are visibility hypotheses relative to an
operator-visible bright reference, not certified manipulation readiness.
No actuator commands: renewal preserves only an existing own lease. A stop,
lost lease, or unexpected arm/aperture change terminates monitoring.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image


def metrics(rgb, box):
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = np.rint(np.array(box) * [w, h, w, h]).astype(int)
    roi = rgb[y0:y1, x0:x1].astype(float)
    luminance = roi @ np.array([0.2126, 0.7152, 0.0722])
    return dict(median=float(np.median(luminance)),
                p75=float(np.quantile(luminance, .75)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--reference', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--arm', default='arm1')
    p.add_argument('--camera', default='side')
    p.add_argument('--box', type=float, nargs=4, required=True,
                   help='Reviewed upright normalized task region, excluding bright window')
    p.add_argument('--fraction', type=float, default=.65)
    p.add_argument('--stable-s', type=float, default=6)
    a = p.parse_args()
    if not (0 < a.fraction <= 1 and a.stable_s >= 3):
        raise ValueError('Invalid visibility threshold')
    if not (0 <= a.box[0] < a.box[2] <= 1 and 0 <= a.box[1] < a.box[3] <= 1):
        raise ValueError('Invalid reviewed image region')
    sys.path.insert(0, str(a.hub_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'calibrate/position_calibration'))
    from hub import identity, leases, vision
    from hub.motion import Arm
    from empirical_motion import save_observation
    from settling import wait_capture
    token = identity.load_token(a.arm)
    if not token:
        raise RuntimeError('Existing own lease required; never acquire/reset here')
    leases.renew(a.arm, token)
    arm = Arm(a.arm, token=token)
    initial = arm.state()
    reference = json.loads((a.reference / 'report.json').read_text())
    if reference['camera'] != a.camera:
        raise ValueError('Reference camera mismatch')
    rotation = reference['rotation_cw_deg']
    baseline = metrics(np.array(Image.open(a.reference / 'upright.png')), a.box)
    thresholds = {k: v * a.fraction for k, v in baseline.items()}
    a.output.mkdir(parents=True, exist_ok=False)
    config = dict(reference=str(a.reference), box=a.box, reference_metrics=baseline,
                  thresholds=thresholds, stable_s=a.stable_s,
                  threshold_status='visibility hypothesis; fresh visual review required',
                  motion_commanded=False, initial=initial)
    (a.output / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
    print(json.dumps(config), flush=True)
    stable = None
    last_frame = -1
    last_log = last_renew = time.monotonic()
    with (a.output / 'samples.jsonl').open('a', buffering=1) as log:
        while True:
            now = time.monotonic()
            state = arm.state()
            if (np.max(np.abs(np.array(state['q_rad']) - initial['q_rad'])) > .002
                    or abs(state['gripper_ratio'] - initial['gripper_ratio']) > .005):
                raise RuntimeError('Arm/aperture changed; terminate for review')
            if now - last_renew >= 60:
                leases.renew(a.arm, token)
                last_renew = now
            frame = vision.snapshot(a.camera)
            fresh = frame.age_s <= 1 and frame.unix_s > last_frame
            if fresh:
                upright = Image.fromarray(frame.rgb).rotate(-rotation, expand=True)
                measured = metrics(np.array(upright), a.box)
                good = all(measured[k] >= thresholds[k] for k in thresholds)
                last_frame = frame.unix_s
            else:
                measured, good = {}, False
            stable = (now if stable is None else stable) if good else None
            row = dict(time_s=time.time(), frame_s=frame.unix_s, fresh=fresh,
                       metrics=measured, bright=good,
                       stable_s=0 if stable is None else now-stable)
            log.write(json.dumps(row) + '\n')
            if now-last_log >= 30 or row['stable_s'] >= a.stable_s:
                print(json.dumps(row), flush=True)
                last_log = now
            if row['stable_s'] >= a.stable_s:
                before = arm.state()
                frame, settling = wait_capture(arm, a.camera)
                final = metrics(np.array(Image.fromarray(frame.rgb).rotate(-rotation, expand=True)), a.box)
                if not all(final[k] >= thresholds[k] for k in thresholds):
                    stable = None
                    continue
                report = save_observation(arm, a.camera, a.output/'ready_observation',
                                          a.hub_root, frame, settling, before, arm.state())
                (a.output/'ready.json').write_text(json.dumps(dict(
                    status='ready_for_visual_review', metrics=final,
                    observation=str(a.output/'ready_observation'),
                    frame_s=report['frame_s'], motion_commanded=False), indent=2)+'\n')
                print('READY_FOR_VISUAL_REVIEW', flush=True)
                return
            time.sleep(2)


if __name__ == '__main__':
    main()
