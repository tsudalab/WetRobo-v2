"""Benchmark frozen-cloud payload bounds against the exhaustive prior policy.

Created 2026-10-13. No hardware imports or actions. Uses archived actual cloud,
poses and reviewed convex vertices; reports threshold equivalence and elapsed
time only. The archived results do not authorize any current robot movement.
"""
import argparse
import json
from pathlib import Path
import time
import numpy as np
from scipy.spatial import ConvexHull
from payload_visual_hull import conservative_cloud_gap


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arrays',type=Path,required=True)
    parser.add_argument('--refinement',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    arrays=dict(np.load(args.arrays))
    refinement=json.loads(args.refinement.read_text())
    vertices=np.array(refinement['refined_vertices_local_m'])
    hull=ConvexHull(vertices)
    lower,upper=vertices.min(axis=0),vertices.max(axis=0)
    world=np.array([vertices@r.T+o for r,o in zip(arrays['rotations'],arrays['origins'])])
    allowance=float(np.max(np.linalg.norm(np.diff(world,axis=0),axis=2),initial=0))
    required=.02+allowance
    rows=[]
    for sample in np.unique([0,30,100,200,len(arrays['q'])-1]):
        points=(arrays['cloud']-arrays['origins'][sample])@arrays['rotations'][sample]
        start=time.perf_counter()
        face_gap=np.maximum(0,np.max(points@hull.equations[:,:3].T+hull.equations[:,3],axis=1))
        exhaustive=np.maximum(face_gap,np.linalg.norm(points-np.clip(points,lower,upper),axis=1))
        exhaustive_s=time.perf_counter()-start
        start=time.perf_counter()
        bound=conservative_cloud_gap(points,hull,lower,upper,required)
        broad_s=time.perf_counter()-start
        expected=bool(exhaustive.min()>=required)
        if bound['passes_required_margin']!=expected:
            raise AssertionError('Broad-phase decision differed from exhaustive calculation')
        if bound['minimum_lower_bound_m']>exhaustive.min()+1e-10:
            raise AssertionError('Broad-phase diagnostic not a conservative bound')
        rows.append({'sample':int(sample),'exhaustive_minimum_m':float(exhaustive.min()),
            'broad_phase':bound,'exhaustive_s':exhaustive_s,'broad_phase_s':broad_s,
            'speed_ratio':exhaustive_s/broad_s,'decision_identical':True})
    result={'hardware_actions':False,'live_motion_authority':False,
        'arrays':str(args.arrays.resolve()),'refinement':str(args.refinement.resolve()),
        'cloud_points':len(arrays['cloud']),'faces':len(hull.equations),
        'required_margin_m':required,'sampling_allowance_m':allowance,
        'total_exhaustive_s':sum(r['exhaustive_s'] for r in rows),
        'total_broad_phase_s':sum(r['broad_phase_s'] for r in rows),'samples':rows}
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':
    main()
