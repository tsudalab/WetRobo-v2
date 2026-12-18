"""Audit frozen RGB/depth pixel correspondence without robot or camera changes.

First reviewed 2026-10-18. Produces native-grid depth/edge overlays and measures
the saved finger patches. Edge thresholds are diagnostic hypotheses, not grasp
validation. Also reproduces the broker publication race using synthetic files
and the real vision.snapshot reader, isolated in a temporary directory.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw


def panel(rgb, depth):
    h, w = rgb.shape[:2]
    valid = np.isfinite(depth) & (depth > 0.05)
    scaled = np.uint8(np.clip((depth - 0.65) / 0.65, 0, 1) * 255)
    color = cv2.cvtColor(cv2.applyColorMap(scaled, cv2.COLORMAP_TURBO), cv2.COLOR_BGR2RGB)
    color[~valid] = 0
    color = cv2.resize(color, (w, h), interpolation=cv2.INTER_NEAREST)
    edge = np.zeros(depth.shape, np.uint8)
    edge[:, 1:] |= ((abs(np.diff(depth, axis=1)) > 0.025) & valid[:, 1:] & valid[:, :-1])
    edge[1:, :] |= ((abs(np.diff(depth, axis=0)) > 0.025) & valid[1:] & valid[:-1])
    edge = cv2.resize(edge, (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
    overlay = rgb.copy()
    overlay[edge] = [0, 255, 255]
    return [rgb, np.uint8(rgb * 0.35 + color * 0.65), overlay]


def publication_race(hub):
    sys.path.insert(0, str(hub))
    from hub import vision
    original = vision.FRAMES
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        meta = dict(frames_published=1, unix_s=1.0, intrinsics=dict(
            fx=10, fy=10, cx=1, cy=1, depth_to_rgb_scale=[1, 1]))
        (root / 'test.json').write_text(json.dumps(meta))
        np.save(root / 'test.depth.npy', np.ones((4, 4), np.float32))
        Image.fromarray(np.full((4, 4, 3), 200, np.uint8)).save(root / 'test.analysis.jpg')
        # Writer paused after publishing cycle-2 RGB, before cycle-2 depth/meta.
        try:
            vision.FRAMES = root
            frame = vision.snapshot('test')
        finally:
            vision.FRAMES = original
        return dict(synthetic=True, reader='hub.vision.snapshot',
                    mixed_pair_accepted=bool(frame.rgb.mean() == 200 and frame.depth.mean() == 1),
                    rgb_cycle=2, depth_cycle=1, metadata_cycle=1,
                    limitation='Proves an allowed publication interleaving, not its occurrence in the archived trial.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--hub', type=Path, required=True)
    p.add_argument('--publish', type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    names = ['start', 'depth_pointing', 'depth_body_hover', 'depth_hover_repeat', 'depth_hover_corrected', 'final']
    rows, reports = [], []
    for name in names:
        folder = a.run / name
        with np.load(folder / 'frame.npz') as data:
            rgb, depth = data['rgb'], data['depth']
        meta = json.loads((folder / 'report.json').read_text())
        upright = [np.rot90(x, -1) for x in panel(rgb, depth)]
        canvas = Image.new('RGB', (1440, 390), 'white')
        draw = ImageDraw.Draw(canvas)
        for i, (im, title) in enumerate(zip(upright, ['RGB', 'Depth 0.65m blue -> 1.30m red', 'Cyan: adjacent depth jump >25mm'])):
            canvas.paste(Image.fromarray(im).resize((480, 360)), (480*i, 30))
            draw.text((480*i+5, 8), f'{name}: {title}', fill='black')
        canvas.save(a.output / f'{name}-overview.jpg')
        rows.append(canvas)
        crop = Image.new('RGB', (1320, 360), 'white')
        for i, im in enumerate(upright):
            crop.paste(Image.fromarray(im).crop((650, 325, 870, 495)).resize((440, 340)), (440*i, 20))
        ImageDraw.Draw(crop).text((5, 3), f'{name} | RGB | native depth overlay | depth discontinuities', fill='black')
        crop.save(a.output / f'{name}-detail.png')
        # Review small native cells directly; no interpolation creates measurements.
        boxes = ([[.535,.253,.560,.267],[.528,.208,.548,.220]] if name == 'depth_hover_corrected'
                 else [[.524,.253,.552,.267],[.518,.209,.541,.222]])
        h,w=rgb.shape[:2]; dh,dw=depth.shape
        rr,cc=np.indices(depth.shape)
        u=(cc+.5)*w/dw-.5; v=(rr+.5)*h/dh-.5
        patches=[]
        for box in boxes:
            x0,y0,x1,y1=np.array(box)*[w-1,h-1,w-1,h-1]
            mask=(u>=x0)&(u<=x1)&(v>=y0)&(v<=y1)&np.isfinite(depth)&(depth>.05)
            vals=depth[mask]
            patches.append(dict(raw_normalized_box=box, cells=int(vals.size),
                quantiles_m=np.quantile(vals,[.1,.5,.9]).tolist()))
        if name in ['depth_body_hover', 'depth_hover_repeat', 'depth_hover_corrected']:
            # Same selected cells as the depth-control audit, explicitly visible.
            annotated=Image.fromarray(rgb)
            dr=ImageDraw.Draw(annotated)
            for box,col in zip(boxes,['magenta','yellow']):
                dr.rectangle(tuple(np.asarray(box)*[w-1,h-1,w-1,h-1]),outline=col,width=2)
            annotated=annotated.rotate(-90,expand=True).crop((650,325,870,495)).resize((440,340))
            crop.paste(annotated,(0,20))
            ImageDraw.Draw(crop).text((5,345),
                f"Magenta {patches[0]['quantiles_m'][1]*1000:.1f} mm; yellow {patches[1]['quantiles_m'][1]*1000:.1f} mm", fill='white',stroke_width=1,stroke_fill='black')
            crop.save(a.output/f'{name}-detail.png')
        reports.append(dict(name=name, frame_s=meta['frame_s'], rgb_shape=list(rgb.shape),
                            depth_shape=list(depth.shape), patches=patches,
                            patch_identity_review_required=True))
    sheet=Image.new('RGB',(1440,390*len(rows)), 'white')
    for i,row in enumerate(rows): sheet.paste(row,(0,i*390))
    sheet.save(a.output/'correspondence-overview.jpg')
    details=Image.new('RGB',(1320,360*3),'white')
    for i,name in enumerate(['depth_body_hover','depth_hover_repeat','depth_hover_corrected']):
        details.paste(Image.open(a.output/f'{name}-detail.png'),(0,i*360))
    details.save(a.output/'correspondence-detail.png')
    result=dict(hardware_actions=False, observations=reports,
        mapping=dict(raw_rgb_to_depth='col=round((u+.5)/3.75-.5), row=round((v+.5)/3.75-.5)',
                     display='Both RGB and depth rotate 90 degrees clockwise for these plots'),
        publication_race=publication_race(a.hub),
        limitations=['Native sensor frame IDs, exposure times and confidence maps were not archived.',
                     'Depth edges do not prove surface identity on small or transparent objects.',
                     'ROI medians are visible surface depth, not a measured jaw centre.'])
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    if a.publish:
        a.publish.mkdir(parents=True,exist_ok=True)
        for name in ['correspondence-overview.jpg','correspondence-detail.png']:
            (a.publish/name).write_bytes((a.output/name).read_bytes())
    print(json.dumps(dict(output=str(a.output),race=result['publication_race'])))


if __name__ == '__main__':
    main()
