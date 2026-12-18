"""Execute one image-defined local calibration validation, 2026-10-16.

Uses only the measured local image Jacobian for the requested Cartesian delta.
Fresh measured state must match the last observation. Public native path and
articulated checks remain required; no calibration writes or global depth claim.
The image goal is a test marker in free space, not an object grasp command.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import cv2
from PIL import Image

def validated_reference(fit):
    """Retain independent holdout provenance through a frozen-fit refresh."""
    current=fit
    for _ in range(8):
        if current.get('motion_rank')!=3 or current['rows'][-1]['prediction_error_px']>2:
            raise RuntimeError('No independently validated local image response')
        if current.get('holdout_last'):
            return current
        if not current.get('fixed_fit'):
            break
        parent=json.loads(Path(current['fixed_fit']).read_text())
        if (current['baseline_sha256']!=parent['baseline_sha256'] or
                current['selection']!=parent['selection'] or
                not np.array_equal(current['jacobian_px_per_m'],parent['jacobian_px_per_m'])):
            raise RuntimeError('Frozen-fit provenance changed')
        current=parent
    raise RuntimeError('No independent holdout ancestor')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--image-delta',type=float,nargs=2,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub.motion import Arm
    from hub import vision
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'flask_cycles/visual_lift'))
    from verify_lift import background_check
    fit=json.loads(a.fit.read_text());last=fit['rows'][-1]
    obs=json.loads((Path(last['capture'])/'report.json').read_text());base=Path(fit['baseline'])
    arm=Arm(obs['after']['arm']);current=arm.state()
    if np.max(np.abs(np.array(current['q_rad'])-obs['after']['q_rad']))>.0015:
        raise RuntimeError('Arm no longer matches the measured image observation')
    fresh=vision.snapshot(obs['camera'])
    if fresh.age_s>1:raise RuntimeError('Fresh image required')
    reference=cv2.cvtColor(np.array(Image.open(Path(last['capture'])/'raw.png')),cv2.COLOR_RGB2GRAY)
    background=background_check(reference,cv2.cvtColor(fresh.rgb,cv2.COLOR_RGB2GRAY),np.zeros_like(reference))
    if not background['ok']:raise RuntimeError(f'Current camera evidence changed: {background}')
    validated_reference(fit)
    delta=np.linalg.pinv(np.array(fit['jacobian_px_per_m']))@np.array(a.image_delta)
    if not .01<=np.linalg.norm(delta)<=.05:
        raise RuntimeError('Requested image probe lies outside this bounded test range')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(fit=str(a.fit),before=current,image_delta_px=a.image_delta,delta_robot_m=delta.tolist(),
        target_image_px=(np.array(last['anchor_px'])+a.image_delta).tolist(),fresh_background_check=background,task='image_goal_validation_not_grasp')
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    folder=Path(__file__).resolve().parent
    cmd=[sys.executable,str(folder/'move_capture.py'),'--hub-root',str(a.hub_root),'--arm',arm.name,'--camera',obs['camera'],
        '--delta',*[format(v,'.10f') for v in delta],'--output',str(a.output/'move'),
        '--observation-output',str(a.output/'pose'),'--execute','--axis-reference',str(base/'report.json')]
    with (a.output/'move.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
    move=json.loads((a.output/'move/report.json').read_text())
    if not move['motion_commanded'] or 'result' not in move:raise RuntimeError('Probe preflight refused')
    observation=json.loads((a.output/'pose/report.json').read_text())
    if observation['frame_s']!=move['after_frame_s']:raise RuntimeError('Probe observation differs from settled move frame')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
