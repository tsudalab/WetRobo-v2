"""Summarize exact saved clearance along a proposed retreat, 2026-10-18.

Read-only diagnostic. Positive endpoint clearance alone is not route approval.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__);p.add_argument('report',type=Path)
a=p.parse_args();report=json.loads(a.report.read_text())
out={}
for kind in ('path','audit'):
    result=report.get(kind,report.get('sweep'))
    if kind=='audit':
        evidence=result.get('evidence',{}).get('arrays_path')
        if not evidence:continue
        d=np.load(evidence)['distances']
    else:
        evidence=result.get('refusal_evidence',{}).get('arrays_path')
        if not evidence:continue
        metadata=json.loads(Path(evidence).with_suffix('.json').read_text())
        d=np.array([x['clearance_m'] for x in metadata['samples']])
    out[kind]=dict(start_m=float(d[0]),end_m=float(d[-1]),min_m=float(d.min()),
        largest_reduction_m=float(np.diff(d).min()),minimum_index=int(d.argmin()),count=len(d),
        sample_distances_m=d[np.linspace(0,len(d)-1,min(12,len(d))).astype(int)].tolist())
print(json.dumps(out,indent=2))
