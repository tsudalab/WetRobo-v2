"""Offline cap displacement and archived pregrasp geometry audit, 2026-10-12.

Compare two prepare.py runs using ONLY the older run's table, calibration and
height hypothesis, with each saved frame's intrinsics. No live Arm, observation,
SAM, RPC or motion calls. Masks must be visually reviewed for complete visible
cap coverage; this program does not certify visibility or rigid object motion.
Saved encoder FK plus mounted CAD describe the old pregrasp against both cap
estimates. New target geometry is retrospective, not the target at closure.

Example: python compare_saved_cap.py --hub-root /path/to/hub --old-run run04
 --new-run run05 --pregrasp run04/pregrasp01/pregrasp_assessment.json --output audit
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_erosion
from scipy.spatial.transform import Rotation

from assess_pregrasp import assess_geometry, pad_span_geometry


def fixed_plane_point(uv, intrinsics, old):
    """Unrounded equivalent of hub ray_to_plane; no new plane or depth used."""
    fx, fy, cx, cy = np.asarray(intrinsics, float)
    ray = np.array([(uv[0]-cx)/fx, (uv[1]-cy)/fy, 1.])
    rotation = np.asarray(old['camera_to_robot_rotation'])
    up = np.asarray(old['profile']['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    normal = np.asarray(old['table_camera']['normal'])
    offset = old['table_camera']['offset_m']-old['height_hypothesis_m']*float(normal @ (rotation.T @ up))
    denominator = float(normal @ ray)
    if abs(denominator) < 1e-6 or -offset/denominator <= 0:
        raise ValueError('Saved ray does not intersect positive fixed height plane')
    return rotation @ (ray*(-offset/denominator))+old['camera_origin_robot_m']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_frames(run, old):
    rows, data = [], []
    for index in (0, 1):
        path = run/f'frame_{index}.npz'
        frame = dict(np.load(path, allow_pickle=False))
        mask = np.asarray(frame['cap_mask'], bool)
        y, x = np.nonzero(mask)
        if not len(x) or mask.shape != frame['rgb'].shape[:2]:
            raise ValueError('Empty or incompatible archived cap mask')
        uv = np.array([x.mean(), y.mean()])
        rows.append({'archive': str(path.resolve()), 'sha256': sha(path),
                     'frame_unix_s': float(frame['frame_unix_s']),
                     'mask_area_px': len(x), 'box_raw_xyxy': [int(x.min()), int(y.min()), int(x.max()), int(y.max())],
                     'target_uv_raw': uv.tolist(), 'intrinsics': frame['intrinsics'].tolist(),
                     'fixed_old_plane_target_robot_m': fixed_plane_point(uv, frame['intrinsics'], old).tolist()})
        data.append(frame)
    return rows, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root', 'old-run', 'new-run', 'pregrasp', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    old = json.loads((args.old_run/'observation.json').read_text())
    new = json.loads((args.new_run/'observation.json').read_text())
    pre = json.loads(args.pregrasp.read_text())
    if (old['camera'], old['arm']) != (new['camera'], new['arm']):
        raise ValueError('Camera and arm must match across saved runs')
    args.output.mkdir(parents=True, exist_ok=True)
    old_rows, old_frames = load_frames(args.old_run, old)
    new_rows, new_frames = load_frames(args.new_run, old)
    old_targets = np.array([row['fixed_old_plane_target_robot_m'] for row in old_rows])
    new_targets = np.array([row['fixed_old_plane_target_robot_m'] for row in new_rows])
    delta = new_targets.mean(axis=0)-old_targets.mean(axis=0)
    up = np.array(old['profile']['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    old_uv = np.mean([row['target_uv_raw'] for row in old_rows], axis=0)
    new_uv = np.mean([row['target_uv_raw'] for row in new_rows], axis=0)
    report = {'kind': 'offline_fixed_plane_cap_comparison', 'hardware_actions': False,
              'old_observation_sha256': sha(args.old_run/'observation.json'),
              'new_observation_sha256': sha(args.new_run/'observation.json'),
              'pregrasp_sha256': sha(args.pregrasp), 'old_frames': old_rows, 'new_frames': new_rows,
              'fixed_table_camera': old['table_camera'], 'fixed_height_hypothesis_m': old['height_hypothesis_m'],
              'fixed_camera_to_robot_rotation': old['camera_to_robot_rotation'],
              'fixed_camera_origin_robot_m': old['camera_origin_robot_m'],
              'new_calibration_rotation_max_difference': float(np.max(abs(np.array(old['camera_to_robot_rotation'])-new['camera_to_robot_rotation']))),
              'new_calibration_origin_difference_m': float(np.linalg.norm(np.array(old['camera_origin_robot_m'])-new['camera_origin_robot_m'])),
              'mean_raw_pixel_shift_xy': (new_uv-old_uv).tolist(),
              'mean_raw_pixel_shift_norm': float(np.linalg.norm(new_uv-old_uv)),
              'mean_target_shift_robot_m': delta.tolist(), 'mean_target_shift_norm_m': float(np.linalg.norm(delta)),
              'mean_target_shift_true_up_m': float(delta@up),
              'mean_target_shift_lateral_m': float(np.linalg.norm(delta-up*(delta@up))),
              'pair_scatter_m': {'old': float(np.linalg.norm(old_targets[1]-old_targets[0])),
                                  'new': float(np.linalg.norm(new_targets[1]-new_targets[0]))},
              'limits': ['Mask centroid displacement can reflect changed visibility, segmentation, cap rotation or object motion; inspect full images.',
                         'Height is the unchanged product/task hypothesis, not measured cap height; fixed calibration does not establish accuracy.',
                         'Post-retreat target position does not establish its position during closure or which phase moved it.',
                         'Unrounded ray calculation differs slightly from hub 0.1 mm camera-point rounding.']}
    # Read-only FK reproduces the kit configuration without constructing Arm/RPC.
    sys.path.insert(0, str(args.hub_root))
    sys.path.insert(0, old['profile']['checkout'])
    from hub import clearance
    from robot.arm.ik_solver import SingleArmIK
    profile = old['profile']
    ik = SingleArmIK(str(Path(profile['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                     joint_names=[f'left_arm_joint{i}' for i in range(1, 7)], ee_frame='left_arm_ee')
    ik.init(np.asarray(pre['before']['q_rad']))
    pose = ik.forward_kinematics()
    rotation = np.asarray(pose.rotation().as_matrix()) @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
    rotation = rotation @ Rotation.from_euler('z', profile['tool']['mount_rotation_deg'], degrees=True).as_matrix()
    jaw = np.asarray(pose.translation())+rotation @ np.asarray(profile['tool']['jaw_point_link6_m'])
    gap = pre['encoder_derived_model_gap_m']
    ratio = pre['opening_ratio']
    report['archived_pregrasp'] = {'q_rad': pre['before']['q_rad'], 'opening_ratio': ratio,
        'mounted_rotation': rotation.tolist(), 'jaw_robot_m_recomputed': jaw.tolist(),
        'jaw_difference_from_saved_m': float(np.linalg.norm(jaw-pre['jaw_robot_m'])),
        'closing_axis_difference_from_saved': float(np.linalg.norm(rotation[:, 1]-pre['closing_axis_robot']))}
    for label, targets in [('old_fixed_cap', old_targets), ('new_fixed_cap_retrospective', new_targets)]:
        geo = assess_geometry(targets, jaw, rotation, up, ratio, gap/(2*ratio))
        geo.update(pad_span_geometry(targets, jaw, rotation, profile['tool']['jaw_point_link6_m'], profile['tool']['jaw_tip_link6_m']))
        report['archived_pregrasp'][label] = geo
    report['archived_pregrasp']['cap_shift_in_tool_axes_m'] = (delta @ rotation).tolist()
    scatter_allowance = sum(report['pair_scatter_m'].values())/2
    report['repeatability_only_comparison'] = {
        'sum_of_old_and_new_pair_radii_m': scatter_allowance,
        'shift_beyond_pair_radii_m': max(0., np.linalg.norm(delta)-scatter_allowance),
        'note': 'Observed two-frame scatter only, not a confidence interval or systematic-error bound.'}
    if old['display_rotation_cw'] == 90:
        pixel_delta = new_uv-old_uv
        report['mean_upright_pixel_shift_xy'] = [-float(pixel_delta[1]), float(pixel_delta[0])]
    # Full upright evidence and matched crop; only saved RGB pixels are used.
    all_frames = old_frames+new_frames
    centers = [np.array(row['target_uv_raw']) for row in old_rows+new_rows]
    low = np.floor(np.min(centers, axis=0)-65).astype(int)
    high = np.ceil(np.max(centers, axis=0)+65).astype(int)
    panels = []
    for i, frame in enumerate(all_frames):
        label = ('old' if i < 2 else 'new')+f'_{i%2}'
        rgb = frame['rgb'].copy()
        mask = frame['cap_mask'].astype(bool)
        my, mx = np.nonzero(mask)
        cap_box = (int(mx.min())-15, int(my.min())-15, int(mx.max())+16, int(my.max())+16)
        raw_crop = Image.fromarray(rgb).crop(cap_box).rotate(-old['display_rotation_cw'], expand=True)
        raw_crop.resize((raw_crop.width*4, raw_crop.height*4), Image.Resampling.NEAREST).save(args.output/f'{label}_raw_cap_crop_4x.png')
        rgb[mask & ~binary_erosion(mask)] = [0, 255, 255]
        image = Image.fromarray(rgb)
        draw = ImageDraw.Draw(image)
        for point, color in [(old_uv, 'orange'), (new_uv, 'magenta')]:
            x, y = point
            draw.line((x-6, y, x+6, y), fill=color, width=2)
            draw.line((x, y-6, x, y+6), fill=color, width=2)
        image.rotate(-old['display_rotation_cw'], expand=True).save(args.output/f'{label}_upright.png')
        crop = image.crop((*low, *high)).rotate(-old['display_rotation_cw'], expand=True)
        panel = Image.new('RGB', (crop.width, crop.height+24), 'white')
        panel.paste(crop, (0, 24))
        ImageDraw.Draw(panel).text((4, 5), label+' cyan=SAM', fill='black')
        panels.append(panel)
    sheet = Image.new('RGB', (sum(p.width for p in panels), max(p.height for p in panels)+25), 'white')
    x = 0
    for panel in panels:
        sheet.paste(panel, (x, 25)); x += panel.width
    ImageDraw.Draw(sheet).text((4, 5), 'Orange: old paired mean. Magenta: new paired mean. SAME old plane/calibration/height.', fill='black')
    sheet.save(args.output/'comparison.png')
    report['comparison_image'] = str((args.output/'comparison.png').resolve())
    (args.output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(args.output/'report.json'), 'shift_mm': report['mean_target_shift_norm_m']*1000,
                      'pixel_shift': report['mean_raw_pixel_shift_norm'], 'saved_jaw_FK_difference_mm': report['archived_pregrasp']['jaw_difference_from_saved_m']*1000}))


if __name__ == '__main__':
    main()
