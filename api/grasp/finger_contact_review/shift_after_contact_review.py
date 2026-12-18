"""Bounded image-selected lateral correction after a verified empty retreat.

Created 2026-10-17 for right-finger-only cap contact. A local image Jacobian is
only a correction hypothesis: neither calibration certification nor contact
permission. Requires a fresh same-pose image, an executed >=40mm vertical retreat,
open empty-hand review, fixed pointing, and native full-tool path checks. No
vertical descent or gripper closure is part of this action.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--review',type=Path,required=True)
    p.add_argument('--retreat',type=Path,required=True)
    p.add_argument('--image-delta-raw-px',nargs=2,type=float,required=True)
    p.add_argument('--reason',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    review=json.loads(a.review.read_text());retreat=json.loads(a.retreat.read_text())
    fit=json.loads(a.fit.read_text());arm=Arm(review['after']['arm'])
    before=arm.state();q=np.asarray(before['q_rad'])
    if not 0 <= time.time()-review['frame_s'] <120:raise RuntimeError('Fresh reviewed image required')
    if np.max(abs(q-review['after']['q_rad']))>.0015:raise RuntimeError('Review pose changed')
    if retreat.get('action')!='retreat' or retreat.get('error') or retreat.get('measured_jaw_retreat',{}).get('vertical_m',0)<.04:
        raise RuntimeError('Completed clear retreat required')
    if np.max(abs(q-retreat['after']['q_rad']))>.0015:raise RuntimeError('Moved since retreat')
    if before['gripper_ratio']<.9:raise RuntimeError('Open empty-hand review required')
    baseline=json.loads((Path(fit['baseline'])/'report.json').read_text())
    if baseline['camera']!=review['camera'] or np.linalg.norm(np.array(arm.tool_axis())-baseline['tool_axis'])>.035:
        raise RuntimeError('Map orientation/camera changed')
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    matrix=np.vstack([fit['jacobian_px_per_m'],up])
    if not np.isfinite(matrix).all() or np.linalg.cond(matrix/np.linalg.norm(matrix,axis=1)[:,None])>30:
        raise RuntimeError('Invalid/ill-conditioned map')
    delta=np.linalg.solve(matrix,np.r_[a.image_delta_raw_px,0.])
    if not np.isfinite(delta).all() or not .01<=np.linalg.norm(delta)<=.03:
        raise RuntimeError('Correction must be10--30mm at fixed height')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=before,review=str(a.review),retreat=str(a.retreat),fit=str(a.fit),
        image_delta_raw_px=a.image_delta_raw_px,delta_m=delta.tolist(),reason=a.reason,
        hardware_motion=False,limitation='Local image correction hypothesis at clear hover; fresh postmove review required, no descent or close authority.')
    cmd=[sys.executable,str(Path(__file__).parents[2]/'calibrate/position_calibration/move_capture.py'),
         '--hub-root',str(a.hub_root),'--arm',arm.name,'--camera',review['camera'],
         '--delta',*map(str,delta),'--axis-reference',str(a.review),
         '--output',str(a.output/'move'),'--observation-output',str(a.output/'observation')]
    if a.execute:cmd.append('--execute')
    report['command']=cmd;(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    with (a.output/'move.log').open('w') as log:
        result=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT)
    path=a.output/'move/report.json'
    if path.exists():report['hardware_motion']=json.loads(path.read_text()).get('motion_commanded',False)
    report['returncode']=result.returncode;(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2));raise SystemExit(result.returncode)


if __name__=='__main__':main()
