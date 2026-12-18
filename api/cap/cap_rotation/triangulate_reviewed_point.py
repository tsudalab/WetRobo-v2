"""Compare depth and two-view rays for a reviewed object point, 2026-10-21.

Uses accepted camera transforms unchanged. This measures target correspondence,
not camera calibration; visibly different landmarks must not be paired.

Reuse audit 2026-11-07: this worktree file extends the existing
api/cap/cap_rotation/triangulate_reviewed_point.py; its ray solver is
unchanged. Also inspected see/molmo_er_grasp/capture_views.py: it already
calls this triangulator for ordinary multiview snapshots, but does not load native
open/close recordings. find_api returned calibrate_mount_run.record_mount and
actual-moving-finger-review. Accept their saved RGB-D frame arrays here so the
existing triangulation can measure an explicitly selected aperture phase without
repeating the open/close motion. The mount estimate is not adopted. Retain source
pose drift and timestamps; an archived point is not a current pose observation.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw


def mount_frames(vision, record, index):
    """Load one explicit frame index from the existing native mount recording."""
    source = json.loads(Path(record).read_text())
    frames = {}
    for camera, row in source['cameras'].items():
        with np.load(row['data'], allow_pickle=False) as data:
            rgb, depth = data[f'rgb_{index}'], data[f'depth_{index}']
            stamp = float(data['frame_times'][index])
            frames[camera] = vision.Frame(camera, rgb, depth, *data['intrinsics'],
                *data['depth_scale'], stamp)
    return frames, {key: source.get(key) for key in
                    ('before', 'after', 'max_joint_change_rad', 'error')}


def captured_frames(vision, capture_report, *, max_frame_age_s, max_frame_span_s):
    """Load the exact RGB/depth pairs saved by hub.multiview, never recapture."""
    capture = json.loads(Path(capture_report).read_text())
    if capture.get('stationary') is not True:
        raise ValueError('Stationary arm capture required')
    rows = capture['frames']
    stamps = [r['frame_unix_s'] for r in rows]
    if not stamps or max(stamps)-min(stamps) > max_frame_span_s:
        raise ValueError('Captured frames exceed timestamp-span limit')
    frames = {}
    for row in rows:
        name = row['camera']
        if name in frames:
            raise ValueError('Duplicate captured camera')
        folder = Path(row['observation'])
        observation = json.loads((folder/'report.json').read_text())
        if observation['camera'] != name or observation['frame_s'] != row['frame_unix_s']:
            raise ValueError('Captured frame metadata mismatch')
        with np.load(folder/'frame.npz', allow_pickle=False) as data:
            rgb, depth = data['rgb'], data['depth']
            frame = vision.Frame(name, rgb, depth, *data['intrinsics'],
                rgb.shape[1]/depth.shape[1], rgb.shape[0]/depth.shape[0], observation['frame_s'])
        if not 0 <= frame.age_s <= max_frame_age_s:
            raise ValueError('Captured frame expired')
        frames[name] = frame
    return frames


def triangulate_reviewed_point(*, hub_root, selections, output, ray_tolerance_m=.005,
                               capture_report=None, max_frame_age_s=1.,
                               max_frame_span_s=.5, max_condition_number=100.,
                               mount_record=None, mount_frame_index=None, arm=None):
    """Measure corresponding reviewed landmarks using accepted transforms unchanged."""
    if not 0 < ray_tolerance_m <= .01:
        raise ValueError('Ray tolerance must be positive and at most10mm')
    if not all(np.isfinite(v) and v > 0 for v in
               (max_frame_age_s, max_frame_span_s, max_condition_number)):
        raise ValueError('Finite positive evidence thresholds required')
    sys.path.insert(0, str(hub_root))
    from hub import vision
    spec = json.loads(Path(selections).read_text())
    if len(spec['cameras']) < 2:
        raise ValueError('At least two reviewed views required')
    if mount_record is not None and (capture_report is not None or mount_frame_index is None):
        raise ValueError('Mount recording requires an explicit frame index and no capture report')
    if mount_record is None and mount_frame_index is not None:
        raise ValueError('Mount frame index requires a mount recording')
    saved = (captured_frames(vision, capture_report, max_frame_age_s=max_frame_age_s,
                            max_frame_span_s=max_frame_span_s) if capture_report else None)
    mount_evidence = None
    if mount_record is not None:
        saved, mount_evidence = mount_frames(vision, mount_record, mount_frame_index)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    rows, origins, directions, frames, images = [], [], [], [], []
    for camera, selection in spec['cameras'].items():
        uv_norm = np.asarray(selection['point'], float)
        if (uv_norm.shape != (2,) or not np.isfinite(uv_norm).all()
                or np.any((uv_norm < 0) | (uv_norm > 1)) or not selection['review'].strip()):
            raise ValueError('Reviewed normalized raw-image landmark required')
        f = saved[camera] if saved is not None else vision.snapshot(camera)
        if not 0 <= f.age_s <= max_frame_age_s:
            raise RuntimeError('Fresh camera frame required')
        uv = uv_norm * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
        ray = np.array([(uv[0]-f.cx)/f.fx, (uv[1]-f.cy)/f.fy, 1.])
        ends = vision.to_robot(camera, np.array([np.zeros(3), ray]), arm=arm)
        direction = ends[1]-ends[0]
        direction /= np.linalg.norm(direction)
        origins.append(ends[0]); directions.append(direction)
        row = dict(camera=camera, frame_s=f.unix_s, pixel=uv.tolist(), review=selection['review'],
                   intrinsics=[f.fx, f.fy, f.cx, f.cy], ray_origin=ends[0].tolist(), ray_direction=direction.tolist())
        row['depth_windows'] = []
        for window in (0, 1, 2):
            depth = vision.point_at(f, *uv, window=window)
            if depth['point_m'] is not None:
                depth['point_robot_m'] = vision.to_robot(camera, np.array([depth['point_m']]), arm=arm)[0].tolist()
            row['depth_windows'].append(dict(window=window, **depth))
        rows.append(row); frames.append(f)
        raw = output/f'{camera}-raw.png'
        Image.fromarray(f.rgb).save(raw)
        images.append(str(raw))
    if max(f.unix_s for f in frames)-min(f.unix_s for f in frames) > max_frame_span_s:
        raise ValueError('Selected frames exceed timestamp-span limit')
    projectors = [np.eye(3)-np.outer(d, d) for d in directions]
    matrix = sum(projectors)
    point = np.linalg.solve(matrix, sum(m@o for m, o in zip(projectors, origins)))
    residuals = [float(np.linalg.norm(m@(point-o))) for m, o in zip(projectors, origins)]
    report = dict(kind='reviewed_multiview_point_hypothesis', arm=arm, selections=spec, views=rows,
                  point_robot_m=point.tolist(), ray_distance_m=residuals,
                  condition_number=float(np.linalg.cond(matrix)), created_s=time.time(),
                  calibration_changed=False, motion_commanded=False, images=images,
                  capture_report=None if capture_report is None else str(capture_report),
                  frames_reused=saved is not None,
                  limitation='Manual landmark correspondence and accepted transforms; not independent physical accuracy certification')
    if mount_record is not None:
        report.update(mount_record=str(mount_record), mount_frame_index=mount_frame_index,
                      mount_pose_evidence=mount_evidence)
    report['ray_tolerance_m'] = ray_tolerance_m
    report['coarse_hover_only'] = ray_tolerance_m > .005
    report['max_condition_number'] = max_condition_number
    report['usable_candidate'] = bool(max(residuals) < ray_tolerance_m and np.linalg.cond(matrix) < max_condition_number
                                      and all((point-o)@d > 0 for o, d in zip(origins, directions)))
    for row, f, residual in zip(rows, frames, residuals):
        image = Image.fromarray(f.rgb)
        draw = ImageDraw.Draw(image)
        u, v = row['pixel']
        draw.ellipse((u-6, v-6, u+6, v+6), outline='red', width=2)
        draw.text((8, 8), f'Reviewed landmark; ray residual {residual*1000:.1f} mm', fill='red')
        reviewed = output/f'{f.camera}-review.png'
        image.save(reviewed)
        images.append(str(reviewed))
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', help='Use this arm’s accepted transform in every camera')
    p.add_argument('--selections', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--ray-tolerance-m', type=float, default=.005,
                   help='Reviewed ray tolerance, at most10mm; above5mm is coarse-hover evidence only')
    p.add_argument('--capture-report', type=Path, help='Use exact saved multiview frames, without recapture')
    p.add_argument('--mount-record', type=Path, help='Use an existing calibrate_mount_run report without motion')
    p.add_argument('--mount-frame-index', type=int, help='Explicit saved aperture-phase frame index')
    p.add_argument('--max-frame-age-s', type=float, default=1.)
    p.add_argument('--max-frame-span-s', type=float, default=.5)
    p.add_argument('--max-condition-number', type=float, default=100.)
    a = p.parse_args()
    print(json.dumps(triangulate_reviewed_point(**vars(a)), indent=2))


if __name__ == '__main__':
    main()
