"""Compute remaining Cartesian carry from live observation and interrupted intent.

2026-10-18. No motion. Old target is continuation intent, never a reusable pose;
caller reviews current scene, new IK, complete payload and cap orientation.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('interrupted','current','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();old=json.loads(a.interrupted.read_text());cur=json.loads(a.current.read_text())
goal=np.array(old['plan']['goal']);delta=goal-np.array(cur['after']['ee_xyz_m'])
row=dict(delta_m=delta.tolist(),tool_axis=old['tool_axis_requested'],goal_m=goal.tolist(),
 current=str(a.current),interrupted_intent=str(a.interrupted),status='Continuation hypothesis requiring fresh checks')
a.output.write_text(json.dumps(row,indent=2)+'\n');print(json.dumps(row,indent=2))
