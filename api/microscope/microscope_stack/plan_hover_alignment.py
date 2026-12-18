"""Plan a fixed-height visual hover correction using a verified local map.

First trial 2026-10-18. Source support/silhouette height and the selected image
anchor remain hypotheses. No actuator calls, calibration writes or grasp proof.
Use fresh endpoint imagery and native path checks before executing the result.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','fit','probe','target','output'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--target-raw-norm',nargs=2,type=float,required=True)
    p.add_argument('--align-vertical-image-line',action='store_true',
        help='Correct only offset perpendicular to measured vertical image motion; depth remains unresolved')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
    from hub.motion import Arm
    from probe_image_goal import validated_reference
    from PIL import Image
    fit=json.loads(a.fit.read_text());validated_reference(fit)
    probe=json.loads(a.probe.read_text());last=fit['rows'][-1]
    error=float(np.linalg.norm(np.array(last['anchor_px'])-probe['target_image_px']))
    if error>2 or last['inliers']<8 or not last['background']['ok']:
        raise RuntimeError('Actual image goal verification failed')
    obsdir=Path(last['capture']);obs=json.loads((obsdir/'report.json').read_text())
    arm=Arm(obs['after']['arm']);before=arm.state()
    if np.max(abs(np.array(before['q_rad'])-obs['after']['q_rad']))>.0015:
        raise RuntimeError('Current pose differs from verified image')
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
    if np.linalg.norm(offset[:2])>1e-9:raise RuntimeError('Axial jaw required')
    target=np.array(json.loads(a.target.read_text())['selections']['body_front_hypothesis']['point_robot_m'])
    jaw=arm.ee()+offset[2]*arm.tool_axis()
    height=float((jaw-target)@up)
    if not .03<height<.15:raise RuntimeError('Not an inspected distant hover')
    w,h=Image.open(obsdir/'raw.png').size
    matrix=np.array(fit['jacobian_px_per_m'])
    target_px=np.array(a.target_raw_norm)*[w-1,h-1]
    desired_hover=target_px-matrix@(-height*up)
    delta_px=desired_hover-np.array(last['anchor_px'])
    delta=np.linalg.solve(np.vstack([matrix,up]),np.r_[delta_px,0.])
    if a.align_vertical_image_line:
        image_up=matrix@up
        normal=np.array([-image_up[1],image_up[0]])/np.linalg.norm(image_up)
        delta=np.linalg.pinv(np.vstack([normal@matrix,up]))@np.r_[normal@(target_px-last['anchor_px']),0.]
        delta_px=matrix@delta
        desired_hover=np.array(last['anchor_px'])+delta_px
    bounded=bool(np.isfinite(delta).all() and .01<=np.linalg.norm(delta)<=.06)
    result=dict(created_s=time.time(),before=before,fit=str(a.fit),target=str(a.target),
        observation=str(obsdir),target_raw_norm=a.target_raw_norm,
        image_goal_verified_error_px=error,jaw_height_above_selected_body_m=height,
        desired_hover_raw_px=desired_hover.tolist(),delta_raw_px=delta_px.tolist(),
        delta_robot_m=delta.tolist(),bounded=bounded,motion_commanded=False,
        mode='vertical_image_line_depth_unresolved' if a.align_vertical_image_line else 'support_height_hypothesis',
        limitation='Selected jaw anchor and body height are uncertain; visual finger review required after native checked motion.')
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
    if not bounded:raise RuntimeError('Correction outside 10--60 mm local hypothesis bound')


if __name__=='__main__':main()
