"""Inspect fresh RGB-D region hypotheses without motion, first used 2026-10-18.

Reports depth spread and registered robot coordinates for manually reviewed
normalized raw-image boxes. Region identity and transparent surfaces must be
reviewed; these medians alone never authorize a grasp or placement.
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
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--selection', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import vision
    record = json.loads((a.observation / 'report.json').read_text())
    data = np.load(a.observation / 'frame.npz')
    rgb, depth = data['rgb'], data['depth']
    h, w = rgb.shape[:2]
    dh, dw = depth.shape
    frame = vision.Frame(record['camera'], rgb, depth, *data['intrinsics'], w/dw, h/dh, record['frame_s'])
    rows, cols = np.indices(depth.shape)
    uu, vv = (cols+.5)*w/dw-.5, (rows+.5)*h/dh-.5
    selection = json.loads(a.selection.read_text())
    im = Image.fromarray(rgb)
    draw = ImageDraw.Draw(im)
    result = dict(observation=str(a.observation), frame_s=record['frame_s'], motion_commanded=False, selections={})
    for name, box in selection.items():
        x0, y0, x1, y1 = np.array(box)*[w-1, h-1, w-1, h-1]
        mask = (uu>=x0)&(uu<=x1)&(vv>=y0)&(vv<=y1)&vision.valid_depth(depth)
        rr, cc = np.nonzero(mask)
        points = vision.backproject(frame, rr, cc)
        if len(points)<3:
            raise ValueError('Insufficient samples for '+name)
        robot = vision.to_robot(frame.camera, points)
        result['selections'][name] = dict(box_raw_norm=box, count=len(points), point_robot_m=np.median(robot,axis=0).tolist(),
            depth_quantiles_m=np.quantile(points[:,2],[0,.1,.5,.9,1]).tolist(),
            robot_quantiles_m=np.quantile(robot,[.1,.5,.9],axis=0).tolist(),
            status='Reviewed region hypothesis; depth identity and contact remain unverified')
        draw.rectangle([x0,y0,x1,y1],outline='yellow',width=2)
        draw.text((x0,y0),name,fill='yellow')
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    upright=im.rotate(-record['rotation_cw_deg'],expand=True)
    upright.save(a.output/'regions.png')
    upright.save(a.hub_root/'state/analysis/labowner'/f'camera-near-regions-{int(record["frame_s"]*1000)}.png')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
