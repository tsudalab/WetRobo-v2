"""Project all points violating a saved articulated sweep; checked 2026-10-12.

Read-only saved evidence review. Does not identify objects, alter clouds or
authorize motion. Runtime display rotation comes from the camera registry.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--hub-root', type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import registry, identity
    report = json.loads(a.report.read_text())
    if isinstance(report, list):
        if len(report) != 1:
            raise ValueError('Select one audit before reviewing its blockers')
        report = report[0]
    sweep = report.get('sweep', report.get('audit'))
    if sweep is None:
        raise ValueError('Report has no articulated sweep or audit')
    data = np.load(sweep['evidence']['arrays_path'])
    cloud = data['cloud']
    near = np.zeros(len(cloud), bool)
    local = np.unique(data['tool_local'], axis=0)
    tree = cKDTree(local)
    margin = sweep['margin_m'] + sweep['sampling_allowance_m']
    # Exact AABB broad phase, then invariant rigid-frame nearest-neighbor query.
    # Already marked points need no repeated query; no obstacle is discarded.
    for origin, rotation in zip(data['origins'], data['rotations']):
        world = local @ rotation.T + origin
        candidates = np.flatnonzero(~near & np.all(cloud >= world.min(axis=0)-margin, axis=1)
                                   & np.all(cloud <= world.max(axis=0)+margin, axis=1))
        local_cloud = (cloud[candidates]-origin) @ rotation
        near[candidates] |= tree.query(local_cloud)[0] < margin
    points = (cloud[near]-data['transform'][:3, 3]) @ data['transform'][:3, :3]
    fx, fy, cx, cy = data['intrinsics']
    uv = np.c_[points[:, 0]/points[:, 2]*fx+cx, points[:, 1]/points[:, 2]*fy+cy]
    pic = Image.fromarray(data['rgb'])
    draw = ImageDraw.Draw(pic)
    for x, y in uv:
        draw.ellipse((x-2, y-2, x+2, y+2), outline='red', width=1)
    camera = next(v for v in registry.DEVICES['cameras'].values() if v['name'] == sweep['camera'])
    rotation = int(camera.get('rotate_cw_deg') or 0)
    if rotation:
        pic = pic.rotate(-rotation, expand=True)
    name = a.report.parent.name + '-all-blockers.png'
    pic.save(a.report.parent/name)
    published = registry.ROOT/'state/analysis'/identity.current_member()
    pic.save(published/name)
    for i,(x,y) in enumerate(uv):
        if i>=12:break
        raw=Image.fromarray(data['rgb'])
        crop=raw.crop((int(x)-48,int(y)-48,int(x)+49,int(y)+49)).resize((388,388))
        draw=ImageDraw.Draw(crop);draw.ellipse((188,188,200,200),outline='red',width=2)
        crop.rotate(-rotation,expand=True).save(a.report.parent/f'blocker-crop-{i}.png')
    result = {'source_report': str(a.report), 'blocking_points': int(near.sum()),
              'raw_uv': uv.tolist(), 'classification': 'requires visual review',
              'url': f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'}
    (a.report.parent/'blockers.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
