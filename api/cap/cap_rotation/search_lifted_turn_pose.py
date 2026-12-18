"""Read-only small candidate set for a lifted object's near-down roll pose.

2026-10-22: runtime vertical, current jaw and supplied attachment axis only.
No replay coordinates, no motion; complete object/path review remains required.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--axis-reference',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--lateral-grid',action='store_true')
p.add_argument('--vertical-candidates',type=float,nargs='+')
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
arm=Arm(a.arm)
up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
axis=np.asarray(json.loads(a.axis_reference.read_text())['tool_axis'],float)
axis/=np.linalg.norm(axis)
offset=arm.profile['tool']['jaw_point_link6_m'][2]
jaw=arm.ee()+offset*arm.tool_axis()
radial=jaw-up*(jaw@up);radial/=np.linalg.norm(radial)
rows=[]
side=np.cross(up,radial);side/=np.linalg.norm(side)
deltas=([r*radial+s*side for r,s in [(0,.04),(0,-.04),(0,.08),(0,-.08),
    (-.04,0),(-.08,0),(-.04,.04),(-.04,-.04),(.04,.04),(.04,-.04)]]
    if a.lateral_grid else [radial*d for d in [.04,.06,.08]])
if a.vertical_candidates is not None:deltas=[up*d for d in a.vertical_candidates]
for delta in deltas:
    distance=float(np.linalg.norm(delta))
    goal=jaw+delta-offset*axis
    plan=plan_pose(arm,goal,axis,solver='position_axis',start_settle_tolerance_rad=np.radians(2))
    rows.append(dict(distance_m=distance,jaw_delta_m=delta.tolist(),tool_axis=axis.tolist(),plan=plan))
a.output.mkdir(parents=True,exist_ok=False)
for i,row in enumerate(rows):
    (a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
(a.output/'report.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps([dict(index=i,distance_m=r['distance_m'],valid=r['plan']['valid'],
    reasons=r['plan']['reasons'],residuals=r['plan'].get('residuals')) for i,r in enumerate(rows)]))
