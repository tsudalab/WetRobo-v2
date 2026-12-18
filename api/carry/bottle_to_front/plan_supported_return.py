"""Preview a bounded return to this episode's observed supported bottle pose.

2026-10-19. No motion and no support certification. Rejects distant poses or
changed aperture; fresh geometry and visual support review remain necessary.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import plan_pose
s=json.loads((a.source/'report.json').read_text());arm=Arm(s['after']['arm'])
goal=np.array(s['after']['ee_xyz_m']);axis=s['tool_axis']
if np.linalg.norm(goal-arm.ee())>.03:raise RuntimeError('Not a near return')
if abs(arm.gripper()-s['after']['gripper_ratio'])>.01:raise RuntimeError('Aperture changed')
r=dict(source=str(a.source),tool_axis=axis,plan=plan_pose(arm,goal,axis),motion_commanded=False)
a.output.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
