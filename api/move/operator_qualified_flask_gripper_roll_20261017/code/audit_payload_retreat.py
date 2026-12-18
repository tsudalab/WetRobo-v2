"""Read-only full-path distance trend for an occupied start, 2026-10-17.

Reports whether a positive-clearance carried-object envelope moves away from
its nearest obstacle until the unchanged free-space margin is reached.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path)
a=p.parse_args();d=np.load(a.archive);r=json.loads((a.archive.parent/'report.json').read_text())
g=d['payload_distances'];margin=r['payload']['required_margin_m']
bad=np.flatnonzero(g<margin);prefix=g[:int(bad[-1])+2] if len(bad) else g[:1]
result=dict(samples=len(g),start_gap_m=float(g[0]),end_gap_m=float(g[-1]),minimum_gap_m=float(min(g)),
    required_margin_m=margin,below_margin_samples=len(bad),minimum_prefix_step_m=float(np.min(np.diff(prefix))) if len(prefix)>1 else 0,
    contiguous_below_margin=bool(np.array_equal(bad,np.arange(len(bad)))),
    monotonic_escape=bool(len(bad)>0 and g[0]>.01 and g[-1]>=margin and np.min(np.diff(prefix))>=-1e-7 and np.array_equal(bad,np.arange(len(bad)))) ,
    motion_commanded=False,limitation='Geometric hypothesis only; no runtime guard waiver or motion authority.')
(a.archive.parent/'retreat-trend.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
