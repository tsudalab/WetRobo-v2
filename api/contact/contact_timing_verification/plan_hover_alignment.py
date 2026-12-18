"""Plan a fixed-height visual hover correction using a verified local map.

First trial 2026-10-18. Source support/silhouette height and the selected image
anchor remain hypotheses. Planning is the default; --execute delegates travel
and observation to move_capture.move_level_reference with --level-config.
Neither mode writes camera calibration or establishes a grasp.

Reuse audit 2026-11-07: compared this worktree entrypoint with
api/contact/contact_timing_verification/plan_hover_alignment.py. This is
an extension of that existing planner, retaining its local-map correction.
Read api/grasp/align-grasp-direction/SKILL.md (orientation adjustment),
api/grasp/review-grasp-contact/SKILL.md (per-finger contact/lift review), and
api/cap/cap_rotation/reviewed_vertical_move.py (motion/evidence
composition). Those APIs do not replace this fixed-height image translation.
The empirical-image-calibration skill supplies the existing map workflow;
probe_image_goal.validated_reference and refresh_reference supply validation
and fresh tracking. Optional execution calls the existing level-closing
move/capture adapter. No tracker, controller or contact-review logic is copied.
Named targets and explicit coarse review allowances retain measured errors and
the original two-pixel verdict; they do not relabel a failed calibration.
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
    p.add_argument('--target-name',default='body_front_hypothesis')
    p.add_argument('--review-error-px',type=float,default=2.,
        help='Explicit coarse-hover review allowance; original calibration result is unchanged')
    p.add_argument('--execute',action='store_true',help='Execute through existing level-closing move/capture adapter')
    p.add_argument('--level-config',type=Path)
    p.add_argument('--align-vertical-image-line',action='store_true',
        help='Correct only offset perpendicular to measured vertical image motion; depth remains unresolved')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
    from hub.motion import Arm
    from probe_image_goal import validated_reference, refresh_reference
    from PIL import Image
    fit=json.loads(a.fit.read_text());validated_reference(fit,max_prediction_error_px=a.review_error_px)
    probe=json.loads(a.probe.read_text());last=fit['rows'][-1]
    obsdir=Path(last['capture']);obs=json.loads((obsdir/'report.json').read_text())
    arm=Arm(obs['after']['arm']);before=arm.state()
    if np.max(abs(np.array(before['q_rad'])-obs['after']['q_rad']))>.0015:
        # Reuse the existing no-motion frozen tracker after measured settling.
        # Never repeat collection or silently use the old image's jaw anchor.
        a.fit=refresh_reference(hub_root=a.hub_root,fit_path=a.fit,
            output=a.output.with_name(a.output.stem+'_reference'),
            max_prediction_error_px=a.review_error_px)
        fit=json.loads(a.fit.read_text());last=fit['rows'][-1]
        obsdir=Path(last['capture']);obs=json.loads((obsdir/'report.json').read_text())
        before=arm.state()
    error=float(np.linalg.norm(np.array(last['anchor_px'])-probe['target_image_px']))
    if error>a.review_error_px or last['inliers']<8 or not last['background']['ok']:
        raise RuntimeError('Actual image goal verification failed')
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
    if np.linalg.norm(offset[:2])>1e-9:raise RuntimeError('Axial jaw required')
    target=np.array(json.loads(a.target.read_text())['selections'][a.target_name]['point_robot_m'])
    jaw=arm.ee()+offset[2]*arm.tool_axis()
    height=float((jaw-target)@up)
    # Line alignment does not use metric height: it only removes image error
    # perpendicular to observed vertical motion and explicitly leaves depth
    # unresolved. The support-height projection retains its original scope.
    if not a.align_vertical_image_line and not .03<height<.15:
        raise RuntimeError('Not an inspected distant hover')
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
        review_error_px=a.review_error_px,original_two_pixel_goal_passed=bool(error<=2),
        desired_hover_raw_px=desired_hover.tolist(),delta_raw_px=delta_px.tolist(),
        delta_robot_m=delta.tolist(),bounded=bounded,motion_commanded=False,
        mode='vertical_image_line_depth_unresolved' if a.align_vertical_image_line else 'support_height_hypothesis',
        limitation='Selected jaw anchor and body height are uncertain; visual finger review required after native checked motion.')
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
    if not bounded:raise RuntimeError('Correction outside 10--60 mm local hypothesis bound')
    if a.execute:
        from types import SimpleNamespace
        from move_capture import move_level_reference
        move_output=a.output.with_name(a.output.stem+'_move')
        result['execution']=move_level_reference(SimpleNamespace(
            hub_root=a.hub_root,arm=arm.name,camera=obs['camera'],
            level_reference=Path(fit['baseline'])/'report.json',
            level_config=a.level_config,delta=delta.tolist(),
            output=move_output,observation_output=move_output/'observation',execute=True))
        result['motion_commanded']=result['execution'].get('motion_commanded',False)
        a.output.write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()
