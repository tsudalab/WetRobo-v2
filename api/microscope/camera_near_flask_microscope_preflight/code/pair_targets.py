"""Build upright cap-grasp/placement hypotheses from measured regions, 2026-10-18.

The support projection below the cap assumes an upright flask. This is a
planning hypothesis, not a measured object footprint or payload clearance.
No robot motion or changes to calibration or limits.
"""
import argparse,json
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source-reach','source','table','stage','output'):
    p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--arm',required=True)
a=p.parse_args()
profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
source=json.loads(a.source.read_text());table=json.loads(a.table.read_text());stage=json.loads(a.stage.read_text())
cap=np.array(source['selections']['target_cap']['point_robot_m'])
tablept=np.array(table['selections']['support_surface']['point_robot_m'])
bottom=cap-up*((cap-tablept)@up)
dest=np.array(stage['selections']['support_surface']['point_robot_m'])
reach=json.loads(a.source_reach.read_text())
rows=[dict(axis=c['axis'],source_plan=c['plan']) for c in reach['candidates'] if c['target']=='target_cap' and c['plan']['valid']]
report=dict(source_cap_robot_m=cap.tolist(),source_centre_robot_m=bottom.tolist(),
    destination_cap_robot_m=(dest+cap-bottom).tolist(),destination_centre_robot_m=dest.tolist(),
    cap_above_table_m=float((cap-bottom)@up),candidates=rows,motion_commanded=False,
    source=str(a.source),table=str(a.table),stage=str(a.stage),
    limitation='Upright body and vertical cap-support relation are hypotheses; footprint, hidden geometry and route unverified.')
a.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='candidates'},indent=2))
print('Valid source hypotheses:',len(rows))
