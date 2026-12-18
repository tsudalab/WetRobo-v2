"""SAM-label saved synchronized arm captures before CAD registration.

First checked 2026-10-16. Normalized selections belong to each named observation,
not a reusable location. Masks and depth are saved for review before fitting.
No robot commands and no calibration registry writes.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--capture',type=Path,required=True)
    p.add_argument('--regions',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    from hub import segment
    data=np.load(a.capture/'capture.npz')
    report=json.loads((a.capture/'report.json').read_text())
    regions=json.loads(a.regions.read_text())[a.capture.name]
    rgb=data['rgb'];h,w=rgb.shape[:2]
    saved={};out=[];overlay=rgb.copy()
    colors=[[255,60,60],[60,255,60],[70,80,255]]
    for index,region in enumerate(regions):
        color=colors[index%len(colors)]
        point=(np.array(region['point'])*[w-1,h-1]).tolist()
        box=(np.array(region['box'])*[w-1,h-1,w-1,h-1]).tolist()
        negatives=[(np.array(x)*[w-1,h-1]).tolist() for x in region.get('negative_points',[])]
        result=segment.segment(rgb,points=[point]+negatives,labels=[1]+[0]*len(negatives),box=box,multimask=False)
        mask=result['masks'][0]
        saved[region['name']]=mask
        overlay[mask]=(.55*overlay[mask]+.45*np.array(color)).astype('uint8')
        ys,xs=np.nonzero(mask)
        out.append(dict(**region,score=result['scores'][0],pixels=int(mask.sum()),
            actual_box=[int(xs.min()),int(ys.min()),int(xs.max()),int(ys.max())]))
    for name in ['masks.npz','segmentation.json','sam_overlay.png']:
        old=a.capture/name
        if old.exists():
            old.rename(old.with_name(f'{old.stem}-previous-{time.time_ns()}{old.suffix}'))
    np.savez_compressed(a.capture/'masks.npz',**saved)
    image=Image.fromarray(overlay).rotate(-report['rotate_cw_deg'],expand=True)
    image.save(a.capture/'sam_overlay.png')
    image.save(a.hub_root/'state/analysis/labowner'/f'position-calibration-{a.capture.name}-sam.jpg')
    (a.capture/'segmentation.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))


if __name__=='__main__':
    main()
