"""Offline calibration candidate from stationary finger open/close RGB-D, 2026-10-10.

Isolates moving dark finger surfaces using paired images and repeat-open noise.
Fits densely sampled CAD surfaces, not just sparse mesh vertices, against both
open and closed depth. Outputs candidates only; never modifies registration.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import cv2
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, vision, registry
from hub.motion import Arm


def dense(vertices, count=30000):
    tri = vertices.reshape(-1, 3, 3)
    area = np.linalg.norm(np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]), axis=1)
    rng = np.random.default_rng(15)
    selected = tri[rng.choice(len(tri), count, p=area/area.sum())]
    a, b = rng.random((2, count))
    a = np.sqrt(a)
    return (1-a[:, None])*selected[:, 0] + (a*(1-b))[:, None]*selected[:, 1] + (a*b)[:, None]*selected[:, 2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('record', type=Path)
    args = parser.parse_args()
    record = json.loads(args.record.read_text())
    data = np.load(record['data'])
    arm = Arm('arm1', token='')
    if np.max(np.abs(arm.q()-record['after']['q_rad'])) > .001:
        raise RuntimeError('Recorded pose no longer current; preserve pose transform with capture')
    calibration = json.loads((registry.ROOT/'registry/calibration/side.json').read_text())
    transform = np.asarray(calibration['T_robot_camera'])
    mount = arm.profile['tool']['mount_rotation_deg']
    r6, origin = clearance.link6_pose(arm)
    r0 = r6 @ Rotation.from_euler('z', -mount, degrees=True).as_matrix()
    frames = [vision.Frame('side', data[f'rgb_{i}'], data[f'depth_{i}'], *data['intrinsics'], *data['depth_scale'], data['frame_times'][i]) for i in range(12)]
    gray = [np.mean(np.stack([f.rgb for f in frames[a:a+4]]), axis=(0, 3)) for a in (0, 4, 8)]
    noise = np.abs(gray[0]-gray[2])
    threshold = np.maximum(25, 3*noise)
    masks = [((gray[1]-gray[0]) > threshold) & (gray[0] < 100),
             ((gray[0]-gray[1]) > threshold) & (gray[1] < 100)]
    clouds = []
    for mask, indices in zip(masks, (range(4), range(4, 8))):
        mask = cv2.erode(mask.astype('uint8'), np.ones((3, 3), 'uint8')) > 0
        parts = []
        for i in indices:
            frame = frames[i]
            valid = vision._mask_to_depth(frame, mask) & vision.valid_depth(frame.depth)
            rows, cols = np.nonzero(valid)
            cam = vision.backproject(frame, rows, cols)
            height = vision.height_above(vision.table_plane(frame), cam)
            parts.append(cam[height > .025] @ transform[:3, :3].T + transform[:3, 3])
        cloud = np.vstack(parts)
        if len(cloud) < 30:
            raise RuntimeError(f'Only {len(cloud)} usable changed-finger points')
        clouds.append(cloud)
    local_models = [dense(clearance.tool_parts(opening)[1]) for opening in (.9914, .0014)]
    scores = []
    for angle in range(0, 180, 5):
        rotation = r0 @ Rotation.from_euler('z', angle, degrees=True).as_matrix()
        models = [origin + local @ rotation.T for local in local_models]
        trees = [cKDTree(model) for model in models]
        shift = np.zeros(3)
        for _ in range(40):
            errors = []
            for cloud, model, tree in zip(clouds, models, trees):
                d, idx = tree.query(cloud+shift)
                keep = d <= np.percentile(d, 85)
                errors.append(model[idx[keep]]-(cloud+shift)[keep])
            step = np.median(np.vstack(errors), axis=0)
            shift += step
            if np.linalg.norm(step) < .00001:
                break
        residuals = np.hstack([tree.query(cloud+shift)[0] for cloud, tree in zip(clouds, trees)])
        scores.append({'angle_deg': angle, 'shift_m': shift.tolist(),
                       'median_mm': float(np.median(residuals)*1000),
                       'p85_mm': float(np.percentile(residuals, 85)*1000)})
    scores.sort(key=lambda item: item['p85_mm'])
    best = scores[0]
    candidate = transform.copy()
    candidate[:3, 3] += best['shift_m']
    picture = Image.fromarray(frames[0].rgb)
    draw = ImageDraw.Draw(picture)
    r = r0 @ Rotation.from_euler('z', best['angle_deg'], degrees=True).as_matrix()
    for points, color in zip(clearance.tool_parts(.9914), ('red', 'lime')):
        cam = (origin + points @ r.T - candidate[:3, 3]) @ candidate[:3, :3]
        fx, fy, cx, cy = data['intrinsics']
        for u, v in np.c_[cam[:, 0]/cam[:, 2]*fx+cx, cam[:, 1]/cam[:, 2]*fy+cy]:
            draw.point((u, v), fill=color)
    prefix = args.record.with_name(args.record.stem+'-fit')
    picture.save(prefix.with_suffix('.jpg'))
    picture.save(registry.ROOT/'state/analysis/labowner'/prefix.with_suffix('.jpg').name)
    report = {'best': best, 'top_candidates': scores[:8], 'all_candidates': scores,
              'point_counts': [len(c) for c in clouds], 'candidate_transform': candidate.tolist(),
              'original_calibration': calibration, 'recorded': False,
              'image': str(prefix.with_suffix('.jpg'))}
    prefix.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ['all_candidates', 'original_calibration']}, indent=2))


if __name__ == '__main__':
    main()
