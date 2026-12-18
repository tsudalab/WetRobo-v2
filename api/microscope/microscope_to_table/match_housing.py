"""Diagnose actual housing translation from frozen images, 2026-10-17.

Masked template matching supplies an image-only LK initialization. It is not a
calibration or motion command; bidirectional feature gates still evaluate it.
"""
import argparse,json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image,ImageDraw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,required=True)
    p.add_argument('--feature-cache',type=Path,required=True)
    p.add_argument('--samples',nargs='+',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    rgb=np.array(Image.open(a.baseline/'raw.png'))
    mask=np.load(a.feature_cache)['mask'];yy,xx=np.nonzero(mask)
    x0,x1=xx.min(),xx.max()+1;y0,y1=yy.min(),yy.max()+1
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    template=gray[y0:y1,x0:x1];cut=mask[y0:y1,x0:x1]
    results={}
    for index,folder in enumerate(a.samples):
        image=np.array(Image.open(folder/'raw.png'))
        score=cv2.matchTemplate(cv2.cvtColor(image,cv2.COLOR_RGB2GRAY),template,cv2.TM_CCOEFF_NORMED,mask=cut)
        yy,xx=np.indices(score.shape)
        score[(abs(xx-x0)>80)|(abs(yy-y0)>80)|~np.isfinite(score)]=-1
        _,maximum,_,location=cv2.minMaxLoc(score)
        delta=np.array(location)-[x0,y0]
        results[str(folder)]=dict(delta_raw_px=delta.tolist(),correlation=maximum)
        im=Image.fromarray(image);d=ImageDraw.Draw(im);x,y=location
        d.rectangle([x,y,x+template.shape[1],y+template.shape[0]],outline='lime',width=2)
        im.rotate(-json.loads((folder/'report.json').read_text())['rotation_cw_deg'],expand=True).save(a.output/f'match-{index}.png')
    (a.output/'report.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps(results,indent=2))

if __name__=='__main__':main()
