"""Compose all stationary views without replacing original evidence, 2026-10-21.

Overview is for cross-view comparison. Optional reviewed raw-image regions add
unscaled detail crops; a small overview alone does not establish finger contact.
"""
import argparse
import json
from pathlib import Path
import time
from PIL import Image, ImageDraw


def make_snapshot(views_path, output, regions=None):
    started = time.perf_counter()
    views = json.loads(Path(views_path).read_text())
    panels = []
    for frame in views['frames']:
        raw = Image.open(frame['raw']).convert('RGB')
        oriented = raw.rotate(-frame.get('display_rotated_cw_deg', 0), expand=True)
        oriented.thumbnail((640, 850))
        detail = None
        if regions and frame['camera'] in regions:
            x0, y0, x1, y1 = regions[frame['camera']]
            if not 0 <= x0 < x1 <= 1 or not 0 <= y0 < y1 <= 1:
                raise ValueError('Detail regions must be reviewed normalized raw-image boxes')
            detail = raw.crop((round(x0*raw.width), round(y0*raw.height),
                               round(x1*raw.width), round(y1*raw.height)))
            detail = detail.rotate(-frame.get('display_rotated_cw_deg', 0), expand=True)
        panels.append((frame, oriented, detail))
    width = max(660, max((p[2].width+20 if p[2] else 0) for p in panels))
    overview_height = max(p[1].height for p in panels)+70
    details_height = max((p[2].height+45 if p[2] else 0) for p in panels)
    sheet = Image.new('RGB', (width*len(panels), overview_height+details_height), 'white')
    draw = ImageDraw.Draw(sheet)
    for index, (frame, overview, detail) in enumerate(panels):
        left = width*index+10
        draw.text((left, 8), frame['camera']+' | overview (reduced)', fill='black')
        draw.text((left, 26), f"frame {frame['frame_unix_s']:.3f} | stationary={views['stationary']}", fill='black')
        sheet.paste(overview, (left, 55))
        if detail:
            draw.text((left, overview_height+5), 'Reviewed region | original pixels', fill='black')
            sheet.paste(detail, (left, overview_height+30))
    output = Path(output)
    sheet.save(output)
    result = dict(source=str(views_path), image=str(output), overview_reduced=True,
                  originals=[p[0]['raw'] for p in panels], regions=regions,
                  compose_s=time.perf_counter()-started,
                  note='Rendering time only; no claim of measured visual-review speed or grasp verification')
    output.with_suffix('.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--views', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--regions', type=Path)
    args = parser.parse_args()
    print(json.dumps(make_snapshot(args.views, args.output,
        json.loads(args.regions.read_text()) if args.regions else None), indent=2))
