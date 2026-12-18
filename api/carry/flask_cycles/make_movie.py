"""Assemble an honest chaptered movie from timestamped actual bench captures.

Created 2026-10-13. No robot actions and no synthesized scene frames. Motion
chapters retain every source interval at a declared playback speed; gaps between
recordings are cuts, not continuous footage. Search is a labelled still-image
diagnostic, because no continuous search recording exists. Fixed editorial inset
coordinates are presentation only and never an input to robot control.
English captions revised 2026-10-13; original footage and edit timing retained.
"""
import argparse
import bisect
from datetime import datetime
import hashlib
import html
import json
import math
from pathlib import Path
import shutil
import subprocess
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
W, H, FPS = 960, 880, 12


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def chapters():
    return [
        ('still', 'run01/localize_point/anchors.jpg', '01 Find and localize the flask',
         'Actual localization still: green = jaw center; pink = cap. Search is shown as a still image.'),
        ('clip', 'run01/descent_video', '02 Lower the fingers', 'Supervised trial with visual reviews. Gaps between recordings have been cut.'),
        ('clip', 'run01/close_video', '03 Close over about one second', 'Jaw opening alone does not prove a grasp. Confirm the object lifts in the next clip.'),
        ('clip', 'run01/lift_video', '04 Lift the flask', 'The flask visibly leaves the table together with the fingers.'),
        ('clip', 'run01/carry_video2', '05 Move about 5 cm', 'Estimated horizontal cap displacement between placements: 48.6 mm, subject to measurement error.'),
        ('clip', 'run01/place_video', '06 Lower at the new location', 'Bound the descent while monitoring arm load and measured position.'),
        ('clip', 'run01/release_video', '07 Set down and open the fingers', 'Visually confirm that the flask is supported before opening.'),
        ('clip', 'run01/empty_retreat_video', '08 Raise the empty fingers', 'Lift clear first; avoid moving sideways while pressing against the table.'),
        ('still', 'run01/destination_instance/anchors.jpg', '09 Find the flask again', 'Use a saved appearance example to detect the cap in a new image.'),
        ('clip', 'run01/regrasp_descent_video', '10 Lower at the new grasp location', 'Use the newly measured target position rather than replaying old coordinates.'),
        ('clip', 'run01/regrasp_close_video', '11 Grasp again', 'The closing command lasts about one second. This clip also includes checks before and after.'),
        ('clip', 'run01/regrasp_lift_video', '12 Lift again', 'Actual footage confirms a new grasp and lift at the destination.'),
        ('clip', 'run02/extra_lift_video', '13 Raise further before returning', 'The flask-body path check found insufficient clearance, prompting an additional lift.'),
        ('clip', 'run02/carry_video2', '14 Move back toward the start', 'Return cap displacement: 58.1 mm. The final location does not exactly match the start.'),
        ('clip', 'run02/place_video', '15 Lower at the return location', 'Remeasure height after descending, then perform the remaining bounded descent.'),
        ('clip', 'run02/release_video', '16 Release: round trip complete', 'This completes the requested sequence: find, lift, transfer, grasp again, and return.'),
        ('card', '', 'Appendix: another grasp after returning', 'One subsequent grasp missed. The following clips show the failure and recovery.'),
        ('clip', 'run02/regrasp_lift_video', '17 Missed grasp: flask stays on the table', 'The jaw opening was stable, but the object did not lift.'),
        ('clip', 'run02/contact_depth_video', '18 After reapproaching, lower further', 'Reopening, relocalization and reapproach are omitted. Additional measured descent: 6.2 mm.'),
        ('clip', 'run02/recovery_close_video', '19 Correct the depth and grasp again', 'Modeled fingertip height in this trial: about 2.0 mm above the table, not a universal setting.'),
        ('clip', 'run02/recovery_lift_video', '20 The corrected grasp lifts the flask', 'Lifting was visually confirmed in 3 of the 4 grasp attempts.'),
        ('clip', 'run02/park_lower_video2', '21 Return the flask to the table', 'Set the flask down before opening the fingers at the end of the trial.'),
        ('clip', 'run02/park_release_video', '22 Open the fingers', 'Leave the flask resting on the table.'),
        ('clip', 'run02/park_retreat_video', '23 Raise the fingers and finish', 'Supervised experiment; this does not establish unattended reliability or a measured speedup.'),
    ]


def compose(pic, title, note, stamp, speed, is_still=False):
    canvas = Image.new('RGB', (W, H), '#121b27')
    draw = ImageDraw.Draw(canvas)
    draw.text((20, 9), title, font=ImageFont.truetype(FONT, 28), fill='white')
    label = ('Localization still' if pic is not None else 'Chapter card') if is_still else f'Actual footage / {speed:g}x speed'
    draw.text((20, 51), f'{label}  |  Edited: gaps between recordings omitted  |  {stamp}',
              font=ImageFont.truetype(FONT, 17), fill='#b7cee8')
    if pic is not None:
        pic = pic.convert('RGB').resize((960, 720))
        canvas.paste(pic, (0, 88))
        # Same source image, enlarged. Never used for localization/control.
        crop = pic.crop((260, 385, 510, 615)).resize((350, 322))
        canvas.paste(crop, (15, 122))
        draw.rectangle((14, 121, 366, 445), outline='#a9c9f6', width=2)
        draw.rectangle((15, 122, 365, 148), fill='#121b27')
        draw.text((22, 124), 'Magnified from the same frame', font=ImageFont.truetype(FONT, 17), fill='white')
    else:
        draw.text((35, 365), 'Further testing: a missed grasp and recovery',
                  font=ImageFont.truetype(FONT, 32), fill='white')
    # Wrap at word boundaries using the rendered width.
    font = ImageFont.truetype(FONT, 19)
    lines, line = [], ''
    for word in note.split():
        candidate = f'{line} {word}'.strip()
        if draw.textlength(candidate, font=font) > W - 40:
            lines.append(line); line = word
        else:
            line = candidate
    lines.append(line)
    for i, line in enumerate(lines):
        draw.text((20, 817+i*25), line, font=font, fill='white')
    return canvas


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--speed', type=float, default=2)
    p.add_argument('--publish-directory', type=Path)
    a = p.parse_args()
    if not 0 < a.speed <= 8:
        p.error('speed must be in (0, 8]')
    a.output.mkdir(parents=True, exist_ok=False)
    movie = a.output/'flask-roundtrip.mp4'
    encoder = subprocess.Popen(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
        '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an', '-c:v', 'libx264',
        '-threads', '2', '-preset', 'fast', '-crf', '21', '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart', str(movie)], stdin=subprocess.PIPE)
    manifest = {'kind': 'edited_actual_camera_roundtrip', 'motion_speed': a.speed, 'caption_language': 'en',
        'continuous_recording': False, 'search_is_still_diagnostic': True,
        'motion_interpolation': 'previous measured frame held; no generated intermediate image',
        'chapters': [], 'limitations': [
            'Human/LLM review, failed preflights and development gaps are omitted.',
            'Initial camera search was not continuously recorded; original annotated still shown.',
            'Appendix omits reopen, relocalization and reapproach before depth correction.',
            'Return empty-retreat recording was incomplete and is not used.',
            'Measured cap shifts include calibration and assumed height-plane error.']}
    count = 0
    try:
        for idx, (kind, source, title, note) in enumerate(chapters()):
            row = {'title': title, 'note': note, 'kind': kind, 'source': source,
                   'movie_start_s': count/FPS}
            if kind == 'clip':
                folder = ROOT/source
                report = json.loads((folder/'report.json').read_text())
                frames = report['frames']
                if not frames:
                    raise ValueError(f'No frames: {folder}')
                times = [f['frame_unix_s'] for f in frames]
                if any(b <= v for v, b in zip(times, times[1:])):
                    raise ValueError('Non-monotonic frame timestamps')
                for f in frames:
                    if sha(folder/f['file']) != f['sha256']:
                        raise ValueError(f"Source hash mismatch: {folder/f['file']}")
                row.update({'report_sha256': sha(folder/'report.json'), 'source_frames': frames,
                    'source_start_s': times[0], 'source_end_s': times[-1],
                    'maximum_source_gap_s': max(b-v for v,b in zip(times, times[1:]))})
                duration = (times[-1]-times[0]+.25)/a.speed
                cached_idx, rendered = None, None
                for n in range(math.ceil(duration*FPS)):
                    fi = min(len(frames)-1, bisect.bisect_right(times, times[0]+n/FPS*a.speed)-1)
                    if fi != cached_idx:
                        stamp = datetime.fromtimestamp(times[fi], ZoneInfo('Asia/Tokyo')).strftime('%H:%M:%S JST')
                        rendered = compose(Image.open(folder/frames[fi]['file']), title, note, stamp, a.speed)
                        cached_idx = fi
                        if n == 0: rendered.save(a.output/f'chapter-{idx+1:02}.jpg')
                    encoder.stdin.write(rendered.tobytes()); count += 1
            else:
                pic = Image.open(ROOT/source) if source else None
                if source: row['source_sha256'] = sha(ROOT/source)
                rendered = compose(pic, title, note, '2026-10-13', a.speed, is_still=True)
                rendered.save(a.output/f'chapter-{idx+1:02}.jpg')
                for _ in range(FPS*5):
                    encoder.stdin.write(rendered.tobytes()); count += 1
            row['movie_end_s'] = count/FPS
            manifest['chapters'].append(row)
            print(f'{idx+1}/{len(chapters())}: {title}', flush=True)
    finally:
        encoder.stdin.close()
    if encoder.wait() != 0: raise RuntimeError('ffmpeg failed')
    manifest.update({'duration_s': count/FPS, 'movie_sha256': sha(movie),
                     'bytes': movie.stat().st_size})
    (a.output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    thumbs = Image.new('RGB', (960, math.ceil(len(chapters())/3)*294))
    for i, f in enumerate(sorted(a.output.glob('chapter-*.jpg'))):
        thumbs.paste(Image.open(f).resize((320, 294)), ((i%3)*320, (i//3)*294))
    thumbs.save(a.output/'chapters.jpg')
    if a.publish_directory:
        a.publish_directory.mkdir(parents=True, exist_ok=True)
        for src, name in [(movie, 'flask-roundtrip-20261013-en.mp4'),
                          (a.output/'manifest.json', 'flask-roundtrip-20261013-en.json'),
                          (a.output/'chapter-05.jpg', 'flask-roundtrip-20261013-en.jpg')]:
            shutil.copy2(src, a.publish_directory/name)
        page = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
            '<title>Flask search and round-trip transfer</title><style>body{max-width:960px;margin:24px auto;padding:0 16px;font:18px system-ui;background:#121b27;color:white}video{width:100%}a{color:#9ed0ff}li{margin:12px 0}</style>',
            '<h1>Find → Lift → Transfer → Grasp again → Return</h1>',
            f'<p>Edited actual footage from October 13, 2026, at {a.speed:g}x speed. Gaps between recordings are omitted. Search is shown using actual localization stills. This is not a continuous unattended run.</p>',
            '<video controls playsinline preload="metadata" poster="flask-roundtrip-20261013.jpg" src="flask-roundtrip-20261013.mp4"></video>',
            '<p>The appendix includes a subsequent missed grasp and recovery after an additional measured descent of 6.2 mm. Lifting was visually confirmed in 3 of 4 grasp attempts.</p><ol>']
        for row in manifest['chapters']:
            sec = row['movie_start_s']
            page.append(f'<li><a href="flask-roundtrip-20261013.mp4#t={sec:.2f}">{int(sec)//60}:{int(sec)%60:02} {html.escape(row["title"])}</a></li>')
        page += ['</ol><p><a href="flask-roundtrip-20261013.json">Source frame hashes and edit manifest</a></p>']
        # Hub /analysis serves media, not arbitrary HTML. Keep an exportable
        # viewer locally; link the MP4 directly in the monitor and chat.
        (a.output/'viewer.html').write_text('\n'.join(page).replace(
            'flask-roundtrip-20261013.mp4', 'flask-roundtrip.mp4').replace(
            'flask-roundtrip-20261013.jpg', 'chapter-05.jpg').replace(
            'flask-roundtrip-20261013.json', 'manifest.json'))
    print(json.dumps({k:v for k,v in manifest.items() if k != 'chapters'}, ensure_ascii=False))


if __name__ == '__main__': main()
