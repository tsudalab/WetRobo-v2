"""Compute an axial-jaw-preserving pointing hypothesis, 2026-10-17.

No actuation. Runtime tool geometry and reviewed current axis determine the
translation; actual public IK, whole-tool and payload checks remain required.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','current','output'):p.add_argument('--'+key,type=Path,required=True)
direction=p.add_mutually_exclusive_group(required=True)
direction.add_argument('--axis-reference',type=Path)
direction.add_argument('--down',action='store_true',help='Use runtime registered downward direction')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
current=json.loads(a.current.read_text())
arm=Arm(current['after']['arm'],token='')
target={'tool_axis':arm.down_axis()} if a.down else json.loads(a.axis_reference.read_text())
offset=np.array(arm.profile['tool']['jaw_point_link6_m'],float)
if np.linalg.norm(offset[:2])>1e-9:raise RuntimeError('Full candidate rotation required for nonaxial jaw')
if np.max(abs(arm.q()-current['after']['q_rad']))>.0015:raise RuntimeError('Reviewed pose changed')
before=np.array(current['tool_axis']);after=np.array(target['tool_axis']);after/=np.linalg.norm(after)
delta=offset[2]*(before-after)
record=dict(tool_axis=after.tolist(),delta_m=delta.tolist(),axial_jaw_offset_m=float(offset[2]),
            source=str(a.current),axis_reference=str(a.axis_reference),status='Pointing hypothesis; no actuation, no payload clearance claim')
a.output.write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))
