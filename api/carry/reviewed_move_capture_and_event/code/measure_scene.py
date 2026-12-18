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
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

from types import SimpleNamespace

def measure_scene(*, hub_root, camera, points, output, target_frame='robot', table_point=None,
                  window_px=2):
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
    f = vision.snapshot(a.camera)
    if f.age_s > 1:
        raise RuntimeError('Stale frame')
    a.output.mkdir(parents=True, exist_ok=False)
    Image.fromarray(f.rgb).save(a.output / 'raw.png')
    annotated = Image.fromarray(f.rgb)
    draw = ImageDraw.Draw(annotated)
    plane = None
    if table_point is not None:
        table_uv = np.asarray(table_point) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
        plane = vision.table_plane(f, table_pixel=tuple(table_uv))
    selections = {}
    for name, uv in json.loads(a.points.read_text()).items():
        u, v = np.array(uv) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
        row = vision.point_at(f, float(u), float(v), window=window_px)
        if row['point_m'] is not None and target_frame == 'robot':
            row['point_robot_m'] = vision.to_robot(a.camera, np.array([row['point_m']]))[0].tolist()
        if row['point_m'] is not None and plane is not None:
            row['height_above_table_m'] = float(np.dot(plane['normal'], row['point_m']) + plane['offset_m'])
        draw.ellipse((u-4,v-4,u+4,v+4),outline='red',width=2)
        draw.text((u+6,v),name,fill='red')
        selections[name] = row
    report = dict(camera=a.camera, frame_s=f.unix_s, selections=selections,
                  interpretation='Observed depth surfaces; object correspondence needs image review', motion_commanded=False)
    report['image'] = str((a.output/'raw.png').resolve())
    report['target_frame'] = target_frame
    report['depth_window_px'] = window_px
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
    p.add_argument('--table-point', nargs=2, type=float,
                   help='Reviewed normalized table pixel; add signed camera-frame heights')
    result=measure_scene(**vars(p.parse_args()))
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    main()
