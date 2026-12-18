"""Conservative deterministic image evidence for a short, already executed lift.

Created 2026-10-13. No hardware, model service or LLM calls. A reviewed object
mask seeds sparse optical flow; forward/backward checks and dominant background
registration reject occlusion, lost identity and camera movement. Jaw telemetry
only supplies the expected displacement, never the success observation.
Single-camera co-motion is evidence, not metrological proof of support clearance.
This verifier does not authorize opening, placement, or subsequent arm motion.
"""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


def read_json(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rotate(image, clockwise):
    if clockwise not in (0, 90, 180, 270):
        raise ValueError('Unsupported image rotation')
    return np.ascontiguousarray(np.rot90(image, -(clockwise // 90)))


def flow(before, after, points):
    points = np.asarray(points, np.float32).reshape(-1, 1, 2)
    if not len(points):
        return points[:, 0], np.zeros(0, bool), np.empty(0)
    nxt, ok, error = cv2.calcOpticalFlowPyrLK(before, after, points, None,
        winSize=(15, 15), maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, .01))
    if nxt is None or ok is None or error is None or not np.isfinite(nxt).all():
        return points[:, 0], np.zeros(len(points), bool), np.full(len(points), np.inf)
    rev, back_ok, _ = cv2.calcOpticalFlowPyrLK(after, before, nxt, None,
        winSize=(15, 15), maxLevel=3)
    if rev is None or back_ok is None:
        return nxt[:, 0], np.zeros(len(points), bool), np.full(len(points), np.inf)
    fb = np.linalg.norm(rev[:, 0] - points[:, 0], axis=1)
    good = (ok[:, 0] != 0) & (back_ok[:, 0] != 0) & (fb <= 1.0)
    good &= error[:, 0] < 20
    good &= np.isfinite(nxt[:, 0]).all(axis=1) & np.isfinite(fb)
    return nxt[:, 0], good, fb


def background_check(before, after, exclusion_mask):
    mask = 255 - cv2.dilate(exclusion_mask, np.ones((61, 61), np.uint8))
    pts = cv2.goodFeaturesToTrack(before, 800, .015, 12, mask=mask)
    if pts is None or len(pts) < 40:
        return {'ok': False, 'reason': 'insufficient_background_features'}
    nxt, good, _ = flow(before, after, pts)
    p = pts[:, 0][good]
    if len(p) < 40:
        return {'ok': False, 'reason': 'insufficient_background_matches'}
    transform, inliers = cv2.estimateAffinePartial2D(p, nxt[good], method=cv2.RANSAC,
        ransacReprojThreshold=1.5)
    if transform is None:
        return {'ok': False, 'reason': 'background_registration_failed'}
    selected = inliers[:, 0].astype(bool)
    residual = np.linalg.norm(p @ transform[:, :2].T + transform[:, 2] - nxt[good], axis=1)
    h, w = before.shape
    corners = np.array([[0, 0], [w-1, 0], [0, h-1], [w-1, h-1]], float)
    corner_shift = np.max(np.linalg.norm(corners @ transform[:, :2].T + transform[:, 2] - corners, axis=1))
    result = {'matched': len(p), 'inliers': int(selected.sum()),
        'inlier_fraction': float(selected.mean()), 'median_residual_px': float(np.median(residual[selected])),
        'maximum_camera_shift_px': float(corner_shift)}
    result['ok'] = bool(selected.sum() >= 40 and selected.mean() >= .7 and
        result['median_residual_px'] <= 1.0 and corner_shift <= 2.0)
    return result


def classify(observed_delta, expected_delta, retained_fraction, background_ok,
             appearance_ok, minimum_points=6, point_count=0, spread_px=0):
    """Shared decision contract; policy thresholds are hypotheses, not fitted facts."""
    expected = np.asarray(expected_delta, float)
    observed = np.asarray(observed_delta, float)
    magnitude = float(np.linalg.norm(expected))
    reasons = []
    if not np.isfinite(np.r_[expected, observed, retained_fraction, spread_px, point_count]).all():
        return 'unknown', ['non_finite_visual_measurement']
    if not background_ok:
        reasons.append('background_not_stationary_or_registration_uncertain')
    if point_count < minimum_points or retained_fraction < .6:
        reasons.append('object_identity_or_visibility_insufficient')
    if not appearance_ok:
        reasons.append('object_appearance_not_preserved')
    if spread_px > 2:
        reasons.append('object_track_incoherent')
    if magnitude < 10:
        reasons.append('projected_lift_too_small_to_resolve')
    if reasons:
        return 'unknown', reasons
    if np.linalg.norm(observed-expected) <= 2 + .35*magnitude:
        return 'lift_confirmed', ['reviewed_target_features_follow_measured_lift']
    if np.linalg.norm(observed) <= 1 + .2*magnitude:
        return 'lift_failed', ['reviewed_target_features_remained_stationary_during_lift']
    return 'unknown', ['object_motion_matches_neither_lift_nor_stationary_hypothesis']


def verify(exemplar, observation, recording, lift_report, mask_key='cap_mask'):
    exemplar, observation, recording, lift_report = map(Path, (exemplar, observation, recording, lift_report))
    data = np.load(exemplar)
    obs, rec, lift = map(read_json, (observation, recording/'report.json', lift_report))
    cw = int(obs['display_rotation_cw'])
    rgb = rotate(data['rgb'], cw)
    mask = rotate(data[mask_key].astype(np.uint8)*255, cw)
    if obs['camera'] != rec['camera'] or obs['arm'] != lift['before']['arm']:
        raise ValueError('Observation, recording, and lift refer to different hardware')
    if lift.get('action') != 'retreat' or not lift.get('dispatch_attempted') or 'error' in lift:
        raise ValueError('A completed lift action report is required')
    if not (rec['started_unix_s'] <= lift['image_before']['frame_unix_s'] <=
            lift['image_after']['frame_unix_s'] <= rec['ended_unix_s'] + 2):
        raise ValueError('Lift image timestamps do not belong to this recording')
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    feature_mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
    seeds = cv2.goodFeaturesToTrack(gray, 80, .005, 2, mask=feature_mask, blockSize=3)
    source_count = 0 if seeds is None else len(seeds)
    result = {'schema': 'deterministic_visual_lift_v1', 'hardware_actions': False,
        'status': 'unknown', 'observed_lift': None, 'source_feature_count': source_count,
        'reviewed_mask_key': mask_key,
        'evidence': {str(p): sha(p) for p in (exemplar, observation, recording/'report.json', lift_report)},
        'limitations': ['Single-camera target co-motion; not independent depth clearance proof.',
            'Reviewed rigidly attached target mask required; transparent body is not tracked.',
            'Thresholds are conservative engineering hypotheses; no cross-lab validation.',
            'Does not certify support contact, release safety, or permission to move.']}
    if source_count < 6:
        result['reasons'] = ['insufficient_reviewed_object_features']
        return result
    entries = rec['frames']
    frames = [cv2.imread(str(recording/f['file'])) for f in entries]
    if not frames or any(f is None or f.shape[:2] != gray.shape for f in frames):
        raise ValueError('Missing or differently sized recording frames')
    for info in entries:
        if sha(recording/info['file']) != info['sha256']:
            raise ValueError('Recording hash mismatch')
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    bg = background_check(grays[0], grays[-1], mask)
    result['background'] = bg
    # Track the independently reviewed source into the first post-close frame.
    points, good, _ = flow(gray, grays[0], seeds)
    ids = np.flatnonzero(good)
    points = points[good]
    first_points = points.copy()
    initial_ids = ids.copy()
    initial_count = len(points)
    trace = []
    previous = grays[0]
    for index, frame in enumerate(grays[1:], 1):
        if len(points) == 0:
            break
        points_next, good, fb = flow(previous, frame, points)
        ids, points = ids[good], points_next[good]
        trace.append({'frame': index, 'remaining_features': len(points),
            'max_fb_error_px': float(max(fb[good], default=0))})
        previous = frame
    result['initial_visible_features'] = initial_count
    result['final_visible_features'] = len(points)
    result['trace'] = trace
    if len(points) < 6:
        result['reasons'] = ['object_identity_or_visibility_insufficient']
        return result
    first_lookup = {int(i): p for i, p in zip(initial_ids, first_points)}
    start = np.array([first_lookup[int(i)] for i in ids])
    delta = points-start
    measured = np.median(delta, axis=0)
    spread = float(np.median(np.linalg.norm(delta-measured, axis=1)))
    # Feature intensity remains an independent identity check after the flow.
    source_points = seeds[:, 0][ids]
    source_patches, final_patches = [], []
    for p, q in zip(source_points, points):
        source_patches.append(cv2.getRectSubPix(gray, (5, 5), tuple(map(float, p))).ravel())
        final_patches.append(cv2.getRectSubPix(grays[-1], (5, 5), tuple(map(float, q))).ravel())
    a, b = np.asarray(source_patches, float).ravel(), np.asarray(final_patches, float).ravel()
    correlation = float(np.corrcoef(a, b)[0, 1]) if min(a.std(), b.std()) > 2 else 0
    fx, fy, cx, cy = data['intrinsics']
    rotation, origin = data['camera_to_robot_rotation'], data['camera_origin_robot_m']
    target = np.array(obs['target_observations'][-1]['target_robot_m'])
    displacement = np.array(lift['jaw_after']['jaw_point_m'])-lift['jaw_before']['jaw_point_m']
    def project(xyz):
        x, y, z = rotation.T @ (xyz-origin)
        if z <= 0:
            raise ValueError('Target behind camera')
        u, v = fx*x/z+cx, fy*y/z+cy
        h, w = data['rgb'].shape[:2]
        return np.array([u, v]) if cw == 0 else np.array([h-1-v, u]) if cw == 90 else np.array([w-1-u, h-1-v]) if cw == 180 else np.array([v, w-1-u])
    expected = project(target+displacement)-project(target)
    status, reasons = classify(measured, expected, len(points)/source_count,
        bg['ok'], correlation >= .7, point_count=len(points), spread_px=spread)
    result.update(status=status, observed_lift={'lift_confirmed': True, 'lift_failed': False}.get(status),
        reasons=reasons, observed_target_delta_px=measured.tolist(), expected_lift_delta_px=expected.tolist(),
        retained_fraction=len(points)/source_count, track_spread_px=spread,
        appearance_correlation=correlation)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('exemplar', 'observation', 'recording', 'lift-report', 'output'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--mask-key', default='cap_mask',
                        help='Reviewed rigidly attached object region in exemplar NPZ')
    args = parser.parse_args()
    result = verify(args.exemplar, args.observation, args.recording, args.lift_report, args.mask_key)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'trace'}, indent=2))


if __name__ == '__main__':
    main()
