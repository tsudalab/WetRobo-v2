"""Show exact first/worst refused articulated samples, first checked 2026-10-16.

Read-only archived evidence. Publishes upright RGB with predicted tool vertices
and actual nearest depth points. Does not classify/exclude points or move hardware.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--archive', type=Path, required=True)
    p.add_argument('--camera', required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import identity, registry
    d = np.load(a.archive)
    meta = json.loads(a.archive.with_suffix('.json').read_text())['result']
    gap = meta['margin_m'] + meta['sampling_allowance_m']
    bad = np.flatnonzero(d['distances'] < gap)
    ids = [int(bad[0]), int(np.argmin(d['distances']))]
    camera = next(c for c in registry.DEVICES['cameras'].values() if c['name'] == a.camera)
    rotation = camera.get('rotate_cw_deg') or 0
    transform = d['transform']
    fx, fy, cx, cy = d['intrinsics']
    def project(points):
        points = (points - transform[:3, 3]) @ np.linalg.inv(transform[:3, :3]).T
        return np.c_[fx*points[:, 0]/points[:, 2]+cx, fy*points[:, 1]/points[:, 2]+cy]
    records = []
    for label, index in zip(('first', 'worst'), ids):
        im = Image.fromarray(d['rgb'])
        draw = ImageDraw.Draw(im)
        vertices = d['tool_local'] @ d['rotations'][index].T + d['origins'][index]
        for x, y in project(vertices):
            draw.point((x, y), fill='cyan')
        uv = project(d['closest_obstacles'][index:index+1])[0]
        x, y = uv
        draw.ellipse((x-9, y-9, x+9, y+9), outline='red', width=3)
        im = im.rotate(-rotation, expand=True)
        page = Image.new('RGB', (im.width, im.height+60), 'white')
        page.paste(im, (0, 60))
        ImageDraw.Draw(page).text((8, 6),
            f'PREDICTED PATH ONLY - NO ROBOT MOVEMENT\n{label} refused sample {index}; gap {d["distances"][index]*1000:.2f} mm; required {gap*1000:.2f} mm\nCyan: predicted tool. Red: nearest measured scene point.', fill='black')
        name = a.archive.stem + '-' + label + '.jpg'
        page.save(a.archive.parent / name)
        page.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
        records.append(dict(sample=index,raw_uv=uv.tolist(),obstacle_robot_m=d['closest_obstacles'][index].tolist(),
            clearance_m=float(d['distances'][index]),url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'))
    (a.archive.parent/'visual_review.json').write_text(json.dumps(records, indent=2)+'\n')
    print(json.dumps(records, indent=2))


if __name__ == '__main__':
    main()
