"""Compare an observed finger line with an observed face plane in camera space.

Added 2026-10-24 after the operator identified the circular cap FRONT face.
find_api found measure_body_plane and observed depth alignment; reuse the former's
plane estimator and hub.vision's depth APIs. No extrinsics, Arm or motion needed.
An occluded fingertip is null, never inferred from the other finger or a model.
"""
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

from grasp_alignment import validate_selection_source, _points

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'microscope/camera_near_flask'))
from measure_body_plane import fit_observed_plane


def line_plane_angle(points, normal):
    """Acute line-to-plane angle: zero is parallel, ninety is perpendicular."""
    points, normal = np.asarray(points, float), np.asarray(normal, float)
    if points.shape != (2, 3) or normal.shape != (3,):
        raise ValueError('Expected two 3D points and one plane normal')
    direction = points[1]-points[0]
    denominator = np.linalg.norm(direction)*np.linalg.norm(normal)
    if denominator == 0 or not np.isfinite(denominator):
        raise ValueError('Distinct finite points and nonzero normal required')
    return float(np.degrees(np.arcsin(np.clip(abs(direction@normal)/denominator, 0, 1))))


def load_observed_frame(observation, image, vision):
    """Load one retained RGB-D exposure, verifying the selected raster matches."""
    observation = Path(observation)
    meta = json.loads((observation/'report.json').read_text())
    with np.load(observation/'frame.npz') as data:
        rgb, depth, intrinsics = data['rgb'], data['depth'], data['intrinsics']
    if not np.array_equal(np.asarray(Image.open(image).convert('RGB')), rgb):
        raise ValueError('Selected image differs from the retained RGB-D frame')
    h, w = rgb.shape[:2]
    dh, dw = depth.shape
    return vision.Frame(meta['camera'], rgb, depth, *intrinsics, w/dw, h/dh, meta['frame_s'])


def selected_surface(frame, polygon, vision):
    """Sample only native depth cells whose RGB centres lie in the polygon."""
    h, w = frame.rgb.shape[:2]
    mask = Image.new('1', (w, h))
    ImageDraw.Draw(mask).polygon([tuple(p) for p in polygon], fill=1)
    rr, cc = np.indices(frame.depth.shape)
    u = np.rint((cc+.5)*frame.scale_x-.5).astype(int)
    v = np.rint((rr+.5)*frame.scale_y-.5).astype(int)
    inside = (u>=0)&(u<w)&(v>=0)&(v<h)
    selected = np.zeros_like(inside)
    selected[inside] = np.asarray(mask)[v[inside], u[inside]]
    rows, cols = np.nonzero(selected & vision.valid_depth(frame.depth))
    return vision.backproject(frame, rows, cols), int(selected.sum())


def measure_face_plane(image, observation, selection, output, *, vision=None,
                       tolerance_deg=None, min_points=12, residual_floor_m=.003,
                       mad_multiplier=3., tip_window_px=1):
    """Return surface fit, visible tip depths and line/plane angle or unknown.

    face_polygon selects the interior of the requested physical face; fingers
    are two corresponding observed points or null where hidden. No command or
    alignment certification is implied. Fit tolerances are named estimators.
    """
    if vision is None:
        from hub import vision
    if tolerance_deg is not None and not 0 <= tolerance_deg <= 90:
        raise ValueError('Reporting tolerance must be in [0,90]')
    if tip_window_px < 0 or int(tip_window_px) != tip_window_px:
        raise ValueError('Tip depth window must be a nonnegative integer')
    image, output = Path(image), Path(output)
    raw = image.read_bytes()
    digest, size, fmt, space = validate_selection_source(raw, selection)
    for key in ('target_id', 'face_landmark'):
        if not isinstance(selection.get(key), str) or not selection[key].strip():
            raise ValueError(f'{key} must identify the selected physical face')
    polygon = selection.get('face_polygon', [])
    if len(polygon) < 3:
        raise ValueError('Select at least three boundary points around the visible face interior')
    polygon = _points(polygon, len(polygon), size, space)
    fingers = selection.get('finger_points')
    if not isinstance(fingers, list) or len(fingers) != 2:
        raise ValueError('Two fingertip entries required; use null for an occluded tip')
    fingers = [None if p is None else _points([p], 1, size, space)[0] for p in fingers]
    frame = load_observed_frame(observation, image, vision)
    surface, selected_cells = selected_surface(frame, polygon, vision)
    report = dict(kind='camera_frame_line_plane_alignment', source_sha256=digest,
        camera=frame.camera, frame_s=frame.unix_s, target_id=selection['target_id'],
        selection=selection, selected_depth_cells=selected_cells, valid_depth_cells=len(surface),
        estimator_parameters=dict(min_points=min_points, residual_floor_m=residual_floor_m,
                                  mad_multiplier=mad_multiplier, tip_window_px=tip_window_px),
        plane=None, fingertips=[], line_plane_angle_deg=None, parallel_within_tolerance=None,
        parallel_tolerance_deg=tolerance_deg, alignment_verified=False, grasp_verified=False,
        hardware_motion=False, extrinsics_used=False,
        limitation='Selected opaque surfaces only. Fit residual is not normal accuracy. Occlusion, mixed depth, rim curvature and RGB-depth registration need review; no grasp or clearance verdict.')
    keep = np.zeros(len(surface), dtype=bool)
    try:
        report['plane'], keep = fit_observed_plane(surface, min_points=min_points,
            residual_floor_m=residual_floor_m, mad_multiplier=mad_multiplier)
    except ValueError as exc:
        report['plane_error'] = str(exc)
    for point in fingers:
        tip = dict(point_m=None, status='not_observed') if point is None else dict(
            vision.point_at(frame, *point, window=tip_window_px), status='selected_visible_surface')
        if point is not None:
            row, col = vision.rgb_to_depth_index(frame, *point)
            # Diagnostic support only; nearby/background cells do not replace
            # a missing tip measurement. Retain their native indices for review.
            r0, c0 = max(0,row-4), max(0,col-4)
            patch = frame.depth[r0:row+5,c0:col+5]
            tip['depth_support'] = dict(first_row=r0, first_col=c0,
                rgb_scale=[frame.scale_x,frame.scale_y],
                values_m=[[float(v) if np.isfinite(v) else None for v in line] for line in patch])
        report['fingertips'].append(tip)
    if report['plane'] and all(tip['point_m'] is not None for tip in report['fingertips']):
        angle = line_plane_angle([tip['point_m'] for tip in report['fingertips']],
                                 report['plane']['face_normal_camera'])
        report['line_plane_angle_deg'] = angle
        report['parallel_within_tolerance'] = None if tolerance_deg is None else angle <= tolerance_deg
    report['status'] = 'measured' if report['line_plane_angle_deg'] is not None else 'incomplete_observation'
    review = selection.get('approximately_parallel')
    evidence = selection.get('parallelism_evidence', '')
    if review is not None and (not isinstance(review, bool) or not isinstance(evidence, str) or not evidence.strip()):
        raise ValueError('Approximate parallelism review requires a boolean and its visual/operator evidence')
    report['approximately_parallel'] = review if all(p is not None for p in fingers) else None
    report['parallelism_evidence'] = evidence
    report['acceptance_basis'] = 'Exact-image visual/operator review; depth and angle are supporting measurements'
    output.mkdir(parents=True, exist_ok=False)
    (output/('source.jpg' if fmt == 'JPEG' else 'source.png')).write_bytes(raw)
    np.savez_compressed(output/'surface.npz', points_camera_m=surface, inliers=keep)
    review = Image.open(image).convert('RGB')
    draw = ImageDraw.Draw(review)
    draw.polygon([tuple(p) for p in polygon], outline='cyan', width=1)
    for label, point in zip(('P', 'Q'), fingers):
        if point is not None:
            u, v = point
            draw.ellipse((u-2,v-2,u+2,v+2), outline='yellow', width=1)
            draw.text((u+3,v-8), label, fill='yellow')
    if all(point is not None for point in fingers):
        draw.line([tuple(p) for p in fingers], fill='yellow', width=1)
    review.save(output/'review.png')
    report['artifacts'] = {name: str(output.resolve()/name) for name in
                           ('review.png', 'report.json', 'surface.npz')}
    (output/'report.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    return report
