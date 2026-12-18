"""Inspect actual finger motion from a saved stationary open-close-open trial.

2026-10-19. No pose fitting or calibration changes. Repeated-open brightness
variation rejects unstable pixels; returned image changes need visual review.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--record',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
p.add_argument('--box',type=int,nargs=4,required=True,help='Upright inspected region')
a=p.parse_args();record=json.loads(a.record.read_text());data=np.load(record['data'])
means=[np.mean([data[f'rgb_{i}'].astype(float) for i in range(k,k+4)],axis=0) for k in (0,4,8)]
change=np.abs(means[0]-means[1]).mean(2)>np.maximum(25,3*np.abs(means[0]-means[2]).mean(2))
a.output.mkdir(parents=True,exist_ok=False);tiles=[]
for i,label in enumerate(('Open','Closed','Open again')):
 im=Image.fromarray(means[i].astype('uint8')).rotate(-90,expand=True);im.save(a.output/f'{i}.png');im=im.crop(tuple(a.box));im=im.resize((im.width*4,im.height*4));ImageDraw.Draw(im).text((8,8),label,fill='yellow');tiles.append(im)
panel=Image.new('RGB',(sum(t.width for t in tiles),tiles[0].height));x=0
for im in tiles:panel.paste(im,(x,0));x+=im.width
panel.save(a.output/'comparison.png')
overlay=means[0].astype('uint8');overlay[change]=[255,60,190];Image.fromarray(overlay).rotate(-90,expand=True).save(a.output/'changes.png')
mask=Image.fromarray(change).rotate(-90,expand=True);mask=np.array(mask);x0,y0,x1,y1=a.box;local=mask[y0:y1,x0:x1];ys,xs=np.nonzero(local)
result=dict(source=str(a.record),changed_pixels_in_reviewed_region=len(xs),changed_centroid_upright_px=[float(xs.mean()+x0),float(ys.mean()+y0)],motion='Gripper-only trial already saved; this script is read-only',calibration_modified=False)
(a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
