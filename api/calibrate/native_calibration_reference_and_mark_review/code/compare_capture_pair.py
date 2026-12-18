"""Measure image changes between stationary multiview captures; first used 2026-10-24.

Read-only diagnostic for observed finger motion. Pixel changes do not establish
contact, physical jaw width, or a camera calibration. Original images retained.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def compare_pair(first, second, regions, output, *, threshold=30., max_pose_change_rad=.003):
    """Compare reviewed normalized raw-image regions at the same measured pose."""
    if not np.isfinite([threshold,max_pose_change_rad]).all() or not 0 < threshold < 255 or max_pose_change_rad <= 0:
        raise ValueError('Finite positive thresholds required')
    a, b = (json.loads(Path(p).read_text()) for p in (first, second))
    if not a['stationary'] or not b['stationary']:
        raise ValueError('Stationary captures required')
    qa, qb = (np.asarray(x['after']['q_rad']) for x in (a, b))
    if qa.ndim != 1 or qa.size == 0 or qa.shape != qb.shape or a['after']['arm'] != b['after']['arm'] or not np.isfinite([qa, qb]).all() or np.max(np.abs(qa-qb)) > max_pose_change_rad:
        raise ValueError('Same arm and pose required')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = dict(first=str(first), second=str(second), motion_commanded=False,
                  opening_ratios=[x['after']['gripper_ratio'] for x in (a, b)],
                  threshold_rgb_mean=threshold, cameras={})
    for camera, box in regions.items():
        frames = [next(f for f in x['frames'] if f['camera'] == camera) for x in (a, b)]
        paths = [Path(f['raw']) for f in frames]
        images = [Image.open(p).convert('RGB') for p in paths]
        if images[0].size != images[1].size or not 0 <= box[0] < box[2] <= 1 or not 0 <= box[1] < box[3] <= 1:
            raise ValueError('Matching images and normalized region required')
        w, h = images[0].size
        bounds = tuple(round(v*s) for v, s in zip(box, (w,h,w,h)))
        crops = [im.crop(bounds) for im in images]
        delta = np.abs(np.asarray(crops[0], dtype=float)-np.asarray(crops[1], dtype=float)).mean(axis=2)
        changed = delta > threshold
        panels = crops+[Image.fromarray(np.uint8(changed)*255).convert('RGB')]
        panels = [im.rotate(-frames[0]['display_rotated_cw_deg'], expand=True).resize(
            tuple(v*4 for v in im.rotate(-frames[0]['display_rotated_cw_deg'], expand=True).size), Image.Resampling.NEAREST) for im in panels]
        pw, ph = panels[0].size
        sheet = Image.new('RGB', (pw*3, ph+30), 'white')
        draw = ImageDraw.Draw(sheet)
        for i, (label, im) in enumerate(zip(('first','second','difference > threshold'),panels)):
            sheet.paste(im, (i*pw,30)); draw.text((i*pw+3,5),label,fill='black')
        sheet.save(output/f'{camera}.png')
        report['cameras'][camera] = dict(region_raw_xyxy=bounds,
            source_sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],
            mean_abs_rgb_change=float(delta.mean()), changed_pixels=int(changed.sum()),
            pixels=int(changed.size), image=str(output/f'{camera}.png'),
            frame_times=[f['frame_unix_s'] for f in frames])
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('first','second','regions','output'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--threshold',type=float,default=30.)
    parser.add_argument('--max-pose-change-rad',type=float,default=.003)
    args=parser.parse_args()
    print(json.dumps(compare_pair(args.first,args.second,json.loads(args.regions.read_text()),
        args.output,threshold=args.threshold,max_pose_change_rad=args.max_pose_change_rad),indent=2))
