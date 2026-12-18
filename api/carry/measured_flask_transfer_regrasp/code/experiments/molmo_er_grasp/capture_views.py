"""Save synchronized-enough stationary camera evidence, last checked 2026-10-12.

No motion or metric conversion. Registered display rotation is applied for review.
Overhead RGB remains qualitative when its metric calibration is refused. Timestamp
differences are reported; these sequential snapshots are not hardware synchronized.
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
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--cameras', nargs='+', default=['side', 'overhead'])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import identity, registry, vision
    from hub.motion import Arm
    arm = Arm(args.arm, token='')
    args.output.mkdir(parents=True, exist_ok=False)
    member = identity.current_member()
    published = registry.ROOT/'state/analysis'/member
    published.mkdir(parents=True, exist_ok=True)
    result = {'kind': 'stationary_multicamera_RGB_review', 'before': arm.state(),
              'frames': [], 'hardware_motion': False,
              'note': 'Sequential fresh RGB only; no unregistered camera metric conversion.'}
    for camera in args.cameras:
        frame = vision.snapshot(camera)
        if not 0 <= frame.age_s < 2:
            raise RuntimeError(f'Stale {camera} frame')
        info = next(x for x in registry.DEVICES['cameras'].values() if x['name'] == camera)
        rotation = int(info.get('rotate_cw_deg') or 0)
        raw = args.output/f'{camera}-raw.png'
        pic = Image.fromarray(frame.rgb)
        pic.save(raw)
        if rotation:
            pic = pic.rotate(-rotation, expand=True)
        name = f'views-{camera}-{time.time_ns()}.png'
        pic.save(args.output/name)
        pic.save(published/name)
        result['frames'].append({'camera': camera, 'frame_unix_s': frame.unix_s,
            'raw': str(raw), 'display_rotated_cw_deg': rotation,
            'image': str(args.output/name),
            'url': f'{registry.MONITOR_URL}/analysis/{member}/{name}'})
    result['after'] = arm.state()
    result['max_joint_change_rad'] = float(np.max(np.abs(
        np.asarray(result['after']['q_rad'])-result['before']['q_rad'])))
    result['timestamp_span_s'] = max(x['frame_unix_s'] for x in result['frames'])-min(x['frame_unix_s'] for x in result['frames'])
    result['stationary'] = result['max_joint_change_rad'] <= .0015
    (args.output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
