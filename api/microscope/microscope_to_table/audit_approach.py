"""Read-only articulated audit of feasible target approach hypotheses.

First checked 2026-10-16. Reuses the hub's measured tool geometry and existing
audited predictor, preserving all obstacles. No motion authority: target depth
and full-arm semantic-scene checks remain separate prerequisites.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--search',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--limit',type=int,default=0,
        help='Limit sampled candidates; zero audits all. This is not an exhaustive reachability proof.')
    p.add_argument('--rank-level',action='store_true',
        help='Audit the most nearly level closing axes first; preserves original candidate indexes.')
    p.add_argument('--candidates',nargs='+',type=int,help='Explicit original indexes selected for reviewed approach geometry')
    p.add_argument('--standoff-m',type=float,default=.05,
        help='Experimental pregrasp standoff, verified by a fresh geometric audit.')
    p.add_argument('--lift-m',type=float,default=0,
        help='Additional hover offset along runtime vertical, metres.')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    arm=Arm(a.arm)
    data=json.loads(a.search.read_text())
    a.output.mkdir(parents=True,exist_ok=False)
    results=[]
    candidates=list(enumerate(data['candidates']))
    if a.candidates:
        candidates=[item for item in candidates if item[0] in a.candidates]
    if a.rank_level:
        candidates.sort(key=lambda item:(not item[1]['plan']['valid'],item[1]['closing_axis_tilt_deg']))
    for i,c in candidates:
        if not c['plan']['valid']:
            continue
        if a.limit and len(results)>=a.limit:
            break
        up=np.array(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
        hover=np.array(c['plan']['goal'])-a.standoff_m*np.array(c['axis'])+a.lift_m*up
        plan=plan_pose(arm,hover,c['axis'])
        audit=audit_sweep(arm,plan,a.camera,False,[],a.output/f'candidate{i}')
        results.append(dict(candidate_index=i,hover_plan=plan,audit=audit))
        (a.output/'report.json').write_text(json.dumps(results,indent=2)+'\n')
        print(json.dumps(dict(candidate_index=i,target=c['target'],hover_valid=plan['valid'],
            audit_ok=audit.get('ok'),audit=audit)),flush=True)
    (a.output/'report.json').write_text(json.dumps(results,indent=2)+'\n')


if __name__=='__main__':
    main()
