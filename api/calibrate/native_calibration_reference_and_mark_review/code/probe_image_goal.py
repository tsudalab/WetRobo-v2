"""Execute one image-defined local calibration validation, 2026-10-16.

Uses only the measured local image Jacobian for the requested Cartesian delta.
Fresh measured state must match the last observation. Public native path and
articulated checks remain required; no calibration writes or global depth claim.
The image goal is a free-space positioning command, never a gripper close.
find_api (2026-10-24) found this probe and plan_vertical_translation; extend this
measured image solver for height-preserving hover alignment rather than copy it.

Reuse audit2026-10-24 (refresh): inspected hub.calibrate and method
local_image_motion_frozen_fit_provenance_20261017/METHOD.md and its probe source.
The latter is this workflow's existing validated_reference ancestry contract;
retain it and import empirical_motion.capture/track for automatic observation
refresh. hub.calibrate registers camera extrinsics, whereas this local image
response never changes them. No second provenance or tracking implementation.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import cv2
from PIL import Image
from types import SimpleNamespace


def refresh_reference(*, hub_root, fit_path, output, capture_api=None, track_api=None,
                      max_prediction_error_px=2.):
    """Remeasure current tool features with the existing frozen-fit APIs.

    Reuse audit2026-10-24: empirical_motion already captures/tracks and retains
    the original holdout provenance. A changed encoder sample needs refreshed
    evidence, not replay of calibration moves or a changed global transform.
    This function performs no arm movement and never refits the Jacobian.
    """
    from empirical_motion import capture, track
    capture_api, track_api = capture_api or capture, track_api or track
    fit_path, output = Path(fit_path), Path(output)
    fit = json.loads(fit_path.read_text())
    validated_reference(fit, max_prediction_error_px=max_prediction_error_px)
    old = json.loads((Path(fit['rows'][-1]['capture'])/'report.json').read_text())
    output.mkdir(parents=True, exist_ok=False)
    selection = output/'selection.json'
    selection.write_text(json.dumps(fit['selection'], indent=2)+'\n')
    current = output/'current'
    capture_api(SimpleNamespace(hub_root=Path(hub_root), arm=old['after']['arm'],
                                camera=old['camera'], output=current))
    track_api(SimpleNamespace(hub_root=Path(hub_root), baseline=Path(fit['baseline']),
        selection=selection, samples=[Path(row['capture']) for row in fit['rows']]+[current],
        fixed_fit=fit_path, output=output/'tracked', affine=fit['tracking_model']=='affine',
        sequential=False, holdout_last=False))
    refreshed = output/'tracked/report.json'
    validated_reference(json.loads(refreshed.read_text()), max_prediction_error_px=max_prediction_error_px)
    return refreshed

def solve_image_delta(jacobian, image_delta, up=None, vertical_delta=None):
    """Solve image translation, optionally prescribing true vertical travel."""
    matrix=np.asarray(jacobian,float);goal=np.asarray(image_delta,float)
    if vertical_delta is None:
        return np.linalg.pinv(matrix)@goal
    vertical=np.asarray(up,float);vertical/=np.linalg.norm(vertical)
    return np.linalg.solve(np.vstack([matrix,vertical]),np.r_[goal,vertical_delta])

def hover_image_delta(jacobian, up, anchor_px, target_px, height_report,
                      anchor_names, target_name, camera_plane=False):
    """Project a measured relative height into the local image response.

    This is a local parallax approximation. Selected depth surfaces and their
    correspondence to the tracked visual anchor require current image review.
    """
    points=height_report['selections']
    height=float(np.mean([points[n]['height_above_table_m'] for n in anchor_names])
                 -points[target_name]['height_above_table_m'])
    vertical=np.asarray(up,float);vertical/=np.linalg.norm(vertical)
    if camera_plane:
        normal=np.asarray(height_report['table_plane_camera']['normal'],float)
        normal/=np.linalg.norm(normal)
        point=np.asarray(points[target_name]['point_m'])+normal*height
        k=height_report['intrinsics']
        goal=np.array([k['fx']*point[0]/point[2]+k['cx'],
                       k['fy']*point[1]/point[2]+k['cy']])
    else:
        goal=np.asarray(target_px,float)+np.asarray(jacobian)@vertical*height
    return goal-np.asarray(anchor_px),height

def validated_reference(fit, *, max_prediction_error_px=2.):
    """Retain independent holdout provenance through a frozen-fit refresh."""
    if not np.isfinite(max_prediction_error_px) or max_prediction_error_px <= 0:
        raise ValueError('Finite positive prediction review tolerance required')
    current=fit
    for _ in range(8):
        if current.get('motion_rank')!=3 or current['rows'][-1]['prediction_error_px']>max_prediction_error_px:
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
    goals=p.add_mutually_exclusive_group(required=True)
    goals.add_argument('--image-delta',type=float,nargs=2)
    goals.add_argument('--target-pixel',type=float,nargs=2)
    p.add_argument('--height-report',type=Path)
    p.add_argument('--anchor-height-points',nargs='+')
    p.add_argument('--target-height-point')
    p.add_argument('--camera-plane-hover',action='store_true',
                   help='Project hover in the measurement camera using its table normal and intrinsics; no robot transform')
    p.add_argument('--vertical-delta-m',type=float)
    p.add_argument('--max-distance-m',type=float,default=.05,
                   help='Existing probe excursion bound, selected for the reviewed free region')
    p.add_argument('--plan-only',action='store_true')
    p.add_argument('--max-prediction-error-px', type=float, default=2.,
                   help='Explicit task review tolerance for existing local-map prediction evidence; does not rewrite calibration results')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub.motion import Arm
    from hub import vision
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'flask_cycles/visual_lift'))
    from verify_lift import background_check
    fit=json.loads(a.fit.read_text());last=fit['rows'][-1]
    obs=json.loads((Path(last['capture'])/'report.json').read_text());base=Path(fit['baseline'])
    arm=Arm(obs['after']['arm']);current=arm.state()
    if np.max(np.abs(np.array(current['q_rad'])-obs['after']['q_rad']))>.0015:
        a.fit=refresh_reference(hub_root=a.hub_root,fit_path=a.fit,
                                output=a.output.with_name(a.output.name+'_reference'),
                                max_prediction_error_px=a.max_prediction_error_px)
        fit=json.loads(a.fit.read_text());last=fit['rows'][-1]
        obs=json.loads((Path(last['capture'])/'report.json').read_text())
        current=arm.state()
    fresh=vision.snapshot(obs['camera'])
    if fresh.age_s>1:raise RuntimeError('Fresh image required')
    reference=cv2.cvtColor(np.array(Image.open(Path(last['capture'])/'raw.png')),cv2.COLOR_RGB2GRAY)
    background=background_check(reference,cv2.cvtColor(fresh.rgb,cv2.COLOR_RGB2GRAY),np.zeros_like(reference))
    if not background['ok']:raise RuntimeError(f'Current camera evidence changed: {background}')
    validated_reference(fit, max_prediction_error_px=a.max_prediction_error_px)
    up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    relative_height=None
    if a.target_pixel is not None:
        if not (a.height_report and a.anchor_height_points and a.target_height_point):
            p.error('Target hover requires reviewed height evidence and point names')
        height_evidence=json.loads(a.height_report.read_text())
        if a.camera_plane_hover and height_evidence['camera']!=obs['camera']:
            p.error('Camera-plane projection requires the same measurement and image camera')
        image_delta,relative_height=hover_image_delta(fit['jacobian_px_per_m'],up,
            last['anchor_px'],a.target_pixel,height_evidence,
            a.anchor_height_points,a.target_height_point,a.camera_plane_hover)
    else:
        image_delta=np.asarray(a.image_delta,float)
    delta=solve_image_delta(fit['jacobian_px_per_m'],image_delta,up,a.vertical_delta_m)
    if not .01<=np.linalg.norm(delta)<=a.max_distance_m:
        raise RuntimeError('Requested image probe lies outside this bounded test range')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(fit=str(a.fit),before=current,image_delta_px=image_delta.tolist(),delta_robot_m=delta.tolist(),
        target_image_px=(np.array(last['anchor_px'])+image_delta).tolist(),fresh_background_check=background,
        task='image_goal_positioning_not_grasp',vertical_delta_m=a.vertical_delta_m,
        relative_anchor_height_m=relative_height,height_report=str(a.height_report) if a.height_report else None,
        camera_plane_hover=a.camera_plane_hover,motion_commanded=False,
        max_prediction_error_px=a.max_prediction_error_px)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    if a.plan_only:
        print(json.dumps(report,indent=2));return
    folder=Path(__file__).resolve().parent
    cmd=[sys.executable,str(folder/'move_capture.py'),'--hub-root',str(a.hub_root),'--arm',arm.name,'--camera',obs['camera'],
        '--delta',*[format(v,'.10f') for v in delta],'--output',str(a.output/'move'),
        '--observation-output',str(a.output/'pose'),'--execute','--axis-reference',str(base/'report.json')]
    with (a.output/'move.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
    move=json.loads((a.output/'move/report.json').read_text())
    if not move['motion_commanded'] or 'result' not in move:raise RuntimeError('Probe preflight refused')
    observation=json.loads((a.output/'pose/report.json').read_text())
    if observation['frame_s']!=move['after_frame_s']:raise RuntimeError('Probe observation differs from settled move frame')
    report['motion_commanded']=True
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
