"""Offline LK primitive audit on saved cap images, created 2026-10-12.

Measures feature survival, forward/backward error, coherent displacement and CPU
latency. No capture, GPU, hub imports or motion. Sparse saved frames cannot test
4 Hz tracking or stop latency. This is NOT a runtime movement/visibility gate.
"""
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image


def probe(rgb0, mask, rgb1):
    gray0, gray1 = [cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY) for rgb in (rgb0, rgb1)]
    points = cv2.goodFeaturesToTrack(gray0, maxCorners=80, qualityLevel=.02, minDistance=3, mask=mask.astype(np.uint8)*255)
    if points is None:
        return {'seed_features': 0, 'status': 'unknown_no_texture'}
    moved, status, error = cv2.calcOpticalFlowPyrLK(gray0, gray1, points, None, winSize=(15, 15), maxLevel=2)
    back, backward_status, _ = cv2.calcOpticalFlowPyrLK(gray1, gray0, moved, None, winSize=(15, 15), maxLevel=2)
    good = (status[:, 0] > 0) & (backward_status[:, 0] > 0) & (np.linalg.norm(back[:, 0]-points[:, 0], axis=1) < 1) & (error[:, 0] < 20)
    delta = moved[good, 0]-points[good, 0]
    if not len(delta):
        return {'seed_features': len(points), 'surviving_features': 0, 'status': 'unknown_lost'}
    median = np.median(delta, axis=0)
    coherent = np.linalg.norm(delta-median, axis=1) < 1.5
    a = points[good, 0][coherent]
    b = moved[good, 0][coherent]
    return {'seed_features': len(points), 'surviving_features': int(good.sum()),
            'coherent_features': len(a), 'coherent_seed_spread_px_xy': np.ptp(a, axis=0).tolist() if len(a) else [],
            'median_flow_raw_pixels_xy': median.tolist(),
            'old_close_occluded_body_flow_rules_pass': bool(len(a) >= 6 and min(np.ptp(a, axis=0)) >= 10),
            'seed_points': a.tolist(), 'tracked_points': b.tolist(),
            'status': 'primitive_correspondences_not_visibility_or_identity_proof'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-run', type=Path, required=True)
    parser.add_argument('--new-run', type=Path, required=True)
    parser.add_argument('--occluded-image', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    old0, old1, new0, new1 = [dict(np.load(path, allow_pickle=False)) for path in
                           (args.old_run/'frame_0.npz', args.old_run/'frame_1.npz', args.new_run/'frame_0.npz', args.new_run/'frame_1.npz')]
    hidden = np.asarray(Image.open(args.occluded_image).convert('RGB'))
    cases = [('old_stationary_pair', old0, old1['rgb']), ('new_stationary_pair', new0, new1['rgb']),
             ('old_to_new_visible', old1, new1['rgb']), ('old_to_pregrasp_occluded', old1, hidden)]
    report = {'kind': 'saved_cap_LK_primitive_probe', 'camera_or_robot_calls': False, 'opencv_threads': 1,
              'opencv_version': cv2.__version__, 'cases': [],
              'limitation': 'Sparse frames, no continuous video; CPU primitive latency is not end-to-end tracking or stopping latency. Color/appearance/background/occlusion checks absent.'}
    for label, source, target in cases:
        times = []
        for repetition in range(12):
            begun = time.perf_counter()
            row = probe(source['rgb'], source['cap_mask'], target)
            elapsed = time.perf_counter()-begun
            if repetition >= 2:
                times.append(elapsed)
        row.update(case=label, cpu_median_ms=float(np.median(times)*1000), cpu_max_ms=max(times)*1000)
        report['cases'].append(row)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps([{k: v for k, v in row.items() if k not in ('seed_points', 'tracked_points')} for row in report['cases']], indent=2))


if __name__ == '__main__':
    main()
