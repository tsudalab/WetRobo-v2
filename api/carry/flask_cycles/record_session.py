"""Continuously record actual camera evidence, independently of robot commands.

Created 2026-10-13. Camera-only: no arm API, lease, motion or outcome inference.
Finish by writing output/finish.json, or sending SIGTERM/SIGINT. Every accepted
frame and its hash are durably journaled before the next capture. Finalization
preserves elapsed camera time, including capture gaps, in a phone-playable MP4.
Use --finalize-only after an uncatchable interruption to encode saved evidence.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageFont


def atomic_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def append_json(path, value):
    with path.open('a') as stream:
        stream.write(json.dumps(value) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load_rows(output):
    rows = []
    lines=(output / 'frames.jsonl').read_text().splitlines(keepends=True)
    for index,line in enumerate(lines):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            # Only an interrupted final append can be omitted; corruption in
            # an earlier or fully written record must never be hidden.
            if index==len(lines)-1 and not line.endswith('\n'):
                break
            raise ValueError('Malformed complete frame ledger record')
        if sha(output / row['file']) != row['sha256']:
            raise ValueError(f"Saved frame hash mismatch: {row['file']}")
        if rows and row['frame_unix_s'] <= rows[-1]['frame_unix_s']:
            raise ValueError('Camera timestamps must strictly increase')
        rows.append(row)
    if not rows:
        raise ValueError('No recorded frames available for encoding')
    return rows


def encode(output, rows, end_unix_s, fps=5):
    """Encode source durations at 1x, repeating previous real frames across gaps."""
    annotated = output / 'annotated'
    annotated.mkdir(exist_ok=True)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 17)
    except OSError:
        font = ImageFont.load_default()
    with Image.open(output / rows[0]['file']) as first:
        size = (first.width + first.width % 2, first.height + first.height % 2 + 60)
    gaps = [b['frame_unix_s'] - a['frame_unix_s'] for a, b in zip(rows, rows[1:])]
    # A short final hold allows the final cleanup frame to remain visible.
    tail = max(.2, end_unix_s - rows[-1]['frame_unix_s'])
    durations = gaps + [tail]
    with (output / 'frames.ffconcat').open('w') as listing:
        listing.write('ffconcat version 1.0\n')
        for index, (row, duration) in enumerate(zip(rows, durations)):
            with Image.open(output / row['file']) as source:
                frame = Image.new('RGB', size, '#121b27')
                frame.paste(source.convert('RGB'), (0, 60))
            draw = ImageDraw.Draw(frame)
            stamp = datetime.fromtimestamp(row['frame_unix_s'], timezone.utc).isoformat(timespec='milliseconds')
            draw.text((8, 5), f'ACTUAL CAMERA | {stamp}', fill='white', font=font)
            draw.text((8, 31), '1x speed | Previous real frame held between captures', fill='#b7cee8', font=font)
            name = f'annotated/frame-{index:07}.jpg'
            frame.save(output / name, quality=88)
            listing.write(f"file '{name}'\noption framerate 1000\nduration {duration:.6f}\n")
        listing.write(f"file 'annotated/frame-{len(rows)-1:07}.jpg'\noption framerate 1000\n")
    duration = sum(durations)
    movie = output / 'session.mp4'
    with (output / 'ffmpeg.log').open('w') as log:
        subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-y', '-v', 'warning',
            '-f', 'concat', '-safe', '0', '-i', str(output / 'frames.ffconcat'),
            '-vf', f'fps={fps}', '-t', str(math.ceil(duration * fps) / fps),
            '-an', '-c:v', 'libx264', '-threads', '2', '-preset', 'fast', '-crf', '22',
            '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(movie)],
            stdout=log, stderr=subprocess.STDOUT, check=True)
    return {'movie_file': movie.name, 'movie_sha256': sha(movie),
            'movie_bytes': movie.stat().st_size, 'source_duration_s': duration,
            'maximum_frame_gap_s': max(gaps, default=0), 'fps': fps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--camera', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--finalize-only', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    sys.path.insert(0, str(args.hub_root))
    from hub import vision, registry, identity
    member = identity.current_member()
    interrupted = []
    def stop(signum, _frame):
        interrupted.append(signum)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if args.finalize_only:
        state = json.loads((output / 'session.json').read_text())
        if state['camera'] != args.camera or state['member'] != member:
            raise ValueError('Saved session camera/member does not match')
        rows = load_rows(output)
        state.update(status='recovering_saved_evidence', end_reason='finalize_only')
        state.setdefault('ended_unix_s', rows[-1]['received_unix_s'])
    else:
        output.mkdir(parents=True, exist_ok=False)
        camera = next(v for v in registry.DEVICES['cameras'].values() if v['name'] == args.camera)
        rotation = int(camera.get('rotate_cw_deg') or 0)
        state = {'kind': 'continuous_actual_camera_session', 'camera': args.camera,
                 'member': member, 'started_unix_s': time.time(), 'status': 'recording',
                 'pid': os.getpid(), 'camera_rotation_cw_deg': rotation,
                 'caption_language': 'en', 'speed': 1, 'hardware_actions': False}
        atomic_json(output / 'session.json', state)
        rows = []
        finish_seen = None
        end_reason = None
        try:
            while True:
                if interrupted:
                    end_reason = f'signal_{interrupted[0]}'
                    break
                if (output / 'finish.json').exists() and finish_seen is None:
                    finish_seen = time.time()
                    state['finish_requested_unix_s'] = finish_seen
                if finish_seen is not None and time.time() - finish_seen >= 1:
                    end_reason = 'finish_file'
                    break
                tick = time.monotonic()
                try:
                    frame = vision.snapshot(args.camera)
                    if 0 <= frame.age_s < 2 and (not rows or frame.unix_s > rows[-1]['frame_unix_s']):
                        pic = Image.fromarray(frame.rgb).rotate(-rotation, expand=True)
                        pic.thumbnail((960, 720))
                        name = f'frame-{len(rows):07}.jpg'
                        temporary = output / (name + '.tmp')
                        with temporary.open('wb') as stream:
                            pic.save(stream, format='JPEG', quality=90)
                            stream.flush()
                            os.fsync(stream.fileno())
                        temporary.replace(output / name)
                        row = {'frame_unix_s': frame.unix_s, 'received_unix_s': time.time(),
                               'file': name, 'sha256': sha(output / name)}
                        append_json(output / 'frames.jsonl', row)
                        rows.append(row)
                        atomic_json(output / 'status.json', {'status': 'recording',
                            'frame_count': len(rows), 'latest_frame': row,
                            'updated_unix_s': time.time()})
                except Exception as exc:
                    append_json(output / 'errors.jsonl', {'unix_s': time.time(), 'error': repr(exc)})
                time.sleep(max(0, .2 - (time.monotonic() - tick)))
        except BaseException as exc:
            end_reason = f'exception:{type(exc).__name__}'
            append_json(output / 'errors.jsonl', {'unix_s': time.time(), 'error': repr(exc)})
        finally:
            state.update(ended_unix_s=time.time(), end_reason=end_reason, status='finalizing',
                         frame_count=len(rows), interrupted=bool(interrupted))
            atomic_json(output / 'session.json', state)
    if not rows:
        state.update(status='no_frames', error='No usable camera frames; no movie produced')
        atomic_json(output / 'session.json', state)
        raise SystemExit(2)
    state.update(encode(output, rows, state['ended_unix_s']))
    name = f'actual-session-{int(state["started_unix_s"] * 1e6)}'
    public = registry.ROOT / 'state/analysis' / member
    public.mkdir(parents=True, exist_ok=True)
    # Publish atomically so a phone cannot download a partially copied movie.
    for source, target in [(output / 'session.mp4', public / f'{name}.mp4'),
                           (output / rows[-1]['file'], public / f'{name}.jpg')]:
        temporary = target.with_suffix(target.suffix + '.tmp')
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    state.update(status='published', frame_count=len(rows), frames=rows,
        url=f'{registry.MONITOR_URL}/analysis/{member}/{name}.mp4',
        manifest_url=f'{registry.MONITOR_URL}/analysis/{member}/{name}.json',
        post_finish_frame=bool(state.get('finish_requested_unix_s') and
            rows[-1]['frame_unix_s'] > state['finish_requested_unix_s']),
        continuous_recording=True,
        limitations=['Host/broker timestamps, not hardware synchronized.',
            'Capture gaps retain elapsed duration using the preceding actual frame.',
            'No generated intermediate images. Timing quantized to 5 fps.',
            'Recording proves camera evidence only, not task success or autonomous execution.'])
    atomic_json(output / 'manifest.json', state)
    atomic_json(public / f'{name}.json', state)
    atomic_json(output / 'session.json', {k: v for k, v in state.items() if k != 'frames'})
    print(json.dumps({k: v for k, v in state.items() if k != 'frames'}), flush=True)


if __name__ == '__main__':
    main()
