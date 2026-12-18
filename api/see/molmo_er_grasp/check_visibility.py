"""Record fresh camera brightness and stationary arm state without moving.

Created 2026-10-11 after RGB became black while depth/timestamps continued.
Brightness documents missing visual evidence; it does not identify the cause
or certify that a brighter image is suitable for grasping.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import identity, registry, vision
    from hub.motion import Arm
    observation = json.loads((args.run_dir/'observation.json').read_text())
    arm = Arm(observation['arm'])
    frame = vision.snapshot(observation['camera'])
    age = frame.age_s
    if not 0 <= age < 2:
        raise RuntimeError('Camera observation is stale')
    folder = args.run_dir/f'visibility-{time.time_ns()}'
    folder.mkdir()
    name = folder.name+'.jpg'
    member = identity.current_member()
    published = registry.ROOT/'state/analysis'/member
    Image.fromarray(frame.rgb).save(folder/name)
    Image.fromarray(frame.rgb).save(published/name)
    value = frame.rgb.max(axis=2)
    report = {'robot_motion_executed': False, 'arm': arm.state(),
              'camera': frame.camera, 'frame_unix_s': frame.unix_s,
              'capture_age_s': age, 'rgb_mean': float(frame.rgb.mean()),
              'rgb_max': int(frame.rgb.max()),
              'fraction_pixels_all_channels_below_8': float(np.mean(value < 8)),
              'depth_valid_fraction': float(vision.valid_depth(frame.depth).mean()),
              'near_black': bool(np.mean(value < 8) > .99),
              'image_url': f'{registry.MONITOR_URL}/analysis/{member}/{name}',
              'note': 'Brightness alone does not establish lighting or camera failure as the cause.'}
    (folder/'visibility.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(folder/'visibility.json'), **report}, indent=2))


if __name__ == '__main__':
    main()
