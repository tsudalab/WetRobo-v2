"""Project exact saved refusal points for visual classification, 2026-10-10.

Reads the rejected cloud's own transform and image. Does not command motion or
alter exclusions; projection into a robot silhouette is evidence for inspection,
not automatic permission to remove an obstacle.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

p=argparse.ArgumentParser(); p.add_argument('record',type=Path); args=p.parse_args()
record=json.loads(args.record.read_text()); data=np.load(args.record.with_suffix('.npz'))
transform=data['transform']; fx,fy,cx,cy=record['intrinsics']
im=Image.fromarray(data['rgb']); draw=ImageDraw.Draw(im); results=[]
for i,point in enumerate([record['samples'][0]['obstacle_m'], min(record['samples'],key=lambda s:s['clearance_m'])['obstacle_m']]):
    cam=(np.array(point)-transform[:3,3])@transform[:3,:3]
    uv=np.array([fx*cam[0]/cam[2]+cx,fy*cam[1]/cam[2]+cy]); u,v=uv
    plane=record['result']['table_contact']['plane']
    distance=float(cam@np.array(plane['normal'])+plane['offset_m'])
    results.append({'sample':i,'uv':uv.tolist(),'point_m':point,'table_distance_m':distance})
    draw.ellipse((u-5,v-5,u+5,v+5),outline='red',width=2); draw.text((u+6,v),str(i),fill='red')
out=Path(__file__).with_name(args.record.stem+'-inspect')
im.save(out.with_suffix('.jpg')); out.with_suffix('.json').write_text(json.dumps(results,indent=2)+'\n'); print(json.dumps({'results':results,'image':str(out.with_suffix('.jpg'))},indent=2))
