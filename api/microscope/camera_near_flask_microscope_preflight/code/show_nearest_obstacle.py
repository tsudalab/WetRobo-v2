"""Mark the saved articulated sweep's nearest obstacle in its real image.

2026-10-18. Diagnostic projection only; no camera transform changes or motion.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__);p.add_argument('report',type=Path);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();r=json.loads(a.report.read_text())['audit'];d=np.load(r['evidence']['arrays_path'])
t=d['transform'];point=np.array(r['closest_obstacle_m']);camera=(point-t[:3,3])@np.linalg.inv(t[:3,:3]).T
fx,fy,cx,cy=d['intrinsics'];u,v=camera[:2]/camera[2]*[fx,fy]+[cx,cy]
im=Image.fromarray(d['rgb']);draw=ImageDraw.Draw(im);draw.ellipse((u-8,v-8,u+8,v+8),outline='red',width=3)
im.rotate(-90,expand=True).save(a.output)
print(json.dumps(dict(raw_pixel=[u,v],raw_normalized=[u/im.width,v/im.height],minimum_clearance_m=r['min_clearance_m'])))
