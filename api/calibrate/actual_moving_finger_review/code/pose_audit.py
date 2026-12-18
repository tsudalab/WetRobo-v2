"""Audit current tool registration and flask height hypotheses; 2026-10-10.

Read-only. Reuses the hub's mesh/depth comparison without applying its estimated
shift. Saves full-resolution projected geometry so translation/rotation mismatch
can be distinguished from transparent-target parallax. Not a calibration tool.
"""
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import calibrate, clearance, objects, registry, vision
from hub.motion import Arm


def main():
    arm = Arm('arm1', token='')
    start = arm.q()
    frame = vision.snapshot('side')
    basis = vision.to_robot('side', np.vstack([np.zeros((1, 3)), np.eye(3)]))
    transform = np.eye(4)
    transform[:3, 3] = basis[0]
    transform[:3, :3] = (basis[1:] - basis[0]).T
    table = vision.table_plane(frame)
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    r6, origin = clearance.link6_pose(arm)
    report = {'state': arm.state(), 'frame_unix_s': frame.unix_s,
              'mesh_comparison': calibrate.mesh_shift(arm, 'side', transform),
              'calibration_modified': False, 'motion_commanded': False,
              'table_normal_error_deg': float(np.degrees(np.arccos(np.clip((transform[:3, :3] @ table['normal']) @ up, -1, 1))))}
    picture = Image.fromarray(frame.rgb)
    draw = ImageDraw.Draw(picture)

    def project(points):
        cam = (np.asarray(points) - transform[:3, 3]) @ transform[:3, :3]
        return np.c_[cam[:, 0] / cam[:, 2] * frame.fx + frame.cx,
                     cam[:, 1] / cam[:, 2] * frame.fy + frame.cy]

    for vertices, color in zip(clearance.tool_parts(arm.gripper()), ['red', 'lime']):
        for u, v in project(origin + vertices @ r6.T):
            draw.point((u, v), fill=color)
    jaw = origin + r6 @ clearance.JAW_POINT_LINK6
    u, v = project(jaw[None])[0]
    draw.ellipse((u-4, v-4, u+4, v+4), fill='yellow')
    draw.text((u+5, v), 'model jaw', fill='yellow')
    report['model_jaw_pixel'] = [u, v]
    found = [h for h in objects.find('culture_flask', frame, table)['found'] if h['accepted']]
    if len(found) == 1:
        hit = found[0]
        draw.rectangle(hit['box_rgb_xyxy'], outline='cyan', width=2)
        support = vision.to_robot('side', np.asarray([hit['measurement']['table_under_mask_centre_m']]))[0]
        ray = support - basis[0]
        report['height_hypotheses'] = []
        for height in [.013, .026]:
            centre = basis[0] + (1 + height / (ray @ up)) * ray
            corrected_support = centre - up * height
            goal_jaw = corrected_support + .020 * up
            goal_origin = goal_jaw - r6 @ clearance.JAW_POINT_LINK6
            report['height_hypotheses'].append({'height_m': height, 'goal_ee_m': goal_origin.tolist(), 'goal_jaw_m': goal_jaw.tolist()})
            uv = project(goal_jaw[None])[0]
            draw.ellipse((uv[0]-4, uv[1]-4, uv[0]+4, uv[1]+4), outline='orange', width=2)
            draw.text((uv[0]+5, uv[1]), f'{height*1000:.0f}mm hypothesis', fill='orange')
    report['joint_change_rad'] = float(np.max(np.abs(arm.q() - start)))
    prefix = Path(__file__).with_name(f'pose-audit-{time.time_ns()}')
    picture.save(prefix.with_suffix('.jpg'))
    published = registry.ROOT / 'state/analysis/labowner' / (prefix.name + '.jpg')
    picture.save(published)
    report['image_url'] = f'{registry.MONITOR_URL}/analysis/labowner/{published.name}'
    report['local_image'] = str(prefix.with_suffix('.jpg'))
    prefix.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
