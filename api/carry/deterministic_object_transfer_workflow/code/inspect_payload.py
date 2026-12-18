"""Diagnose a saved payload rejection from its exact archived cloud and RGB.

Created 2026-10-13. Read-only geometric analysis; no arm API or exclusion changes.
Projects retained cloud point IDs onto the actual sweep frame, reports their
support heights, and exposes source rectangle ray/height uncertainty. Semantic
identity still requires image review; zero hull distance is not physical contact.
"""
import argparse
import itertools
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image, ImageDraw, ImageFont


def project(points, transform, intrinsics):
    points = (points - transform[:3, 3]) @ transform[:3, :3]
    fx, fy, cx, cy = intrinsics
    return np.c_[points[:, 0] / points[:, 2] * fx + cx,
                 points[:, 1] / points[:, 2] * fy + cy]


def caption(pic, lines, rotation):
    pic = pic.rotate(-rotation, expand=True)
    result = Image.new('RGB', (pic.width, pic.height + 78), '#121b27')
    result.paste(pic, (0, 78))
    draw = ImageDraw.Draw(result)
    for i, line in enumerate(lines):
        draw.text((10, 6 + i * 22), line, fill='white')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cloud-index',type=int,action='append',default=[])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = json.loads(args.report.read_text())
    observation_path = Path(report['payload_assumptions']['source_observation'])
    obs = json.loads(observation_path.read_text())
    arrays = dict(np.load(args.report.parent / 'payload-sweep.npz'))
    sample = report['payload_sweep']['minimum_sample']
    cloud = arrays['cloud']
    local = (cloud - arrays['origins'][sample]) @ arrays['rotations'][sample]
    hull = ConvexHull(arrays['tool_local'])
    face_gap = np.max(local @ hull.equations[:, :3].T + hull.equations[:, 3], axis=1)
    lower, upper = arrays['tool_local'].min(axis=0), arrays['tool_local'].max(axis=0)
    box_gap = np.linalg.norm(local - np.clip(local, lower, upper), axis=1)
    gap = np.maximum(np.maximum(face_gap, 0), box_gap)
    inside = np.flatnonzero(face_gap <= 1e-9)
    near = np.flatnonzero(gap < report['payload_sweep']['margin_m'] +
                          report['payload_sweep']['sampling_allowance_m'])
    rotation = np.array(obs['camera_to_robot_rotation'])
    origin = np.array(obs['camera_origin_robot_m'])
    normal = rotation @ np.array(obs['table_camera']['normal'])
    offset = obs['table_camera']['offset_m'] - normal @ origin
    up = np.array(obs['profile']['frame']['vertical_m'], dtype=float)
    up /= np.linalg.norm(up)
    if normal @ up < 0:
        normal, offset = -normal, -offset
    uv = project(cloud, arrays['transform'], arrays['intrinsics'])
    heights = cloud @ normal + offset
    ids = near[np.argsort(gap[near], kind='stable')]
    chosen = ids[:24]
    rows = [{'cloud_index': int(i), 'robot_m': cloud[i].tolist(),
             'raw_uv': uv[i].tolist(), 'support_height_m': float(heights[i]),
             'conservative_gap_m': float(gap[i]), 'inside_hull': bool(i in inside)}
            for i in chosen]
    pic = Image.fromarray(arrays['rgb'].astype('uint8')).convert('RGB')
    draw = ImageDraw.Draw(pic)
    for index in near:
        x, y = uv[index]
        draw.ellipse((x-2, y-2, x+2, y+2), fill='orange')
    for index in inside:
        x, y = uv[index]
        draw.ellipse((x-2, y-2, x+2, y+2), fill='red')
    for i in chosen[::max(1, len(chosen)//6)]:
        x, y = uv[i]
        draw.ellipse((x-6, y-6, x+6, y+6), outline='yellow', width=2)
        draw.text((x+7, y-8), str(i), fill='yellow', stroke_width=1, stroke_fill='black')
    for i in args.cloud_index:
        x,y=uv[i]
        draw.ellipse((x-9,y-9,x+9,y+9),outline='blue',width=3)
        draw.text((x+10,y-8),f'EXTRA {i}',fill='blue',stroke_width=1,stroke_fill='white')
    vertices = arrays['tool_local'] @ arrays['rotations'][sample].T + arrays['origins'][sample]
    projected_vertices = project(vertices, arrays['transform'], arrays['intrinsics'])
    for simplex in hull.simplices:
        for a, b in zip(simplex, np.roll(simplex, 1)):
            draw.line([tuple(projected_vertices[a]), tuple(projected_vertices[b])], fill='cyan', width=1)
    sys.path.insert(0, str(args.hub_root))
    from hub import registry, identity
    camera = next(v for v in registry.DEVICES['cameras'].values() if v['name'] == obs['camera'])
    display_rotation = int(camera.get('rotate_cw_deg') or 0)
    caption(pic, ['PREDICTED PAYLOAD GEOMETRY on actual sweep RGB; no move executed',
        f'Sample {sample}; red = inside hull ({len(inside)}); orange = within margin ({len(near)})',
        'Cyan = hypothetical envelope; yellow numbers = archived cloud indices'], display_rotation).save(args.output / 'obstacles.jpg')
    source = np.load(observation_path.parent / 'frame_1.npz')
    source_pic = Image.fromarray(source['rgb']).convert('RGB')
    source_draw = ImageDraw.Draw(source_pic)
    box = report['payload_assumptions']['raw_box']
    w, h = source_pic.size
    pixels = [box[0]*(w-1), box[1]*(h-1), box[2]*(w-1), box[3]*(h-1)]
    source_draw.rectangle(pixels, outline='magenta', width=3)
    fx, fy, cx, cy = source['intrinsics']
    ray_rows = []
    for u, v in itertools.product((box[0], box[2]), (box[1], box[3])):
        ray = rotation @ np.array([(u*(w-1)-cx)/fx, (v*(h-1)-cy)/fy, 1])
        denominator = float(normal @ ray)
        points = []
        for height in (0., report['payload_assumptions']['height_bound_m']):
            distance = (height-offset-normal@origin)/denominator
            points.append(origin+distance*ray)
        ray_rows.append({'raw_fraction': [u,v], 'normal_dot_ray': denominator,
            'height_interval_robot_points_m': [p.tolist() for p in points],
            'interval_length_m': float(np.linalg.norm(points[1]-points[0]))})
    caption(source_pic, ['ACTUAL SOURCE RGB: magenta = supplied rectangle',
        'Each corner spans the full declared 0-40 mm height interval.',
        'Oblique rays enlarge the hypothetical volume; this is not measured object size.'], display_rotation).save(args.output / 'source.jpg')
    result = {'hardware_actions': False, 'source_report': str(args.report.resolve()),
        'sample': int(sample), 'inside_count': len(inside), 'within_margin_count': len(near),
        'inside_cloud_indices': inside.tolist(), 'within_margin_cloud_indices': near.tolist(),
        'nearest_points': rows, 'source_ray_intervals': ray_rows,
        'extra_cloud_points':[{'cloud_index':i,'robot_m':cloud[i].tolist(),
                              'raw_uv':uv[i].tolist(),'support_height_m':float(heights[i])}
                             for i in args.cloud_index],
        'support_normal_dot_vertical': float(normal@up),
        'near_height_range_m': [float(heights[near].min()), float(heights[near].max())] if len(near) else None,
        'payload_local_dimensions_m': (upper-lower).tolist(),
        'note': 'Archived geometric overlap only; semantic obstacle identity must be reviewed in image.'}
    member = identity.current_member()
    public = registry.ROOT / 'state/analysis' / member
    prefix = f'payload-inspection-{time.time_ns()}'
    for name in ('source', 'obstacles'):
        destination = public / f'{prefix}-{name}.jpg'
        destination.write_bytes((args.output / f'{name}.jpg').read_bytes())
        result[f'{name}_url'] = f'{registry.MONITOR_URL}/analysis/{member}/{destination.name}'
    (args.output / 'report.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
