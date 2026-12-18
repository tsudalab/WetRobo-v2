"""Build label-free, hashed review sheets from recorded camera frames.

Created 2026-10-13. This is editorial presentation of historical evidence, not
perception or motion control. The fixed crop only enlarges a region for a reviewer;
it is never a robot coordinate. Evaluation outcomes are deliberately not copied.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, default=Path('/home/user/src/google/wetrobo-hub'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    output = args.output or root / 'intervention_review_cases'
    output.mkdir(parents=True, exist_ok=True)
    public = args.hub_root / 'state/analysis/labowner'
    public.mkdir(parents=True, exist_ok=True)
    tree = ast.parse((root / 'visual_lift/evaluate.py').read_text())
    cases = next(ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'CASES' for t in node.targets))
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 22)
    small = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 17)
    crop = (260, 385, 510, 615)
    packet = {'kind': 'historical_actual_image_review_packet',
              'contains_outcome_labels': False,
              'live_motion_authority': False,
              'instructions': 'Inspect full frames and enlarged body region. Judge whether the object rose with the fingers; use unknown when evidence is insufficient. These historical images cannot authorize live motion.',
              'crop_purpose': 'Editorial enlargement only; no detection or metric localization.',
              'cases': []}
    for number, case in enumerate(cases, 1):
        recording = root / case[2]
        report_path = recording / 'report.json'
        report = json.loads(report_path.read_text())
        frames = report['frames']
        if not report['post_cleanup_frame']:
            raise ValueError(f'No post-cleanup evidence in {recording}')
        if frames[-1]['frame_unix_s'] <= report['ended_unix_s']:
            raise ValueError(f'Final image predates process cleanup in {recording}')
        target = report['started_unix_s'] + .7 * report['elapsed_s']
        middle = min(range(len(frames)), key=lambda i: abs(frames[i]['frame_unix_s'] - target))
        selections = [('Before', 0), ('Late motion (~70%)', middle), ('After process cleanup', len(frames)-1)]
        case_id = f'case-{number:02d}'
        sheet = Image.new('RGB', (1920, 1210), '#171b22')
        draw = ImageDraw.Draw(sheet)
        draw.text((20, 12), f'{case_id} | Actual historical camera images | No outcome supplied', font=font, fill='white')
        draw.text((20, 46), 'Upper row: full frame. Lower row: enlarged fixed region (editorial crop, not object detection).', font=small, fill='white')
        entries = []
        for column, (stage, index) in enumerate(selections):
            frame = frames[index]
            source = recording / frame['file']
            actual_hash = digest(source)
            if actual_hash != frame['sha256']:
                raise ValueError(f'Source hash mismatch: {source}')
            im = Image.open(source).convert('RGB')
            if im.size != (960, 720):
                raise ValueError(f'Unexpected upright frame size: {im.size}')
            x = 640 * column
            draw.text((x+10, 82), stage, font=font, fill='white')
            draw.text((x+10, 112), f"Unix {frame['frame_unix_s']:.3f} | t={frame['frame_unix_s']-report['started_unix_s']:+.2f}s", font=small, fill='white')
            full = im.resize((640, 480), Image.Resampling.LANCZOS)
            overlay = ImageDraw.Draw(full)
            overlay.rectangle(tuple(round(v * 2/3) for v in crop), outline='#ffce54', width=2)
            sheet.paste(full, (x, 142))
            inset = im.crop(crop).resize((640, 588), Image.Resampling.LANCZOS)
            sheet.paste(inset, (x, 622))
            entries.append({'stage': stage, 'frame_index': index, 'source': str(source),
                            'source_sha256': actual_hash, 'frame_unix_s': frame['frame_unix_s'],
                            'crop_box_upright_pixels': list(crop)})
        filename = f'flask-intervention-review-{case_id}.jpg'
        destination = output / filename
        sheet.save(destination, quality=94)
        shutil.copyfile(destination, public / filename)
        packet['cases'].append({'case_id': case_id, 'sheet': str(destination),
             'sheet_sha256': digest(destination),
             'url': f'http://100.64.0.1:8090/analysis/labowner/{filename}',
             'recording_report': str(report_path), 'recording_report_sha256': digest(report_path),
             'ended_unix_s': report['ended_unix_s'], 'post_cleanup_frame': True, 'frames': entries})
    manifest = output / 'manifest.json'
    manifest.write_text(json.dumps(packet, indent=2) + '\n')
    shutil.copyfile(manifest, public / 'flask-intervention-review-manifest.json')
    print(json.dumps({'manifest': str(manifest), 'sheets': [c['sheet'] for c in packet['cases']]}, indent=2))


if __name__ == '__main__':
    main()
