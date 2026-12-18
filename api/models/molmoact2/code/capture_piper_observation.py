"""Save real Piper observations before policy-interface experiments, without motion.

Last checked: 2026-10-10. Stores the measured SE(3) matrix and named camera frames;
does not invent a source-robot state, infer Euler conventions, acquire a lease,
or send actions. Camera and RPC acquisition times are recorded, not claimed to
be hardware-synchronized. Run locally on the robot host.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', required=True)
    parser.add_argument('--camera', action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root.resolve()))
    from hub import armclient, registry, vision

    profile = next(p for p in registry.arms() if p['name'] == args.arm)
    rpc = armclient.connect(args.arm, token='')
    side = profile['side']
    args.output.mkdir(parents=True, exist_ok=False)

    def measure():
        started = time.time()
        q = np.asarray(getattr(rpc, f'get_{side}_joint_positions')(), float)
        pose = getattr(rpc, f'get_{side}_ee_pose')()
        return {'read_started_unix_s': started, 'q_rad': q.tolist(),
                'ee_translation_robot_m': np.asarray(pose.translation()).tolist(),
                'ee_rotation_matrix_robot_from_api_site': np.asarray(pose.rotation().as_matrix()).tolist(),
                'gripper_ratio': float(getattr(rpc, f'get_{side}_gripper_exact')()),
                'read_finished_unix_s': time.time()}

    report = {'hardware_actions': False, 'lease_acquired': False,
              'policy_inference': False, 'arm': args.arm, 'profile': profile,
              'source_policy_state_mapping': None, 'before': measure(), 'images': []}
    for camera in args.camera:
        frame = vision.snapshot(camera)
        image_path = args.output / f'{camera}.png'
        Image.fromarray(frame.rgb).save(image_path)
        report['images'].append({'camera': camera, 'path': str(image_path.resolve()),
            'timestamp_unix_s': frame.unix_s, 'age_at_read_s': frame.age_s,
            'raw_unrotated': True, 'size_wh': [frame.rgb.shape[1], frame.rgb.shape[0]],
            'sha256': hashlib.sha256(image_path.read_bytes()).hexdigest()})
    report['after'] = measure()
    report['max_joint_difference_rad'] = float(np.max(np.abs(
        np.asarray(report['after']['q_rad']) - np.asarray(report['before']['q_rad']))))
    report['limitations'] = ['No hardware synchronization asserted',
        'API site reference is preserved; source-model TCP and frame mapping unresolved',
        'This is an observation, not a demonstration or a model command']
    output = args.output / 'observation.json'
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'report': str(output), 'hardware_actions': False,
                      'max_joint_difference_rad': report['max_joint_difference_rad']}))


if __name__ == '__main__':
    main()
