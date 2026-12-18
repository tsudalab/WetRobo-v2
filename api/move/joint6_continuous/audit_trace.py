"""Summarize measured wrist trajectory and timing from native logs, 2026-10-23."""
import argparse
import json
from pathlib import Path
import numpy as np


def audit(path):
    records=[json.loads(line) for line in path.read_text().splitlines()]
    plans=[r for r in records if r.get('phase')=='plan']
    samples=[r for r in records if r.get('phase')=='step']
    settled=[r for r in records if r.get('phase')=='final_settle']
    result=dict(log=str(path),plans=plans,faults=[r for r in records if r.get('phase')=='fault'])
    if not samples:return result
    t=np.array([r['unix_s'] for r in samples]);q=np.array([r['q'] for r in samples])
    start=np.array(plans[0]['start']);last=(settled or samples)[-1]
    result.update(samples=len(samples),sample_span_s=float(t[-1]-t[0]),
                  max_gap_s=float(np.max(np.diff(t))) if len(t)>1 else 0,
                  sampled_angle_deg=np.degrees(q[:,5]-start[5]).tolist(),
                  relative_times_s=(t-t[0]).tolist(),
                  settled_angle_deg=float(np.degrees(last['q'][5]-start[5])),
                  max_held_joint_drift_rad=float(np.max(abs(q[:,:5]-start[:5]))),
                  max_tracking_error_rad=max(r['tracking_error_rad'] for r in samples),
                  peak_abs_torque_Nm=np.max(abs(np.array([r['torque_Nm'] for r in samples])),axis=0).tolist())
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('log',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=audit(a.log);a.output.write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps({k:v for k,v in r.items() if k not in ('sampled_angle_deg','relative_times_s')}))
