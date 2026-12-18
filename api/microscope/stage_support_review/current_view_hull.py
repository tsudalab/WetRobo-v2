"""Bound a current object from reviewed simultaneous silhouettes, 2026-10-24.

Reuses capture, saved-frame loading and silhouette geometry. No rigid attachment
history, actuation, calibration editing or release authorization. Bounds are
conditional on complete outlines and accepted calibration, not certified error.
"""
import argparse
import itertools
import json
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.spatial import ConvexHull
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
for folder in ('carry/flask_cycles', 'see/molmo_er_grasp', 'cap/cap_rotation'):
    sys.path.insert(0, str(ROOT/folder))
from payload_visual_hull import silhouette_halfspaces, intersect_payload
from capture_views import capture_views
from triangulate_reviewed_point import captured_frames
from audit_support_envelope import planar_margins


def bounded_intersection(halfspaces):
    """Find finite bounds before reusing the existing convex intersection API."""
    spaces = np.asarray(halfspaces, float)
    bounds = []
    for axis in np.eye(3):
        ends = []
        for sign in (1, -1):
            fit = linprog(sign*axis, A_ub=spaces[:, :3], b_ub=-spaces[:, 3],
                          bounds=[(None, None)]*3, method='highs')
            if not fit.success:
                raise ValueError('Silhouettes have no finite common volume: '+fit.message)
            ends.append(float(fit.x@axis))
        bounds.append((ends[0]-1e-6, ends[1]+1e-6))
    prior = np.asarray(list(itertools.product(*bounds)))
    return intersect_payload(prior, spaces)[0]


def outline_spaces(frame, spec, basis, padding_px):
    """Convert a reviewed complete convex image envelope to robot halfspaces."""
    polygon = np.asarray(spec['polygon'], float)
    if (polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3
            or not np.isfinite(polygon).all() or np.any((polygon < 0) | (polygon > 1))):
        raise ValueError('Finite normalized polygon required')
    if spec.get('complete_object_enclosed') is not True or not spec.get('review', '').strip():
        raise ValueError('Explicit review of the whole object including hidden portions required')
    pixels = polygon*[frame.rgb.shape[1]-1, frame.rgb.shape[0]-1]
    # Convex hull of shifted vertices circumscribes the reviewed polygon.
    expanded = np.concatenate([pixels+[x, y] for x in (-padding_px, padding_px)
                              for y in (-padding_px, padding_px)])
    origin = basis[0]
    spaces = silhouette_halfspaces(expanded, [frame.fx, frame.fy, frame.cx, frame.cy],
        (basis[1:]-origin).T, origin, np.eye(3), np.zeros(3))
    return spaces, pixels


def support_footprint(vertices, surface, up):
    """Reuse planar margins on a current volume, with no old attachment transform."""
    vertices, surface, up = map(lambda x: np.asarray(x, float), (vertices, surface, up))
    if (vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 4
            or surface.ndim != 2 or surface.shape[1] != 3 or len(surface) < 3
            or up.shape != (3,) or not all(np.isfinite(x).all() for x in (vertices, surface, up))
            or np.linalg.norm(up) < 1e-8):
        raise ValueError('Finite current vertices, support polygon and vertical required')
    up = up/np.linalg.norm(up)
    heights = surface@up
    if np.ptp(heights) > 1e-6:
        raise ValueError('Support points must lie on one horizontal plane')
    tangent = np.eye(3)[np.argmin(abs(up))]
    tangent -= up*(tangent@up)
    tangent /= np.linalg.norm(tangent)
    basis = np.c_[tangent, np.cross(up, tangent)]
    margins = planar_margins(vertices@basis, surface@basis)
    gaps = vertices@up-float(heights.mean())
    footprint = vertices-gaps[:, None]*up
    return dict(minimum_whole_volume_margin_m=float(margins.min()),
        minimum_vertex_margin_m=margins.min(axis=1).tolist(),
        plane_gap_interval_m=[float(gaps.min()), float(gaps.max())],
        footprint_robot_m=footprint.tolist(), support_robot_m=surface.tolist(),
        release_authorized=False)


def project_support_review(vertices, frame, transform_basis, up, selection):
    """Project the current envelope onto explicitly measured height alternatives."""
    polygon = np.asarray(selection['polygon'], float)
    levels = np.asarray(selection['height_alternatives_m'], float)
    if (polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3
            or not np.isfinite(polygon).all() or np.any((polygon < 0) | (polygon > 1))
            or levels.ndim != 1 or not len(levels) or not np.isfinite(levels).all()
            or not selection.get('review') or not selection.get('evidence')):
        raise ValueError('Reviewed support polygon, measured height alternatives and evidence required')
    origin = transform_basis[0]
    rotation = (transform_basis[1:]-origin).T
    pixels = polygon*[frame.rgb.shape[1]-1, frame.rgb.shape[0]-1]
    rays = np.c_[(pixels[:, 0]-frame.cx)/frame.fx,
                 (pixels[:, 1]-frame.cy)/frame.fy, np.ones(len(pixels))]@rotation.T
    denominator = rays@up
    if np.any(abs(denominator) < 1e-8):
        raise ValueError('Support ray parallel to horizontal plane')
    image = Image.fromarray(frame.rgb)
    draw = ImageDraw.Draw(image)
    draw.polygon([tuple(p) for p in pixels], outline='yellow', width=2)
    rows = []
    for index, level in enumerate(levels):
        distance = (level-origin@up)/denominator
        if np.any(distance <= 0):
            raise ValueError('Support plane lies behind the camera')
        row = support_footprint(vertices, origin+distance[:, None]*rays, up)
        row['support_height_m'] = float(level)
        camera = (np.asarray(row['footprint_robot_m'])-origin)@rotation
        if np.any(camera[:, 2] <= 0):
            raise ValueError('Projected footprint behind camera')
        projected = camera[:, :2]/camera[:, 2, None]*[frame.fx, frame.fy]+[frame.cx, frame.cy]
        draw.polygon([tuple(p) for p in projected[ConvexHull(projected).vertices]],
                     outline=['cyan', 'orange'][index % 2], width=2)
        rows.append(row)
    return dict(alternatives=rows, selection=selection, release_authorized=False,
        limitation='Whole-volume gravity footprint conditional on outlines and measured '
            'height alternatives. Convex outer support boundary may include holes/fixtures. '
            'Not a base-contact footprint, stability or contact proof.'), image


def propose_centering(vertices, surfaces, up, *, margin_m=.005, max_translation_m=.12):
    """Minimize horizontal translation satisfying all reviewed outer boundaries.

    Read-only hypothesis, added 2026-10-24. A moving or pivoting object needs a
    new measurement; the solution proves neither reachability nor stable support.
    """
    if (not np.isfinite([margin_m, max_translation_m]).all() or margin_m < 0
            or max_translation_m <= 0 or not len(surfaces)):
        raise ValueError('Support alternatives and finite named bounds required')
    vertices, up = np.asarray(vertices, float), np.asarray(up, float)
    before = [support_footprint(vertices, surface, up) for surface in surfaces]
    up = up/np.linalg.norm(up)
    tangent = np.eye(3)[np.argmin(abs(up))]
    tangent -= up*(tangent@up)
    tangent /= np.linalg.norm(tangent)
    basis = np.c_[tangent, np.cross(up, tangent)]
    matrices, bounds = [], []
    for surface in surfaces:
        equations = ConvexHull(np.asarray(surface)@basis).equations
        normals, offsets = equations[:, :2], equations[:, 2]
        matrices.extend(normals)
        bounds.extend(-margin_m-offsets-np.max((vertices@basis)@normals.T, axis=0))
    matrix, bound = np.asarray(matrices), np.asarray(bounds)
    fit = minimize(lambda d: .5*float(d@d), np.zeros(2), jac=lambda d: d,
        constraints=[dict(type='ineq', fun=lambda d: bound-matrix@d,
                          jac=lambda d: -matrix)], method='SLSQP',
        options={'ftol': 1e-12, 'maxiter': 100})
    result = dict(status='centering_infeasible', motion_commanded=False,
        release_authorized=False, margin_m=margin_m, max_translation_m=max_translation_m,
        before_minimum_margins_m=[r['minimum_whole_volume_margin_m'] for r in before],
        limitation='Rigid translation hypothesis only; outer polygon may contain holes '
                   'and fixtures. Requires fresh path, image and support review.')
    if not fit.success or np.min(bound-matrix@fit.x) < -1e-8:
        return dict(result, reason=str(fit.message))
    delta = basis@fit.x
    after = [support_footprint(vertices+delta, surface, up) for surface in surfaces]
    result.update(status='needs_motion_review' if np.linalg.norm(delta) <= max_translation_m
                  else 'translation_limit_exceeded', delta_m=delta.tolist(),
        translation_m=float(np.linalg.norm(delta)),
        after_minimum_margins_m=[r['minimum_whole_volume_margin_m'] for r in after])
    return result


def centering_main():
    parser = argparse.ArgumentParser(description=propose_centering.__doc__)
    parser.add_argument('--hull', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--margin-m', type=float, default=.005)
    parser.add_argument('--max-translation-m', type=float, default=.12)
    args = parser.parse_args(sys.argv[2:])
    hull = json.loads(args.hull.read_text())
    result = propose_centering(hull['vertices_robot_m'],
        [row['support_robot_m'] for row in hull['support_projection']['alternatives']],
        hull['vertical'], margin_m=args.margin_m, max_translation_m=args.max_translation_m)
    result['source_hull'] = str(args.hull.resolve())
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(result))


def capture_current_hull(*, hub_root, arm, selections, output, padding_px=2.,
                         max_frame_age_s=5., max_frame_span_s=.5):
    """Capture once, intersect current outlines, and publish review overlays."""
    capture_views(hub_root=hub_root, arm=arm, output=Path(output).resolve())
    return measure_captured_hull(hub_root=hub_root, arm=arm, selections=selections,
        output=output, capture_report=Path(output).resolve()/'report.json',
        padding_px=padding_px, max_frame_age_s=max_frame_age_s,
        max_frame_span_s=max_frame_span_s)


def measure_captured_hull(*, hub_root, arm, selections, output, capture_report,
                          padding_px=2., max_frame_age_s=5., max_frame_span_s=.5):
    """Reuse the exact reviewed capture; never take replacement images or move."""
    if not np.isfinite(padding_px) or padding_px < 0:
        raise ValueError('Finite nonnegative pixel padding required')
    spec = json.loads(Path(selections).read_text())
    if len(spec['cameras']) < 2:
        raise ValueError('At least two registered camera outlines required')
    sys.path.insert(0, str(hub_root))
    from hub import vision, registry, identity
    from hub.motion import Arm
    output = Path(output).resolve()
    if (output/'hull.json').exists():
        raise FileExistsError('Existing hull result must not be overwritten')
    capture_report = Path(capture_report).resolve()
    captured = json.loads(capture_report.read_text())
    if captured['after']['arm'] != arm:
        raise ValueError('Capture arm does not match requested arm')
    frames = captured_frames(vision, capture_report, max_frame_age_s=max_frame_age_s,
                             max_frame_span_s=max_frame_span_s)
    output.mkdir(parents=True, exist_ok=True)
    spaces, overlays = [], []
    for camera, selection in spec['cameras'].items():
        frame = frames[camera]
        basis = vision.to_robot(camera, np.vstack([np.zeros(3), np.eye(3)]))
        planes, pixels = outline_spaces(frame, selection, basis, padding_px)
        spaces.extend(planes)
        image = Image.fromarray(frame.rgb)
        ImageDraw.Draw(image).polygon([tuple(p) for p in pixels], outline='magenta', width=2)
        name = f'current-hull-{output.name}-{camera}.png'
        image.save(output/name)
        image.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
        overlays.append(dict(camera=camera, image=str(output/name),
            url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'))
    vertices = bounded_intersection(spaces)
    up = np.asarray(Arm(arm).profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    result = dict(status='needs_outline_review', capture=str(capture_report),
        selections=spec, padding_px_hypothesis=padding_px, vertices_robot_m=vertices.tolist(),
        vertical=up.tolist(), height_interval_m=[float(min(vertices@up)), float(max(vertices@up))],
        images=overlays, motion_commanded=False, release_authorized=False,
        limitation='Current convex silhouettes and accepted transforms only. Complete-object '
            'enclosure must be checked on new overlays. No calibration uncertainty bound, '
            'contact identity, support-plane agreement or release certification.')
    if 'support' in spec:
        camera = spec['support']['camera']
        basis = vision.to_robot(camera, np.vstack([np.zeros(3), np.eye(3)]))
        audit, overlay = project_support_review(vertices, frames[camera], basis, up, spec['support'])
        name = f'current-support-{output.name}-{camera}.png'
        overlay.save(output/name)
        overlay.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
        audit['image'] = str(output/name)
        audit['url'] = f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'
        result['support_projection'] = audit
    (output/'hull.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'center':
        centering_main()
        raise SystemExit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root', 'arm', 'selections', 'output'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--padding-px', type=float, default=2.)
    parser.add_argument('--max-frame-age-s', type=float, default=5.)
    parser.add_argument('--max-frame-span-s', type=float, default=.5)
    print(json.dumps(capture_current_hull(**vars(parser.parse_args()))))
