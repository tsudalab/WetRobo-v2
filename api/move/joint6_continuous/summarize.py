"""Retain native evidence and plot commanded/measured continuous rolls, 2026-10-23."""
import argparse
import json
from pathlib import Path
import numpy as np
from audit_trace import audit


def summarize(runs,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    output.mkdir(parents=True,exist_ok=True)
    rows=[];fig,axes=plt.subplots(len(runs),1,figsize=(8,3.2*len(runs)),squeeze=False)
    for directory,ax in zip(runs,axes[:,0]):
        receipt=directory/'motion/report.json'
        if not receipt.exists():receipt=directory/'report.json'
        report=json.loads(receipt.read_text());result=report.get('result') or report.get('refusal',{})
        source=Path(result['stream']['log']);archive=receipt.parent/'native-motion.jsonl'
        if not archive.exists():archive.write_bytes(source.read_bytes())
        trace=audit(archive);(directory/'trace.json').write_text(json.dumps(trace,indent=2)+'\n')
        records=[json.loads(line) for line in archive.read_text().splitlines()]
        samples=[r for r in records if r.get('phase')=='step']
        start=trace['plans'][0]['start'][5];t0=samples[0]['unix_s']
        times=[r['unix_s']-t0 for r in samples]
        ax.plot(times,[np.degrees(r['command'][5]-start) for r in samples],label='Command',linestyle='--')
        ax.plot(times,[np.degrees(r['q'][5]-start) for r in samples],label='Encoder')
        ax.set(title=directory.name,xlabel='Trajectory time (s)',ylabel='Wrist rotation (deg)');ax.grid(alpha=.25);ax.legend()
        rows.append(dict(run=str(directory),reached=result.get('reached'),error=report.get('error'),
            requested_deg=report['angle_deg'],achieved_deg=result['achieved_angle_deg'],
            total_s=result['timings_s']['total'],trajectory_span_s=trace['sample_span_s'],
            samples=trace['samples'],max_gap_s=trace['max_gap_s'],max_tracking_error_rad=trace['max_tracking_error_rad'],
            peak_abs_torque_Nm=trace['peak_abs_torque_Nm'],held_joint_drift_rad=trace['max_held_joint_drift_rad'],
            snapshot=report['views']['snapshot']['url'],native_log=str(archive)))
    fig.tight_layout();fig.savefig(output/'trajectories.png',dpi=150);plt.close(fig)
    (output/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('runs',nargs='+',type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();print(json.dumps(summarize(a.runs,a.output)))
