"""Purple-run adapter composing existing grid-transfer preparation and grip.

Reuse: microtube_grid_transfer.execute owns all motion, grip_cap owns closing,
reviewed_phase.js owns camera handoffs. This adapter only sequences preparation
and grip and prints compact receipts. No thresholds or motion policy are added.
"""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import microtube_grid_transfer as transfer

def run(config, phase, output, dry_run=False):
    output.mkdir(parents=True,exist_ok=True)
    phases=['orient_source','grip'] if phase=='prepare_grip' else [phase]
    results={}
    for step in phases:
        folder=output/step;folder.mkdir(exist_ok=True)
        result=transfer.execute(config,step,folder,dry_run)
        transfer.save(folder/'report.json',result)
        results[step]=result
    transfer.save(output/'report.json',results)
    print(json.dumps({'report':str(output/'report.json'), 'phases':phases,
        'measurements':{step:{k:v for k,v in result.items() if k in
            ('grip','reach','jaw_width_mm','displacement_m','park','release','after')}
            for step,result in results.items()}},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--phase',required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args();run(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
