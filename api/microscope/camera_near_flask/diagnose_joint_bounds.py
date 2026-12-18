"""Record measured joint bounds after a guarded Cartesian move, 2026-10-19.

Read-only diagnostic. Never changes bounds or dispatches recovery commands.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub.motion import Arm
arm=Arm(a.arm);q=arm.q();limits=arm.ik.model.jnt_range[arm.ik.dof_ids];limited=arm.ik.model.jnt_limited[arm.ik.dof_ids].astype(bool)
rows=[]
for i,(value,bound,active) in enumerate(zip(q,limits,limited)):
 excess=max(bound[0]-value,value-bound[1],0) if active else 0
 rows.append(dict(joint=i+1,measured_rad=float(value),limited=bool(active),bounds_rad=bound.tolist(),excess_rad=float(excess),excess_deg=float(np.degrees(excess))))
result=dict(unix_s=time.time(),state=arm.state(),joints=rows,motion_commanded=False,all_within_bounds=not any(r['excess_rad']>0 for r in rows))
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
