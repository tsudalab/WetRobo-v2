"""Read-only image-availability experiment; never authorizes robot motion.

Created 2026-10-09. Measures age, luminance, clipping and contrast on fresh broker
frames and archived RGB controls. Thresholds are provisional diagnostics for
obviously unusable frames, NOT calibrated object visibility or grasp confidence.
Last validated: results/observations.json and test_observation_gate.py.
"""
import argparse
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

from offline_probe import load_file


def assess(rgb, age_s, max_age_s=2.):
    rgb = np.asarray(rgb)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.size == 0:
        return dict(observation_usable=False, reasons=['invalid_rgb_shape'])
    if not np.isfinite(rgb).all() or rgb.min() < 0 or rgb.max() > 255:
        return dict(observation_usable=False, reasons=['invalid_rgb_values'])
    gray = rgb.astype(float) @ np.array([.2126, .7152, .0722])
    p01, p50, p99 = np.quantile(gray, [.01, .5, .99])
    reasons = []
    if not np.isfinite(age_s) or age_s < 0 or age_s > max_age_s:
        reasons.append('stale_or_invalid_timestamp')
    if p99 < 8:
        reasons.append('almost_black')
    if p01 > 247:
        reasons.append('almost_white')
    if p99 - p01 < 5:
        reasons.append('very_low_contrast')
    return dict(observation_usable=not reasons, reasons=reasons, age_s=float(age_s),
                luminance_p01=float(p01), luminance_p50=float(p50), luminance_p99=float(p99),
                note='Passing does not establish target visibility, calibration, or motion readiness')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--camera', action='append', default=[])
    parser.add_argument('--archive', action='append', type=Path, default=[])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    vision = load_file('readonly_vision_review', args.hub_root / 'hub/vision.py')
    rows = []
    for camera in args.camera:
        try:
            frame = vision.snapshot(camera)
            age = frame.age_s
            Image.fromarray(frame.rgb).save(args.output / f'{camera}.png')
            rows.append(dict(source=camera, kind='live_broker_read', captured_s=frame.unix_s,
                             **assess(frame.rgb, age)))
        except Exception as exc:
            rows.append(dict(source=camera, kind='live_broker_read', observation_usable=False,
                             reasons=['capture_failed'], error=str(exc)))
    for path in args.archive:
        rgb = np.asarray(Image.open(path).convert('RGB'))
        rows.append(dict(source=str(path), kind='archived_image_quality_control',
                         **assess(rgb, 0.)))
    report = dict(created_s=time.time(), motion_authorized=False, hardware_commands=0,
                  threshold_status='provisional; validate on separate lit/occluded frames tomorrow',
                  observations=rows)
    (args.output / 'observations.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
