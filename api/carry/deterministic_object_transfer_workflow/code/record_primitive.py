"""Record one complete subprocess primitive, including failure and cleanup.

Created 2026-10-13. Records actual camera frames until the child exits, rather
than a fixed clip that can finish before the lift. No actuator API is used here;
the explicitly supplied child retains its own lease, preflight and guards.
Elapsed time includes planning; native logs separately describe physical motion.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('command', nargs=argparse.REMAINDER)
    a = p.parse_args()
    command = a.command[1:] if a.command[:1] == ['--'] else a.command
    if not command:
        p.error('An explicit primitive command is required')
    sys.path.insert(0, str(a.hub_root))
    from hub import vision, registry, identity
    a.output.mkdir(parents=True, exist_ok=False)
    camera = next(v for v in registry.DEVICES['cameras'].values() if v['name'] == a.camera)
    rotation = int(camera.get('rotate_cw_deg') or 0)
    rows, errors = [], []
    def capture():
        try:
            f = vision.snapshot(a.camera)
            if not 0 <= f.age_s < 2 or (rows and f.unix_s <= rows[-1]['frame_unix_s']):
                return
            pic = Image.fromarray(f.rgb).rotate(-rotation, expand=True)
            pic.thumbnail((960, 720))
            name = f'frame-{len(rows):05}.jpg'
            path = a.output/name
            pic.save(path)
            rows.append({'frame_unix_s': f.unix_s, 'file': name,
                         'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
            with (a.output/'frames.jsonl').open('a') as ledger:
                ledger.write(json.dumps(rows[-1])+'\n')
        except Exception as exc:
            errors.append({'unix_s': time.time(), 'error': str(exc)})
    capture()
    if not rows:
        raise RuntimeError('No usable initial recording frame; primitive not started')
    began = time.time()
    (a.output/'process.json').write_text(json.dumps({'command':command,'started_unix_s':began,'status':'starting'})+'\n')
    with (a.output/'stdout.txt').open('w') as out:
        child = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT)
        while child.poll() is None:
            capture()
            time.sleep(.2)
        code = child.wait()
    ended = time.time()
    (a.output/'process.json').write_text(json.dumps({'command':command,'started_unix_s':began,
        'ended_unix_s':ended,'elapsed_s':ended-began,'exit_code':code,'status':'child_finished'})+'\n')
    # Include post-cleanup evidence, not merely a recently cached pre-hold frame.
    until = time.monotonic()+1
    while time.monotonic() < until:
        capture()
        time.sleep(.2)
    pictures = []
    for row in rows:
        pic = Image.open(a.output/row['file']).convert('RGB')
        ImageDraw.Draw(pic).text((8, 8), f'ACTUAL CAMERA / {row["frame_unix_s"]:.3f}',
                                fill='yellow', stroke_width=2, stroke_fill='black')
        pic.thumbnail((640,480))
        pictures.append(pic.convert('P',palette=Image.Palette.ADAPTIVE,colors=96))
    gaps = [b['frame_unix_s']-v['frame_unix_s'] for v,b in zip(rows,rows[1:])]
    name = f'actual-cycle-{time.time_ns()}.gif'
    durations = [max(20, round(g*1000)) for g in gaps]+[300]
    pictures[0].save(a.output/name, save_all=True, append_images=pictures[1:],
                     duration=durations, loop=0)
    member = identity.current_member()
    public = registry.ROOT/'state/analysis'/member/name
    public.write_bytes((a.output/name).read_bytes())
    result = {'kind': 'actual_camera_primitive_recording', 'camera': a.camera,
              'command': command, 'exit_code': code, 'started_unix_s': began,
              'ended_unix_s': ended, 'elapsed_s': ended-began, 'frames': rows,
              'frame_count': len(rows), 'maximum_frame_gap_s': max(gaps, default=None),
              'post_cleanup_frame': rows[-1]['frame_unix_s'] > ended,
              'capture_errors': errors,
              'url': f'{registry.MONITOR_URL}/analysis/{member}/{name}',
              'limitations': 'Host/broker timestamps; not hardware-synchronized; no outcome inferred.'}
    (a.output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('frames','command')}))
    raise SystemExit(code)


if __name__ == '__main__':
    main()
