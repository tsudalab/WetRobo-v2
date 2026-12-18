"""Mark the saved articulated sweep's nearest obstacle in its real image.

2026-10-18. Diagnostic projection only; no camera transform changes or motion.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__);p.add_argument('report',type=Path);p.add_argument('--output',type=Path,required=True)
p.add_argument('--sample',type=int,help='Inspect a particular saved articulated sample, e.g. 0 for start')
p.add_argument('--native',action='store_true',help='Inspect native translation-check evidence instead of articulated sweep')
a=p.parse_args();report=json.loads(a.report.read_text())
if report.get('audit') and not a.native:
    r=report['audit'];d=np.load(r['evidence']['arrays_path']);point=np.array(r['closest_obstacle_m']);gap=r['min_clearance_m']
    if a.sample is not None:point=d['closest_obstacles'][a.sample];gap=float(d['distances'][a.sample])
else:
    r=report['path'];d=np.load(r['refusal_evidence']['arrays_path']);row=min(r['segments'],key=lambda s:s['min_clearance_m']);point=np.array(row['closest_obstacle_m']);gap=row['min_clearance_m']
t=d['transform'];camera=(point-t[:3,3])@np.linalg.inv(t[:3,:3]).T
intrinsics=d['intrinsics'] if 'intrinsics' in d else json.loads(Path(r['refusal_evidence']['arrays_path']).with_suffix('.json').read_text())['intrinsics']
fx,fy,cx,cy=intrinsics;u,v=camera[:2]/camera[2]*[fx,fy]+[cx,cy]
im=Image.fromarray(d['rgb']);draw=ImageDraw.Draw(im);draw.ellipse((u-8,v-8,u+8,v+8),outline='red',width=3)
im.rotate(-90,expand=True).save(a.output)
print(json.dumps(dict(raw_pixel=[u,v],raw_normalized=[u/im.width,v/im.height],minimum_clearance_m=gap)))
