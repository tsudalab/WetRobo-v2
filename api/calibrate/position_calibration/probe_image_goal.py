"""Execute one image-defined local calibration validation, 2026-10-16.

Uses only the measured local image Jacobian for the requested Cartesian delta.
Fresh measured state must match the last observation. Public native path and
articulated checks remain required; no calibration writes or global depth claim.
The image goal is a free-space positioning command, never a gripper close.
The reviewed-anchors mode reuses empirical_motion.fit_image_jacobian and this
module's solve_image_delta, returning a read-only, unvalidated local proposal.
Search on 2026-10-28 found this API; no global transform is
inferred from manually selected tool points. Public motion remains separate.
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

def reviewed_image_proposal(*, hub_root, reviewed_anchors, output, arm=None,
                            image_delta=None, target_pixel=None, vertical_delta_m=0.):
    """Fit reviewed observations and propose a current-relative move; no dispatch."""
    sys.path.insert(0,str(hub_root))
    from hub.motion import Arm
    from empirical_motion import fit_image_jacobian
    samples=json.loads(Path(reviewed_anchors).read_text())
    observations=[json.loads((Path(s['observation'])/'report.json').read_text()) for s in samples]
    xyz=np.asarray([o['after']['ee_xyz_m'] for o in observations])
    uv=np.asarray([s['anchor_px'] for s in samples])
    fit=fit_image_jacobian(xyz[1:]-xyz[0],uv[1:]-uv[0])
    robot=Arm(arm or observations[-1]['after']['arm'])
    delta=np.asarray(image_delta) if image_delta is not None else np.asarray(target_pixel)-uv[-1]
    result=dict(fit=fit,samples=samples,current_state=robot.state(),
        interpretation='Manual landmark local response hypothesis; no independent held-out validation, no camera transform or automatic dispatch',
        delta_m=solve_image_delta(fit['jacobian_px_per_m'],delta,-robot.down_axis(),vertical_delta_m).tolist(),
        motion_commanded=False)
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    (output/'report.json').write_text(json.dumps(result,indent=2))
    (output/'delta.json').write_text(json.dumps([result['delta_m']]))
    return result


def reviewed_image_move(*, output, camera, duration_s, scene_review, execute=False,
                        proposal_api=None, move_api=None, **proposal_args):
    """Compose existing image proposal and reviewed native move/capture APIs.

    find_api 2026-10-28 calls=[probe_image_goal,reviewed_vertical_move] returned
    no composition. Extend this existing solver, import the existing mover.
    Runtime state and aperture come from both lower APIs; pixels remain reviewed
    experimental inputs, never a registered camera transform or grasp claim.
    """
    if proposal_api is None: proposal_api=reviewed_image_proposal
    if move_api is None:
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'cap/cap_rotation'))
        from reviewed_vertical_move import reviewed_vertical_move
        move_api=reviewed_vertical_move
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    result={'status':'proposing','stages':{}}
    receipt=output/'report.json'
    try:
        proposal=proposal_api(output=output/'proposal',**proposal_args)
        result['stages']['proposal']=proposal
        result['status']='dispatching' if execute else 'planning'
        receipt.write_text(json.dumps(result,indent=2))
        moved=move_api(hub_root=proposal_args['hub_root'],arm=proposal['current_state']['arm'],
            camera=camera,output=output/'move',waypoint_deltas=[proposal['delta_m']],
            preserve_rotation=True,duration_s=duration_s,motion_phase='approach',
            scene_review=scene_review,execute=execute)
        result['stages']['move']=moved
        result.update(status=moved['status'],snapshot=moved.get('snapshot'),
                      motion_commanded=moved.get('motion_commanded',False))
    finally:
        receipt.write_text(json.dumps(result,indent=2))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--fit',type=Path)
    p.add_argument('--reviewed-anchors',type=Path,
        help='Read-only local response proposal from reviewed pixels and measured observation folders; no transform registration or dispatch')
    p.add_argument('--arm')
    p.add_argument('--move-camera',help='Compose proposal with reviewed native motion and capture')
    p.add_argument('--duration-s',type=float,default=6.)
    p.add_argument('--scene-review')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--level-config',type=Path,help='Use native level closing with the baseline pointing objective')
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
    if a.reviewed_anchors:
        kwargs=dict(hub_root=a.hub_root,reviewed_anchors=a.reviewed_anchors,arm=a.arm,
            image_delta=a.image_delta,target_pixel=a.target_pixel,
            vertical_delta_m=a.vertical_delta_m,output=a.output)
        if a.move_camera:
            if not a.scene_review:p.error('--move-camera requires --scene-review')
            result=reviewed_image_move(**kwargs,camera=a.move_camera,duration_s=a.duration_s,
                scene_review=a.scene_review,execute=a.execute and not a.plan_only)
        else:result=reviewed_image_proposal(**kwargs)
        print(json.dumps(result));return
    if a.fit is None:p.error('--fit or --reviewed-anchors is required')
    from hub import vision
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/flask_cycles/visual_lift'))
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
        '--observation-output',str(a.output/'pose'),'--execute',
        ('--level-reference' if a.level_config else '--axis-reference'),str(base/'report.json')]
    if a.level_config:cmd.extend(['--level-config',str(a.level_config)])
    with (a.output/'move.log').open('w') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
    move=json.loads((a.output/'move/report.json').read_text())
    if not move['motion_commanded'] or 'result' not in move:raise RuntimeError('Probe preflight refused')
    observation=json.loads((a.output/'pose/report.json').read_text())
    if observation['frame_s']!=move['after_frame_s']:raise RuntimeError('Probe observation differs from settled move frame')
    report['motion_commanded']=True
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
