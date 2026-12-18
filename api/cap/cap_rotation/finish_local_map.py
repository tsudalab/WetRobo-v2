"""Finish a reviewed calibration refit without replaying its collected motions.

2026-10-20. Delegates the one new probe and frozen-fit review to existing public
workflow adapters; preserves all failure receipts and never retries a dispatch.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','fit','selection','output'):
    p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--image-delta',nargs=2,type=float,required=True)
a=p.parse_args();fit=json.loads(a.fit.read_text())
folder=Path(__file__).parents[2]/'calibrate/position_calibration'
sys.path.insert(0,str(folder))
from probe_image_goal import validated_reference
validated_reference(fit)
if json.loads(a.selection.read_text())!=fit['selection']:
    raise RuntimeError('Selection differs from refit')
a.output.mkdir(parents=True,exist_ok=False)
state=dict(status='running',fit=str(a.fit),started_s=time.time(),collection_replayed=False)
def save():(a.output/'report.json').write_text(json.dumps(state,indent=2)+'\n')
def run(name,args):
    with (a.output/f'{name}.log').open('w') as log:
        subprocess.run([sys.executable,*map(str,args)],stdout=log,stderr=subprocess.STDOUT,check=True)
save()
try:
    run('probe',[folder/'probe_image_goal.py','--hub-root',a.hub_root,'--fit',a.fit,
        '--image-delta',*a.image_delta,'--output',a.output/'probe'])
    run('verify',[folder/'empirical_motion.py','--hub-root',a.hub_root,'track',
        '--baseline',fit['baseline'],'--selection',a.selection,'--samples',
        *[r['capture'] for r in fit['rows']],a.output/'probe/pose','--affine',
        '--fixed-fit',a.fit,'--output',a.output/'verification'])
    actual=json.loads((a.output/'verification/report.json').read_text())['rows'][-1]
    probe=json.loads((a.output/'probe/report.json').read_text())
    state['actual_image_goal_error_px']=float(np.linalg.norm(np.array(actual['anchor_px'])-probe['target_image_px']))
    state['frozen_prediction_error_px']=actual['prediction_error_px']
    state['passed']=state['actual_image_goal_error_px']<=2 and state['frozen_prediction_error_px']<=2
    state['status']='completed' if state['passed'] else 'review_required'
except Exception as exc:
    state.update(status='review_required',error=str(exc));raise
finally:
    state['finished_s']=time.time();save();print(json.dumps(state,indent=2))
