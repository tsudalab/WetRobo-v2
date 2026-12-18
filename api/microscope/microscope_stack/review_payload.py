"""Locate an archived payload refusal in its actual image; 2026-10-17.

Read-only attribution of nearest cloud points. No obstacle removal or motion.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw

p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path)
a=p.parse_args();d=np.load(a.archive);i=int(np.argmin(d['payload_distances']))
hull=ConvexHull(d['payload_world'][i]);cloud=d['cloud']
gaps=np.max(cloud@hull.equations[:,:3].T+hull.equations[:,3],axis=1)
indices=np.argsort(gaps)[:10];pts=cloud[indices]
t=d['transform'];c=(pts-t[:3,3])@np.linalg.inv(t[:3,:3]).T
fx,fy,cx,cy=d['intrinsics'];uv=np.c_[fx*c[:,0]/c[:,2]+cx,fy*c[:,1]/c[:,2]+cy]
im=Image.fromarray(d['rgb']);draw=ImageDraw.Draw(im)
for x,y in uv:draw.ellipse((x-4,y-4,x+4,y+4),outline='red',width=2)
rotation=json.loads((a.archive.parent/'observation/report.json').read_text())['rotation_cw_deg']
im.rotate(-rotation,expand=True).save(a.archive.parent/'payload-blockers.png')
result=dict(sample=i,signed_face_gaps_m=gaps[indices].tolist(),raw_uv=uv.tolist(),robot_points_m=pts.tolist(),motion_commanded=False)
(a.archive.parent/'payload-blockers.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
