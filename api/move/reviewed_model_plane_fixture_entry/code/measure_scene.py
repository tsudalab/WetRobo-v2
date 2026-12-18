"""Measure reviewed RGB points through the accepted camera reference.

Created 2026-10-19. Depth surface identity must be reviewed; transparent body
depth is not assumed to be the bottle. This read-only tool never moves an arm.

Reuse audit, 2026-10-24: hub.vision already supplies point_at, table_plane and
to_robot; all remain imported calls here. The window_px option only forwards
point_at's existing window argument for small reviewed opaque landmarks.
locate adds segmentation/mask measurements, whereas this existing helper records
multiple named point samples and their overlay in one result. point-tool-down
and grasp_target address robot pointing/jaw geometry, not RGB sample identity.
No depth estimator, camera transform or motion implementation is duplicated.

Reuse audit 2026-10-25: search565 found hub.vision and existing image/plane
workflows. Point specifications may now supply {"pixel": [u,v], "height_m": h}
to call hub.vision.ray_to_plane at a declared height above the measured table.
This extends the existing named-point result, retaining the original depth
observation and labelling the projection as a hypothesis. No transform is fitted.

Reuse audit2026-10-29: find_api found model_scene.project_part_outline and
vision.ray_to_plane. A selection may provide model_plane={completion,
scene_report,part}; call model_scene.part_plane_in_camera and the native ray
API rather than re-fitting a table plane. This handles a dark stage and a table
pixel whose depth belongs to an unrelated surface, without new motion gates.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

from types import SimpleNamespace


def project_height_point(vision, frame, plane, u, v, height_m):
    """Delegate ray intersection to hub.vision; height is a caller hypothesis."""
    if plane is None or not np.isfinite(height_m):
        raise ValueError('Measured table plane and finite height hypothesis required')
    elevated = dict(plane, offset_m=plane['offset_m']-float(height_m))
    return dict(pixel=[float(u), float(v)],
        point_m=vision.ray_to_plane(frame, elevated, float(u), float(v)),
        frame='camera', method='ray_plane_height_hypothesis',
        height_hypothesis_m=float(height_m), table_plane_camera=plane)


def project_model_part_point(vision, frame, specification, u, v):
    """Project a current RGB selection onto an explicitly supplied model part."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'microscope_free_space'))
    from model_scene import part_plane_in_camera
    evidence = part_plane_in_camera(vision, frame.camera, **specification)
    return dict(pixel=[float(u), float(v)],
        point_m=vision.ray_to_plane(frame, evidence['plane'], float(u), float(v)),
        frame='camera', method='ray_reviewed_model_plane', model_plane=evidence)


def project_model_region_centre(vision, frame, specification, pixels):
    """Centre reviewed opposite edges or an outline after metric projection.

    Reuse audit 2026-10-29: find_api returned model_scene and clearance. Neither
    selects a metric centre from current RGB boundaries. Call the existing plane
    projection; two points denote opposite boundaries, three or more an ordered
    planar polygon. Perspective pixel averages are deliberately not used.
    This is a target hypothesis, not proof of support (a centre may be a hole).
    """
    rows = [project_model_part_point(vision, frame, specification, *p) for p in pixels]
    vertices = np.asarray([r['point_m'] for r in rows], float)
    if len(vertices) < 2 or vertices.shape != (len(pixels), 3) or not np.isfinite(vertices).all():
        raise ValueError('At least two finite projected boundary points required')
    if len(vertices) == 2:
        centre = vertices.mean(axis=0)
        method = 'opposite_boundary_midpoint_on_model_plane'
    else:
        origin = vertices[0]
        normal = np.asarray(rows[0]['model_plane']['plane']['normal'])
        weights = np.cross(vertices[1:-1]-origin, vertices[2:]-origin) @ normal
        if weights.sum() == 0:
            raise ValueError('Outline has zero signed area')
        centre = (weights[:, None]*(origin+vertices[1:-1]+vertices[2:])/3).sum(axis=0)/weights.sum()
        method = 'polygon_area_centroid_on_model_plane'
    pixel = [frame.fx*centre[0]/centre[2]+frame.cx, frame.fy*centre[1]/centre[2]+frame.cy]
    return dict(pixel=pixel, point_m=centre.tolist(), frame='camera', method=method,
        boundary_pixels=np.asarray(pixels).tolist(), boundary_camera_m=vertices.tolist(),
        model_plane=rows[0]['model_plane'],
        interpretation='Current RGB boundary centre on reviewed model plane; centre need not be solid support')


def relative_point_delta(measurement, *, target, references, up, target_offset_m=0., fraction=1., vertical_only=False):
    """Translate observed reference mean to target plus a named vertical offset.

    Same-camera differences cancel common translation bias; pixel identity,
    depth and rotation errors remain. This is not contact or clearance proof.
    Reuse audit2026-10-24: plan_from_reviewed_tips expects two triangulation
    receipts, cap radius and a model jaw/tip offset. This extension instead
    consumes this module's named depth surfaces directly; motion remains in
    reviewed_vertical_move and its imported public path adapter.
    Reuse audit2026-10-28: plan_jaw_carry searches old bounded pointing candidates;
    fraction here scales this existing current-relative vector for an intermediate
    carry observation, retaining the complete target vector as evidence.
    """
    points = measurement['selections']
    source = np.asarray([points[name]['point_robot_m'] for name in references], float)
    destination = np.asarray(points[target]['point_robot_m'], float)
    vertical = np.asarray(up, float)
    if (source.ndim != 2 or source.shape[1:] != (3,) or len(source) == 0
            or destination.shape != (3,) or vertical.shape != (3,)
            or not np.isfinite(source).all() or not np.isfinite(destination).all()
            or not np.isfinite(vertical).all() or np.linalg.norm(vertical) == 0
            or not np.isfinite(target_offset_m)):
        raise ValueError('Finite measured 3D reference/target points and vertical required')
    vertical = vertical/np.linalg.norm(vertical)
    centre = source.mean(axis=0)
    full_delta = destination + target_offset_m*vertical - centre
    # Reuse audit 2026-10-29: find_api returned this measurement API and
    # reviewed_vertical_move. A remote table sample may set height while the
    # current jaw XY is already aligned in RGB. Project, do not move to that
    # remote sample. This is a command component, not a new motion restriction.
    component = vertical * float(full_delta @ vertical) if vertical_only else full_delta
    delta = float(fraction)*component
    return dict(delta_m=delta.tolist(), reference_mean_m=centre.tolist(),
        fraction=float(fraction), full_delta_m=full_delta.tolist(),
        vertical_only=bool(vertical_only),
        target_m=destination.tolist(), references=list(references), target=target,
        target_offset_m=target_offset_m, up=vertical.tolist(),
        camera=measurement['camera'], frame_s=measurement['frame_s'],
        interpretation='Measured surface-relative translation hypothesis; visual correspondence still required')


def measurement_frame(vision, camera, observation=None):
    """Use a live frame or the exact retained exposure selected by a caller.

    Reuse audit2026-10-25: face_plane.load_observed_frame already checks retained
    RGB-D/raster identity. Import it instead of implementing another frame loader.
    An explicitly supplied observation is archival measurement, not a new capture.
    """
    if observation is None:
        frame = vision.snapshot(camera)
        if frame.age_s > 1:
            raise RuntimeError('Stale frame')
        return frame
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'skills/inspect-grasp-alignment/scripts'))
    from face_plane import load_observed_frame
    frame = load_observed_frame(observation, Path(observation)/'raw.png', vision)
    if frame.camera != camera:
        raise ValueError('Observation camera differs from the requested measurement camera')
    return frame


def measure_scene(*, hub_root, camera, points, output, target_frame='robot', table_point=None,
                  window_px=2, observation=None):
    """Measure points, optionally their table heights without a robot transform.

    find_api found hub.vision.table_plane/point_at; reuse both unchanged. Camera
    frame measurements support RGB-D inspection even when robot registration is
    unavailable. They do not authorize robot-frame reach or alter calibration.
    """
    a=SimpleNamespace(**locals())
    if not isinstance(window_px, int) or window_px < 0:
        raise ValueError('Depth window must be a nonnegative integer')
    for key in ('hub_root','points','output'):
        value=getattr(a,key)
        if value is not None:setattr(a,key,Path(value))
    sys.path.insert(0, str(a.hub_root))
    from hub import vision
    f = measurement_frame(vision, a.camera, observation)
    a.output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(f.rgb).save(a.output / 'raw.png')
    annotated = Image.fromarray(f.rgb)
    draw = ImageDraw.Draw(annotated)
    plane = None
    if table_point is not None:
        table_uv = np.asarray(table_point) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
        plane = vision.table_plane(f, table_pixel=tuple(table_uv))
    selections = {}
    for name, selection in json.loads(a.points.read_text()).items():
        region = isinstance(selection, dict) and 'centre_pixels' in selection
        if region:
            pixels = np.asarray(selection['centre_pixels']) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
            row = project_model_region_centre(vision, f, selection['model_plane'], pixels)
            u, v = row['pixel']
            draw.line([tuple(p) for p in pixels], fill='cyan', width=2)
            row['depth_observation'] = vision.point_at(f, float(u), float(v), window=window_px)
        else:
            uv = selection['pixel'] if isinstance(selection, dict) else selection
            u, v = np.array(uv) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
            row = vision.point_at(f, float(u), float(v), window=window_px)
        if not region and isinstance(selection, dict) and 'model_plane' in selection:
            depth_observation = row
            row = project_model_part_point(vision, f, selection['model_plane'], u, v)
            row['depth_observation'] = depth_observation
        elif isinstance(selection, dict) and ('height_m' in selection or 'height_from' in selection):
            depth_observation = row
            height = selection.get('height_m')
            if 'height_from' in selection:
                height = selections[selection['height_from']]['height_above_table_m'] + selection.get('height_offset_m', 0.)
            row = project_height_point(vision, f, plane, u, v, height)
            row['depth_observation'] = depth_observation
            if 'height_from' in selection:
                row['height_reference'] = selection['height_from']
                row['height_offset_hypothesis_m'] = selection.get('height_offset_m', 0.)
        if row['point_m'] is not None and target_frame == 'robot':
            row['point_robot_m'] = vision.to_robot(a.camera, np.array([row['point_m']]))[0].tolist()
        if row['point_m'] is not None and plane is not None:
            row['height_above_table_m'] = float(np.dot(plane['normal'], row['point_m']) + plane['offset_m'])
        draw.ellipse((u-4,v-4,u+4,v+4),outline='red',width=2)
        draw.text((u+6,v),name,fill='red')
        selections[name] = row
    report = dict(camera=a.camera, frame_s=f.unix_s, selections=selections,
                  interpretation='Depth surfaces or explicitly labelled height-plane hypotheses; object correspondence needs image review', motion_commanded=False)
    report['image'] = str((a.output/'raw.png').resolve())
    report['target_frame'] = target_frame
    report['depth_window_px'] = window_px
    report['source_observation'] = str(Path(observation).resolve()) if observation else None
    report['intrinsics'] = dict(fx=f.fx, fy=f.fy, cx=f.cx, cy=f.cy)
    if plane is not None:
        report['table_plane_camera'] = plane
    annotated.save(a.output/'review.png')
    report['review_image'] = str((a.output/'review.png').resolve())
    try:
        import shutil
        from hub import identity, registry
        member=identity.current_member()
        name=f'measurement-{a.camera}-{int(f.unix_s*1e9)}.png'
        published=registry.ROOT/'state/analysis'/member
        published.mkdir(parents=True,exist_ok=True)
        shutil.copy2(a.output/'review.png',published/name)
        report['image_url']=f'{registry.MONITOR_URL}/analysis/{member}/{name}'
    except Exception as exc:
        report['image_publication_error']=str(exc)
    (a.output / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--points', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--target-frame', choices=['robot','camera'], default='robot')
    p.add_argument('--window-px', type=int, default=2, help='Native depth window radius; zero samples only the selected cell')
    p.add_argument('--observation', type=Path, help='Measure this retained exact RGB-D exposure instead of recapturing')
    p.add_argument('--table-point', nargs=2, type=float,
                   help='Reviewed normalized table pixel; add signed camera-frame heights')
    result=measure_scene(**vars(p.parse_args()))
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    main()
