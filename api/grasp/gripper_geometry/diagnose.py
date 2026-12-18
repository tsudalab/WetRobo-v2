"""Freeze one RGB-D frame to audit tool self-exclusion; read-only, 2026-10-10.

Stores exact detection masks, cloud and projection of the closest obstacle for a
50 mm vertical withdrawal. No lease, calibration write or motion command exists.
Run before and after geometry changes to distinguish depth variation from code.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, registry, vision
from hub.motion import Arm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    args = parser.parse_args()
    arm = Arm(args.arm, token='')
    q = arm.q()
    frame = vision.snapshot(args.camera)
    if frame.age_s > 5:
        raise RuntimeError('Stale frame')
    table = vision.table_plane(frame)
    r6, origin = clearance.link6_pose(arm)
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    original_find = objects.find
    detections = {}

    def cached_find(name, frame, plane=None):
        if name not in detections:
            detections[name] = original_find(name, frame, plane)
        return detections[name]

    with patch.object(vision, 'snapshot', return_value=frame), patch.object(objects, 'find', side_effect=cached_find):
        cloud = clearance.obstacles(arm, args.camera, ['culture_flask'])
        check = clearance.check_path(arm, [origin + .05 * up], camera=args.camera,
                                     final_ignore=['culture_flask'])
    transform = cloud['evidence_transform']

    def project(points):
        cam = (np.asarray(points) - transform[:3, 3]) @ transform[:3, :3]
        return np.column_stack((cam[:, 0] / cam[:, 2] * frame.fx + frame.cx,
                                cam[:, 1] / cam[:, 2] * frame.fy + frame.cy))

    nearest = np.asarray(check['segments'][0]['closest_obstacle_m'])
    camera_nearest = (nearest - transform[:3, 3]) @ transform[:3, :3]
    normal_robot = np.asarray(table['normal']) @ transform[:3, :3].T
    model = origin + clearance.tool_model(arm.gripper()) @ r6.T
    camera_model = (model - transform[:3, 3]) @ transform[:3, :3]
    heights = vision.height_above(table, camera_model)
    uv = project(nearest[None])[0]
    report = {'frame_unix_s': frame.unix_s, 'check': check,
              'opening_ratio': arm.gripper(), 'q_rad': q.tolist(),
              'closest_pixel_uv': uv.tolist(), 'detections': {},
              'table': table,
              'closest_point_height_above_table_m': float(vision.height_above(table, camera_nearest[None])[0]),
              'minimum_tool_height_above_table_m': float(np.min(heights)),
              'table_normal_vs_robot_up_deg': float(np.degrees(np.arccos(np.clip(normal_robot @ up, -1, 1)))),
              'motion_commanded': False, 'joint_change_rad': float(np.max(np.abs(arm.q() - q)))}
    arrays = {'rgb': frame.rgb, 'depth': frame.depth, 'cloud': cloud['points'],
              'transform': transform, 'r6': r6, 'origin': origin,
              'intrinsics': np.array([frame.fx, frame.fy, frame.cx, frame.cy]),
              'depth_scale': np.array([frame.scale_x, frame.scale_y]), 'up': up}
    picture = Image.fromarray(frame.rgb)
    draw = ImageDraw.Draw(picture)
    for label, result in detections.items():
        report['detections'][label] = []
        for i, hit in enumerate(result['found']):
            item = {k: v for k, v in hit.items() if k != '_mask'}
            u, v = np.rint(uv).astype(int)
            item['closest_point_in_mask'] = bool(0 <= u < frame.rgb.shape[1] and 0 <= v < frame.rgb.shape[0] and hit['_mask'][v, u])
            report['detections'][label].append(item)
            arrays[f'{label}_{i}_mask'] = hit['_mask']
            draw.rectangle(hit['box_rgb_xyxy'], outline='cyan' if label == 'gripper' else 'orange', width=2)
            draw.text(tuple(hit['box_rgb_xyxy'][:2]), f'{label} {hit["match"]}', fill='yellow')
    draw.ellipse((uv[0]-7, uv[1]-7, uv[0]+7, uv[1]+7), outline='red', width=3)
    draw.text((uv[0]+10, uv[1]), 'nearest obstacle', fill='red')
    prefix = Path(__file__).parent / f'audit-{time.time_ns()}'
    picture.save(prefix.with_suffix('.jpg'))
    folder = registry.ROOT / 'state/analysis/labowner'
    folder.mkdir(parents=True, exist_ok=True)
    picture.save(folder / (prefix.name + '.jpg'))
    np.savez_compressed(prefix.with_suffix('.npz'), **arrays)
    report['image_url'] = f'{registry.MONITOR_URL}/analysis/labowner/{prefix.name}.jpg'
    prefix.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'report': str(prefix.with_suffix('.json')), **report}, indent=2))


if __name__ == '__main__':
    main()
