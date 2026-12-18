"""Derive a horizontal return from two episode localizations, 2026-10-13.

Read-only: mean measured target rays at their documented height hypothesis,
current runtime vertical and accepted camera calibration. No remembered joints,
actuation, path authorization, or claim that a pre-grasp target is tracked now.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import time

import numpy as np

from workflow import atomic_json


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def summarize(path, arm, camera, calibration):
    path = Path(path).resolve()
    data = json.loads(path.read_text())
    if (data.get('arm'), data.get('camera')) != (arm, camera):
        raise ValueError('Localization belongs to a different arm/camera')
    transform = np.asarray(calibration['T_robot_camera'])
    if (not np.allclose(data['camera_to_robot_rotation'], transform[:3, :3], atol=1e-12, rtol=0) or
            not np.allclose(data['camera_origin_robot_m'], transform[:3, 3], atol=1e-12, rtol=0)):
        raise ValueError('Localization transform differs from current accepted calibration')
    samples = data.get('target_observations', [])
    points = np.asarray([s['target_robot_m'] for s in samples], dtype=float)
    times = [s['frame_unix_s'] for s in samples]
    if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 2 or
            not np.isfinite(points).all() or not np.isfinite(times).all() or
            len(set(times)) != len(times)):
        raise ValueError('At least two distinct finite measured target observations required')
    for sample in samples:
        if file_hash(sample['raw_image']) != sample['sha256']:
            raise ValueError('Localization image provenance changed')
    mean = points.mean(axis=0)
    return {'source': str(path), 'sha256': file_hash(path), 'object_part': data['object'],
            'localization': data['localization'], 'mean_target_robot_m': mean.tolist(),
            'sample_count': len(samples), 'frame_unix_s': times,
            'max_deviation_from_mean_m': float(np.linalg.norm(points-mean, axis=1).max()),
            'height_hypothesis_m': data.get('height_hypothesis_m'),
            'height_provenance': 'Copied hypothesis from source ray-plane localization; not measured object height',
            'anchor_image_url': data.get('anchor_image_url')}


def plan(original, current, base_config, output):
    config = json.loads(Path(base_config).read_text())
    root, arm, camera = Path(config['hub_root']), config['arm'], config['camera']
    arm_path = root/'arms'/(arm+'.json')
    calibration_path = root/'registry/calibration'/(camera+'.json')
    facts = json.loads(arm_path.read_text())
    calibration = json.loads(calibration_path.read_text())
    if calibration.get('accepted') is not True or calibration.get('arm') != arm:
        raise ValueError('Current accepted calibration for this arm required')
    up = np.asarray(facts['frame']['vertical_m'], dtype=float)
    if up.shape != (3,) or not np.isfinite(up).all() or np.linalg.norm(up) <= 0:
        raise ValueError('Runtime vertical is invalid')
    up /= np.linalg.norm(up)
    origin, present = [summarize(p, arm, camera, calibration) for p in (original, current)]
    if (origin['object_part'] != present['object_part'] or
            origin['height_hypothesis_m'] != present['height_hypothesis_m'] or
            max(origin['frame_unix_s']) >= min(present['frame_unix_s'])):
        raise ValueError('Return requires same object reference/height hypothesis and ordered episode observations')
    full_delta = np.asarray(origin['mean_target_robot_m'])-present['mean_target_robot_m']
    vertical = float(full_delta@up)
    delta = full_delta-up*vertical
    distance = float(np.linalg.norm(delta))
    if not .01 <= distance <= .07:
        raise ValueError(f'Measured horizontal return {distance:.6f} m outside requested 0.01–0.07 m bound')
    output = Path(output).resolve(); output.mkdir(parents=True, exist_ok=False)
    result = {'hardware_actions': False, 'created_at_s': time.time(), 'arm': arm, 'camera': camera,
        'method': 'Arithmetic mean of source target_observations; horizontal projection using runtime vertical',
        'original': origin, 'current_pregrasp': present,
        'runtime_vertical_robot': up.tolist(), 'runtime_arm_profile_sha256': file_hash(arm_path),
        'accepted_calibration_sha256': file_hash(calibration_path),
        'full_target_delta_robot_m': full_delta.tolist(), 'discarded_vertical_delta_m': vertical,
        'relative_delta_robot_m': delta.tolist(), 'direction': (delta/distance).tolist(),
        'distance_m': distance, 'original_goal_robot_m': origin['mean_target_robot_m'],
        'limitation': 'Current reference was localized before grasp; held attachment and native path/lease/guards '
                      'must be checked independently. Height hypothesis and calibration uncertainty remain.',
        'joint_angles_used_for_command': False}
    config = copy.deepcopy(config)
    config['task']['relative_delta_robot_m'] = delta.tolist()
    config['direction_source'] = str(output/'metrics.json')
    config['return_reference'] = {'original_observation': origin['source'],
                                'current_pregrasp_observation': present['source'],
                                'original_goal_robot_m': origin['mean_target_robot_m']}
    atomic_json(output/'metrics.json', result)
    atomic_json(output/'dispatch_config.json', config)
    atomic_json(output/'carry_direction.json', {'direction': result['direction'], 'distance_m': distance})
    return {'metrics': str(output/'metrics.json'), 'config': str(output/'dispatch_config.json'),
            'direction': result['direction'], 'distance_m': distance,
            'relative_delta_robot_m': delta.tolist(), 'hardware_actions': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('original', 'current', 'base-config', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(plan(args.original, args.current, args.base_config, args.output), indent=2))


if __name__ == '__main__':
    main()
