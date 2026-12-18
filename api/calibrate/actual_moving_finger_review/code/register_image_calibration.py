"""Register an operator-authorized CAD image fit after held-out validation, 2026-10-10.

Requires an unchanged baseline transform, >=30 mm independent pose separation,
and <=3 px 95th-percentile residual in both moving-finger silhouette regions.
Saves original registration and profile beside its audit. Commands no motion.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import registry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('fit', type=Path)
    parser.add_argument('validation', type=Path)
    args = parser.parse_args()
    fit, val = [json.loads(p.read_text()) for p in (args.fit, args.validation)]
    separation = float(np.linalg.norm(np.asarray(fit['origin'])-val['origin']))
    if not val['validation_only'] or separation < .03 or val['mean_iou'] < .6 or any(r['p95_pixel'] > 3 for r in val['symmetric_region_distance']):
        raise RuntimeError('Independent validation is insufficient')
    camera_path = registry.ROOT/'registry/calibration/side.json'
    arm_path = registry.ROOT/'arms/arm1.json'
    camera, profile = [json.loads(p.read_text()) for p in (camera_path, arm_path)]
    if not camera['accepted'] or not np.allclose(camera['T_robot_camera'], fit['original_calibration']['T_robot_camera'], atol=1e-9):
        raise RuntimeError('Baseline camera registration changed')
    if not np.allclose(val['candidate_transform'], fit['candidate_transform']):
        raise RuntimeError('Validation belongs to another candidate')
    output = Path(__file__).with_name(f'calibration-registration-{time.time_ns()}.json')
    report = {'previous_camera':camera, 'previous_profile':profile, 'fit':str(args.fit), 'validation':str(args.validation), 'separation_m':separation}
    output.write_text(json.dumps(report, indent=2)+'\n')
    shift = np.asarray(fit['candidate_transform'])[:3, 3]-np.asarray(camera['T_robot_camera'])[:3, 3]
    camera['T_robot_camera'] = fit['candidate_transform']
    camera['centre_check_offset_robot_m'] = (np.asarray(camera.get('centre_check_offset_robot_m', [0.,0.,0.]))+shift).tolist()
    camera['cad_image_refinement'] = {'when_unix_s':time.time(), 'operator':'labowner', 'evidence':str(output),
        'method':'Paired open/closed CAD silhouette fit; registered rotation retained; independent translated pose validation',
        'translation_correction_m':shift.tolist(), 'held_out_mean_iou':val['mean_iou'],
        'held_out_region_residuals':val['symmetric_region_distance'], 'pose_separation_m':separation,
        'scope':'Validated at downward tool orientation; image residual is not a depth-accuracy guarantee'}
    profile['tool']['mount_rotation_deg'] = fit['mount_rotation_deg']
    profile['tool']['mount_rotation_note'] = f'CAD open/closed silhouette fit authorized by labowner, held-out translated-pose validation. Evidence: {output}'
    for path, value in [(camera_path, camera), (arm_path, profile)]:
        temp = path.with_suffix('.pending')
        temp.write_text(json.dumps(value, indent=2)+'\n')
        temp.replace(path)
    print(json.dumps({'registered':True, 'audit':str(output), 'translation_correction_m':shift.tolist(), 'mount_deg':fit['mount_rotation_deg']}, indent=2))


if __name__ == '__main__':
    main()
