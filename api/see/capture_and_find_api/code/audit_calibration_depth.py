"""Same-frame closed/measured-open calibration diagnostic, 2026-10-12.

Read-only observations after the operator's motion owner confirms the arm is
stationary. Never commands motion or edits calibration/registry. Reproduces
hub.calibrate.depth_residual's nearest projected vertex per depth pixel, retaining
background-through pixels exactly as that check does. Separates housing/fingers
and common pixel support; publishes RGB overlays and saves all arrays for replay.
SAM masks are diagnostic labels, not ground-truth silhouettes. A depth residual
is not a measured rigid camera displacement or proof of image-plane alignment.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image, ImageDraw


def residual_samples(frame, model_robot, transform):
    """Exact hub depth-check projection and nearest-vertex reduction, unrounded."""
    cam = (np.asarray(model_robot)-transform[:3, 3]) @ transform[:3, :3]
    cam = cam[cam[:, 2] > .05]
    uv = np.c_[cam[:, 0]/cam[:, 2]*frame.fx+frame.cx, cam[:, 1]/cam[:, 2]*frame.fy+frame.cy]
    h, w = frame.depth.shape
    cols = np.clip(np.round((uv[:, 0]+.5)/frame.scale_x-.5), 0, w-1).astype(int)
    rows = np.clip(np.round((uv[:, 1]+.5)/frame.scale_y-.5), 0, h-1).astype(int)
    inside = (uv[:, 0]>=0)&(uv[:, 0]<frame.rgb.shape[1])&(uv[:, 1]>=0)&(uv[:, 1]<frame.rgb.shape[0])
    nearest = {}
    for row, col, depth in zip(rows[inside], cols[inside], cam[:, 2][inside]):
        key = (int(row), int(col))
        nearest[key] = min(nearest.get(key, float('inf')), float(depth))
    samples = []
    for (row, col), predicted in nearest.items():
        measured = float(frame.depth[row, col])
        if np.isfinite(measured) and .05 < measured < 5:
            samples.append([row, col, predicted, measured, measured-predicted])
    return np.asarray(samples, float).reshape(-1, 5), uv[inside]


def stats(samples):
    if not len(samples):
        return {'checked': False, 'pixels': 0}
    diff = samples[:, 4]
    return {'checked': len(samples)>=30, 'pixels': len(samples),
            'median_residual_m': float(np.median(abs(diff))), 'signed_median_m': float(np.median(diff)),
            'p10_abs_m': float(np.percentile(abs(diff), 10)), 'p90_abs_m': float(np.percentile(abs(diff), 90)),
            'fraction_background_farther_than_30mm': float(np.mean(diff > .03)),
            'fraction_foreground_nearer_than_30mm': float(np.mean(diff < -.03))}


def mask_diagnostic(mask, projected_vertices):
    """Containment/centroid only: whole-label wrist inclusion can bias both."""
    import cv2
    uv = np.rint(projected_vertices).astype(int)
    uv[:, 0] = np.clip(uv[:, 0], 0, mask.shape[1]-1)
    uv[:, 1] = np.clip(uv[:, 1], 0, mask.shape[0]-1)
    rows, cols = np.nonzero(mask)
    if not len(rows) or not len(uv):
        return {'available': False}
    outside_distance = cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 5)
    distances = outside_distance[uv[:, 1], uv[:, 0]]
    return {'available': True, 'mask_pixels': int(mask.sum()),
            'projected_vertex_fraction_inside_mask': float(np.mean(mask[uv[:, 1], uv[:, 0]])),
            'projected_vertex_to_mask_p95_px': float(np.percentile(distances, 95)),
            'mask_centroid_uv': [float(cols.mean()), float(rows.mean())],
            'projected_vertex_centroid_uv': projected_vertices.mean(axis=0).tolist(),
            'note': 'Mesh vertex density and mask extent differ; centroid difference is NOT camera drift.'}


def pixel_zoom(source, box, output, scale=4):
    """Enlarge selected saved pixels for review; no inference or extra detail.

    find_api found saved_zoom here; this simpler form needs no model archive.
    Last checked2026-10-24 on three-camera flask contact imagery.
    """
    pic=Image.open(source).crop(tuple(box))
    pic.resize((pic.width*scale,pic.height*scale),Image.Resampling.NEAREST).save(output)
    return output

def saved_zoom(folder, rotate_cw):
    """Render saved raw pixels at native scale; no fresh observation or transform."""
    import cv2
    data = dict(np.load(folder/'evidence.npz'))
    transform = data['transform']
    fx, fy, cx, cy = data['intrinsics']
    projections = {}
    for name in ('closed_full', 'measured_open_full'):
        cam = (data[name+'_model_robot']-transform[:3, 3]) @ transform[:3, :3]
        cam = cam[cam[:, 2] > .05]
        projections[name] = np.c_[cam[:, 0]/cam[:, 2]*fx+cx, cam[:, 1]/cam[:, 2]*fy+cy]
    uv = np.concatenate(list(projections.values()))
    low, high = np.floor(uv.min(axis=0)-45).astype(int), np.ceil(uv.max(axis=0)+45).astype(int)
    mask = data['gripper_mask']
    contour = mask & ~cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    pictures = []
    for name in (None, 'closed_full', 'measured_open_full'):
        rgb = data['rgb'].copy()
        rgb[contour] = [0, 255, 255]
        pic = Image.fromarray(rgb)
        if name:
            draw = ImageDraw.Draw(pic)
            for x, y in projections[name]:
                draw.point((x, y), fill='red' if name=='closed_full' else '#00ff00')
        pic = pic.crop(tuple(low)+tuple(high)).rotate(-rotate_cw, expand=True)
        canvas = Image.new('RGB', (pic.width, pic.height+25), 'white')
        canvas.paste(pic, (0, 25))
        ImageDraw.Draw(canvas).text((5, 5), name or 'raw + SAM', fill='black')
        pictures.append(canvas)
    sheet = Image.new('RGB', (sum(pic.width for pic in pictures), max(pic.height for pic in pictures)), 'white')
    x = 0
    for pic in pictures:
        sheet.paste(pic, (x, 0)); x += pic.width
    sheet.save(folder/'comparison_zoom.png')
    return folder/'comparison_zoom.png'


def archived_home_baseline(run, output, clearance, vision):
    """Offline saved-frame/FK comparison, no live Arm, label or camera call."""
    from scipy.spatial.transform import Rotation
    obs = json.loads((run/'observation.json').read_text())
    archive = dict(np.load(run/'frame_1.npz'))
    profile = obs['profile']
    sys.path.insert(0, profile['checkout'])
    from robot.arm.ik_solver import SingleArmIK
    ik = SingleArmIK(str(Path(profile['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                     joint_names=[f'left_arm_joint{i}' for i in range(1, 7)], ee_frame='left_arm_ee')
    ik.init(archive['q_rad'])
    pose = ik.forward_kinematics()
    r6 = np.asarray(pose.rotation().as_matrix()) @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
    r6 = r6 @ Rotation.from_euler('z', profile['tool']['mount_rotation_deg'], degrees=True).as_matrix()
    origin = np.asarray(pose.translation())
    transform = np.eye(4)
    transform[:3, :3] = archive['camera_to_robot_rotation']
    transform[:3, 3] = archive['camera_origin_robot_m']
    fx, fy, cx, cy = archive['intrinsics']
    sx, sy = archive['depth_to_rgb_scale']
    frame = vision.Frame(obs['camera'], archive['rgb'], archive['depth'], fx, fy, cx, cy, sx, sy, float(archive['frame_unix_s']))
    current = json.loads((output/'report.json').read_text())
    report = {'source_run': str(run), 'frame_unix_s': frame.unix_s, 'models': {},
              'opening_ratio_from_saved_state': obs['before']['gripper_ratio'],
              'transform_max_element_difference_vs_current': float(np.max(np.abs(transform-np.asarray(current['calibration_record']['T_robot_camera'])))),
              'note': 'Saved approximate encoder ratio and offline FK; no new camera acquisition or registration change.'}
    for label, ratio in [('closed', 0), ('measured_open', obs['before']['gripper_ratio'])]:
        samples, _ = residual_samples(frame, origin+clearance.tool_model(ratio) @ r6.T, transform)
        report['models'][label] = stats(samples)
    (output/'archived_home_comparison.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--zoom-only', action='store_true', help='Render existing saved archive only; no Arm or camera connection')
    p.add_argument('--raw-image',type=Path)
    p.add_argument('--raw-box',type=int,nargs=4)
    p.add_argument('--baseline-run', type=Path, help='Compare saved run frame and offline FK only; no observations')
    args = p.parse_args()
    if args.raw_image:
        print(pixel_zoom(args.raw_image,args.raw_box,args.output));return
    sys.path.insert(0, str(args.hub_root))
    from hub import calibrate, clearance, identity, objects, registry, vision
    if args.baseline_run:
        archived_home_baseline(args.baseline_run, args.output, clearance, vision)
        return
    display_rotation = next((int(item.get('rotate_cw_deg', 0)) for item in registry.DEVICES['cameras'].values() if item['name']==args.camera), 0)
    if args.zoom_only:
        print(saved_zoom(args.output, display_rotation))
        return
    from hub.motion import Arm
    arm = Arm(args.arm)
    q0 = arm.q().copy()
    ratio = float(arm.gripper())
    r6, origin = clearance.link6_pose(arm)
    calibration_path = args.hub_root/'registry/calibration'/f'{args.camera}.json'
    calibration_text = calibration_path.read_text()
    calibration = json.loads(calibration_text)
    if not calibration.get('accepted'):
        raise RuntimeError('Camera calibration is not accepted; audit will not bypass registration')
    transform = np.asarray(calibration['T_robot_camera'])
    frame = vision.snapshot(args.camera)
    capture_age = frame.age_s
    if not 0 <= capture_age < 2:
        raise RuntimeError('Fresh frame required')
    args.output.mkdir(parents=True, exist_ok=False)
    arrays = {'rgb': frame.rgb, 'depth': frame.depth, 'q_rad': q0, 'r6': r6, 'origin': origin,
              'transform': transform, 'intrinsics': [frame.fx, frame.fy, frame.cx, frame.cy],
              'depth_to_rgb_scale': [frame.scale_x, frame.scale_y]}
    report = {'arm': args.arm, 'camera': args.camera, 'frame_unix_s': frame.unix_s,
              'capture_age_s': capture_age, 'opening_ratio': ratio, 'tool_profile': arm.profile['tool'],
              'calibration_record': calibration, 'calibration_sha256': hashlib.sha256(calibration_text.encode()).hexdigest(),
              'hub_depth_threshold_m': calibrate.DEPTH_TOLERANCE_M,
              'motion_commanded': False, 'calibration_modified': False, 'models': {},
              'rgb_quality': {'mean': float(frame.rgb.mean()), 'std': float(frame.rgb.std()),
                              'p99': float(np.percentile(frame.rgb, 99))}}
    projections = {}
    for label, opening in [('closed', 0.), ('measured_open', ratio)]:
        housing, fingers = clearance.tool_parts(opening)
        parts = {'full': clearance.tool_model(opening), 'housing': np.unique(housing.round(3), axis=0),
                 'fingers': np.unique(fingers.round(3), axis=0)}
        for part, local in parts.items():
            key = f'{label}_{part}'
            model = origin+local @ r6.T
            samples, uv = residual_samples(frame, model, transform)
            arrays[key+'_model_robot'] = model
            arrays[key+'_depth_samples'] = samples
            projections[key] = uv
            report['models'][key] = stats(samples)
    closed = arrays['closed_full_depth_samples']
    opened = arrays['measured_open_full_depth_samples']
    c_map, o_map = ({tuple(row[:2].astype(int)): row for row in data} for data in (closed, opened))
    keys = sorted(c_map.keys() & o_map.keys())
    report['common_support'] = {'pixels': len(keys), 'closed': stats(np.asarray([c_map[key] for key in keys])),
                                'measured_open': stats(np.asarray([o_map[key] for key in keys]))}
    report['closed_minus_measured_open_median_abs_m'] = report['models']['closed_full']['median_residual_m']-report['models']['measured_open_full']['median_residual_m']
    mask = np.zeros(frame.rgb.shape[:2], bool)
    try:
        found = objects.find('gripper', frame, None)['found']
        accepted = [item for item in found if item.get('accepted')]
        report['gripper_label'] = {'found_count': len(found), 'accepted_count': len(accepted)}
        if len(accepted) == 1:
            mask = np.asarray(accepted[0]['_mask'], bool)
            report['gripper_label']['box'] = accepted[0]['box_rgb_xyxy']
            report['gripper_label']['match'] = accepted[0].get('match')
            report['mask_comparisons'] = {key: mask_diagnostic(mask, projections[key]) for key in ('closed_full', 'measured_open_full', 'measured_open_fingers')}
    except Exception as exc:
        report['gripper_label_error'] = str(exc)
    arrays['gripper_mask'] = mask
    import cv2
    contour = mask & ~cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    images = []
    for title, key, colour in [('Raw RGB + SAM (cyan)', None, None),
                               ('Closed tool vertices (red)', 'closed_full', 'red'),
                               ('Measured-open vertices (green)', 'measured_open_full', '#00ff00')]:
        rgb = frame.rgb.copy()
        rgb[contour] = [0, 255, 255]
        pic = Image.fromarray(rgb)
        draw = ImageDraw.Draw(pic)
        if key:
            for x, y in projections[key]:
                draw.point((x, y), fill=colour)
        rotation = next((int(item.get('rotate_cw_deg', 0)) for item in registry.DEVICES['cameras'].values() if item['name']==args.camera), 0)
        if rotation:
            pic = pic.rotate(-rotation, expand=True)
        image = Image.new('RGB', (pic.width, pic.height+35), 'white')
        image.paste(pic, (0, 35))
        ImageDraw.Draw(image).text((8, 8), title, fill='black')
        images.append(image)
    sheet = Image.new('RGB', (sum(item.width for item in images), max(item.height for item in images)), 'white')
    x = 0
    for pic in images:
        sheet.paste(pic, (x, 0)); x += pic.width
    sheet.save(args.output/'comparison.png')
    Image.fromarray(frame.rgb).save(args.output/'raw.png')
    np.savez_compressed(args.output/'evidence.npz', **arrays)
    report['joint_change_rad'] = float(np.max(np.abs(arm.q()-q0)))
    report['valid_stationary_comparison'] = report['joint_change_rad'] <= .0015
    report['limitations'] = ['one frozen frame, no independent metric calibration truth',
                              'nearest CAD vertices per depth pixel do not rasterize full triangle surfaces',
                              'background-through depth and occlusion retained per hub checker',
                              'SAM whole-tool mask can include wrist; mask metrics are advisory',
                              'one home pose does not validate target-reaching pose geometry']
    who = identity.current_member()
    destination = registry.ROOT/'state/analysis'/who
    destination.mkdir(parents=True, exist_ok=True)
    stem = f'calibration-depth-audit-{time.time_ns()}'
    sheet.save(destination/(stem+'.png'))
    report['comparison_url'] = f'{registry.MONITOR_URL}/analysis/{who}/{stem}.png'
    report['evidence_path'] = str((args.output/'evidence.npz').resolve())
    (args.output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(args.output/'report.json'), 'models': report['models'],
                      'closed_minus_open_m': report['closed_minus_measured_open_median_abs_m'],
                      'comparison_url': report['comparison_url'], 'stationary': report['valid_stationary_comparison']}, indent=2))


if __name__ == '__main__':
    main()
