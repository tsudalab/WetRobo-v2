"""Project the archived nearest sweep obstacle for review, first used 2026-10-18.

Read-only evidence, no obstacle exclusions or motion authorization. Uses the
saved cloud transform/intrinsics and runtime camera display rotation.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--report',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import registry,identity
r=json.loads(a.report.read_text());r=r[0] if isinstance(r,list) else r
s=r['audit'];data=np.load(s['evidence']['arrays_path'])
point=np.asarray(s['closest_obstacle_m'])
camera_point=(point-data['transform'][:3,3])@np.linalg.inv(data['transform'][:3,:3]).T
fx,fy,cx,cy=data['intrinsics'];x,y=camera_point[:2]/camera_point[2]*[fx,fy]+[cx,cy]
pic=Image.fromarray(data['rgb']);draw=ImageDraw.Draw(pic)
draw.ellipse((x-9,y-9,x+9,y+9),outline='red',width=3)
camera=next(v for v in registry.DEVICES['cameras'].values() if v['name']==s['camera'])
pic=pic.rotate(-int(camera.get('rotate_cw_deg') or 0),expand=True)
pic.save(a.output)
published=registry.ROOT/'state/analysis'/identity.current_member()/a.output.name
pic.save(published)
print(json.dumps({'source':str(a.report),'raw_uv':[x,y],
 'nearest_clearance_m':s['min_clearance_m'],
 'url':f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{a.output.name}'}))
