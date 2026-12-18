"""Find a reachable empty-tool downward staging pose from current feedback.

First trial 2026-10-18. Candidate Cartesian offsets are bounded hypotheses in a
visually reviewed free region, not remembered joint poses. No actuator calls.
Only a candidate passing both native path and articulated checks is exported.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--toward-report',type=Path,help='Reviewed distant hover: approach its position and down direction in bounded fractions')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from hub import clearance
from validate_pose import plan_pose,audit_sweep
arm=Arm(a.arm);start=arm.ee();up=-arm.down_axis();axis=arm.down_axis()
a.output.mkdir(parents=True,exist_ok=False)
rows=[]
candidates=[(start+amount*up,axis,dict(vertical_shift_m=amount)) for amount in [0.,.03,.06]]
if a.toward_report:
    reference=json.loads(a.toward_report.read_text())[0]['hover_plan']
    toward=np.array(reference['goal'])
    initial=arm.tool_axis()
    candidates=[]
    for fraction,turn in [(.5,.5),(.75,.75),(1.,.5),(1.,.75)]:
        direction=(1-turn)*initial+turn*axis
        direction/=np.linalg.norm(direction)
        candidates.append((start+fraction*(toward-start),direction,dict(position_fraction=fraction,axis_fraction=turn)))
for goal,axis,description in candidates:
    plan=plan_pose(arm,goal,axis)
    row=dict(candidate_index=len(rows),hover_plan=plan,**description)
    rows.append(row)
    if plan['valid']:
        row['path']=clearance.check_path(arm,[goal],camera=a.camera)
        if row['path']['ok']:
            row['audit']=audit_sweep(arm,plan,a.camera,False,[],a.output/f'sweep{len(rows)-1}')
            if row['audit']['ok']:break
(a.output/'report.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps([dict(candidate=r['candidate_index'],valid=r['hover_plan']['valid'],reasons=r['hover_plan']['reasons'],path=r.get('path',{}).get('ok'),audit=r.get('audit',{}).get('ok')) for r in rows]))
