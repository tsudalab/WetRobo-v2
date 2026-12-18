"""Read-only signed payload clearance by sample and support heights, 2026-10-18."""
import argparse,json
import numpy as np
from scipy.spatial import ConvexHull
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);p.add_argument('--stage',type=Path,required=True);a=p.parse_args()
d=np.load(a.archive);s=json.loads(a.stage.read_text());t=np.array(s['calibration']['T_robot_camera']);n=t[:3,:3]@np.array(s['camera_normal_from_registered_vertical']);offset=-s['pooled_offset_median_m']-n@t[:3,3]
rows=[]
for i,v in enumerate(d['payload_world']):
 h=ConvexHull(v);g=np.max(d['cloud']@h.equations[:,:3].T+h.equations[:,3],axis=1);idx=int(np.argmin(g))
 if i%10==0 or i==len(d['payload_world'])-1:rows.append(dict(i=i,gap=float(g[idx]),point=d['cloud'][idx].tolist(),height=float(d['cloud'][idx]@n+offset)))
print(json.dumps(rows,indent=2))
