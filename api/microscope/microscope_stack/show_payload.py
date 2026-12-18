"""Project archived payload envelopes onto actual RGB; first checked 2026-10-17.

Read-only evidence for rigid-attachment and silhouette review, never actuation.
"""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('archive',type=Path)
a=p.parse_args();data=np.load(a.archive)
transform=data['transform'];fx,fy,cx,cy=data['intrinsics']
for label,index in [('start',0),('end',-1)]:
    pts=(data['payload_world'][index]-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
    uv=np.c_[fx*pts[:,0]/pts[:,2]+cx,fy*pts[:,1]/pts[:,2]+cy]
    im=Image.fromarray(data['rgb']);draw=ImageDraw.Draw(im)
    hull=ConvexHull(uv);vertices=[tuple(x) for x in uv[hull.vertices]]
    draw.line(vertices+[vertices[0]],fill='cyan',width=2)
    # Runtime observation states the camera display rotation.
    import json
    rotation=json.loads((a.archive.parent/'observation/report.json').read_text())['rotation_cw_deg']
    im.rotate(-rotation,expand=True).save(a.archive.parent/f'payload-{label}.png')
