"""Record timestamped actual camera frames without robot access, 2026-10-12.

For reviewing brief physical actions. Sequential broker snapshots, not hardware
synchronization. GIF timing follows frame timestamps; missing frames are reported.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--camera', default='side')
    p.add_argument('--seconds', type=float, default=15)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if not 1 <= a.seconds <= 60:
        raise ValueError('Duration must be 1 to 60 seconds')
    sys.path.insert(0, str(a.hub_root))
    from hub import vision, registry, identity
    a.output.mkdir(parents=True, exist_ok=False)
    camera = next(v for v in registry.DEVICES['cameras'].values() if v['name'] == a.camera)
    rotation = int(camera.get('rotate_cw_deg') or 0)
    frames, rows = [], []
    deadline = time.monotonic() + a.seconds
    while time.monotonic() < deadline:
        frame = vision.snapshot(a.camera)
        if 0 <= frame.age_s < 2 and (not rows or frame.unix_s > rows[-1]['frame_unix_s']):
            pic = Image.fromarray(frame.rgb).rotate(-rotation, expand=True)
            pic.thumbnail((960, 720))
            name = f'frame-{len(frames):04}.jpg'
            pic.save(a.output/name)
            ImageDraw.Draw(pic).text((8, 8), f'ACTUAL CAMERA / timestamp {frame.unix_s:.3f}', fill='yellow', stroke_width=2, stroke_fill='black')
            frames.append(pic)
            rows.append({'frame_unix_s': frame.unix_s, 'file': name})
        time.sleep(.12)
    if len(frames) < 2:
        raise RuntimeError('No usable distinct frame sequence')
    durations = [max(20, round((b['frame_unix_s']-a['frame_unix_s'])*1000)) for a,b in zip(rows, rows[1:])]
    durations.append(durations[-1])
    name = f'actual-{a.camera}-{time.time_ns()}.gif'
    frames[0].save(a.output/name, save_all=True, append_images=frames[1:], duration=durations, loop=0)
    member = identity.current_member()
    published = registry.ROOT/'state/analysis'/member/name
    published.write_bytes((a.output/name).read_bytes())
    result = {'kind': 'actual_camera_recording', 'camera': a.camera, 'frames': rows,
              'frame_count': len(frames), 'maximum_frame_gap_s': max(durations[:-1])/1000,
              'url': f'{registry.MONITOR_URL}/analysis/{member}/{name}',
              'robot_commands': False}
    (a.output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k != 'frames'}))


if __name__ == '__main__':
    main()
