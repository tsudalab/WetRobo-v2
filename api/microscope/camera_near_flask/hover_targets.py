"""Derive hover search targets from fresh measured source, 2026-10-18.

Standoffs are explicit planning hypotheses; this script never sends motion.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','source','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--arm',required=True)
a=p.parse_args();profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
source=json.loads(a.source.read_text());cap=np.array(source['selections']['target_cap']['point_robot_m'])
rows={f'hover_{int(h*1000)}':dict(point_robot_m=(cap+h*up).tolist(),standoff_m=h) for h in (.04,.08,.12)}
a.output.write_text(json.dumps(dict(source=str(a.source),selections=rows,motion_commanded=False),indent=2)+'\n')
