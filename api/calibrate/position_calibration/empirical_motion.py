"""Measure an image-motion map from actual tool features, first tried 2026-10-16.

No CAD fitting or calibration registration. Capture uses live feedback; tracking
uses forward/backward optical flow and robust measured image transforms. A local
image Jacobian is only valid near the sampled poses; it cannot certify metric
camera depth or remove the public hub guards. Motion is never commanded here.

Reuse audit 2026-10-28: this is empirical-image-calibration's existing tracker.
The local least-squares step is exposed for reviewed landmark observations;
hub.calibrate registers global transforms and is not replaced or modified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image,ImageDraw

def fit_image_jacobian(robot_deltas, image_deltas):
    """Fit only measured local displacements; return map, rank and residuals."""
    x, y = np.asarray(robot_deltas, float), np.asarray(image_deltas, float)
    coefficients, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
    return dict(jacobian_px_per_m=coefficients.T.tolist(), motion_rank=int(rank),
        excitation_singular_values_m=singular.tolist(),
        residual_px=(x @ coefficients-y).tolist(), registered=False)

def assert_observable_tool_motion(rows):
    """Reject stationary-background fits before they can authorize a probe.

    Checked 2026-10-17: a background fit had rank three and a 0.079 px holdout
    residual, despite under 0.4 px response to centimetres of robot travel.
    Require image response above both the existing 2 px validation scale and
    five times observed tracking/background variation. This is a diagnostic
    threshold, not a physical positioning-accuracy claim.
    """
    signal=max(np.linalg.norm(r['delta_image_px']) for r in rows)
    variation=max(max(r['tracking_p95_px'],r['background']['maximum_camera_shift_px']) for r in rows)
    if signal <= max(2.,5*variation):
        raise RuntimeError('Tool motion is not distinguishable from tracking/background variation; review feature identity')

def save_observation(arm,camera,output,hub_root,f,settling,before,after):
    """Persist the already gated frame; no second capture or settling cycle."""
    if f.age_s>1 or np.max(np.abs(np.array(settling['q_after'])-after['q_rad']))>.0008:
        raise RuntimeError('Fresh stationary evidence required')
    output.mkdir(parents=True,exist_ok=False)
    meta=json.loads((hub_root/'state/frames'/f'{camera}.json').read_text())
    report=dict(before=before,after=after,camera=camera,frame_s=f.unix_s,rotation_cw_deg=meta.get('display_rotated_cw_deg',0),
        tool_axis=arm.tool_axis().tolist(),vertical=arm.profile['frame']['vertical_m'],motion_commanded=False,settling=settling)
    Image.fromarray(f.rgb).save(output/'raw.png')
    upright=Image.fromarray(f.rgb).rotate(-report['rotation_cw_deg'],expand=True)
    upright.save(output/'upright.png')
    public_name=f'empirical-observation-{output.name}-{time.time_ns()}.jpg'
    upright.save(hub_root/'state/analysis/labowner'/public_name)
    report['analysis_image']=public_name
    np.savez_compressed(output/'frame.npz',rgb=f.rgb,depth=f.depth,intrinsics=[f.fx,f.fy,f.cx,f.cy])
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def capture(a):
    from hub.motion import Arm
    from settling import wait_capture
    arm=Arm(a.arm);before=arm.state();f,settling=wait_capture(arm,a.camera);after=arm.state()
    report=save_observation(arm,a.camera,a.output,a.hub_root,f,settling,before,after)
    print(json.dumps(report,indent=2))

def track(a):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/flask_cycles/visual_lift'))
    from verify_lift import background_check
    spec=json.loads(a.selection.read_text())
    folders=[a.baseline]+a.samples
    reports=[json.loads((f/'report.json').read_text()) for f in folders]
    images=[np.array(Image.open(f/'raw.png')) for f in folders]
    gray=[cv2.cvtColor(im,cv2.COLOR_RGB2GRAY) for im in images]
    h,w=gray[0].shape
    box=np.rint(np.array(spec['tool_box_norm'])*[w-1,h-1,w-1,h-1]).astype(int)
    baseline_sha256=hashlib.sha256(images[0].tobytes()).hexdigest()
    fixed=json.loads(a.fixed_fit.read_text()) if a.fixed_fit else None
    if fixed and (Path(fixed['baseline']).resolve()!=a.baseline.resolve() or fixed['selection']!=spec):
        raise RuntimeError('Fixed fit belongs to another observation/anchor')
    if fixed and fixed.get('feature_cache'):
        if fixed['baseline_sha256']!=baseline_sha256:raise RuntimeError('Baseline image changed since fitting')
        cached=np.load(fixed['feature_cache']);mask=cached['mask'];points=cached['points']
    else:
        from hub import segment
        point=(np.array(spec['tool_point_norm'])*[w-1,h-1]).tolist()
        segmented=segment.segment(images[0],points=[point],labels=[1],box=box.tolist(),multimask=False)
        mask=segmented['masks'][0].astype('uint8')*255
        # SAM may extend a prompted box onto stationary adjacent equipment.
        # Features must remain inside the explicitly reviewed tool-only region.
        region=np.zeros_like(mask)
        x0,y0,x1,y1=box
        region[max(0,y0):min(h,y1+1),max(0,x0):min(w,x1+1)]=255
        mask=cv2.bitwise_and(mask,region)
        mask=cv2.erode(mask,np.ones((3,3),'uint8'))
        feature_options=spec.get('feature_options',{'quality_level':.02,'min_distance':5})
        points=cv2.goodFeaturesToTrack(gray[0],maxCorners=160,
            qualityLevel=feature_options['quality_level'],minDistance=feature_options['min_distance'],mask=mask)
    if points is None or len(points)<8:
        raise RuntimeError('Too few actual gripper features')
    anchor=np.array(spec['jaw_pixel_norm'])*[w-1,h-1]
    rows=[];a.output.mkdir(parents=True,exist_ok=False)
    feature_cache=a.output/'features.npz';np.savez_compressed(feature_cache,mask=mask,points=points)
    preview=images[0].copy()
    preview[mask>0]=(preview[mask>0]*.6+np.array([0,255,0])*.4).astype('uint8')
    Image.fromarray(preview).rotate(-reports[0]['rotation_cw_deg'],expand=True).save(a.output/'baseline-mask.png')
    previous_points=points.copy();source_points=points.copy()
    for index in range(1,len(folders)):
        background=background_check(gray[0],gray[index],mask)
        if not background['ok']:
            raise RuntimeError(f'Camera/background changed: {background}')
        start_image=gray[index-1] if a.sequential else gray[0]
        seeds=previous_points if a.sequential else points
        originals=source_points if a.sequential else points
        # An inspected large image displacement can initialize LK; the final
        # measurement still requires the unchanged bidirectional/RANSAC gates.
        seed_delta=spec.get('flow_seed_delta_raw_px_by_sample',{}).get(str(folders[index]))
        if seed_delta is None and fixed is not None:
            # Frozen prediction initializes correspondence only. Independent
            # backward-flow and RANSAC gates still measure the actual motion.
            measured_delta=np.array(reports[index]['after']['ee_xyz_m'])-reports[0]['after']['ee_xyz_m']
            seed_delta=(np.array(fixed['jacobian_px_per_m'])@measured_delta).tolist()
        if seed_delta is not None and a.sequential:
            raise RuntimeError('Reviewed seed displacements are baseline-relative')
        initial=None if seed_delta is None else seeds+np.array(seed_delta,dtype='float32').reshape(1,1,2)
        flags=0 if initial is None else cv2.OPTFLOW_USE_INITIAL_FLOW
        level=4 if initial is None else 1
        window=(25,25) if initial is None else (15,15)
        nxt,ok,_=cv2.calcOpticalFlowPyrLK(start_image,gray[index],seeds,initial,winSize=window,maxLevel=level,flags=flags)
        back,bok,_=cv2.calcOpticalFlowPyrLK(gray[index],start_image,nxt,None if initial is None else seeds.copy(),winSize=window,maxLevel=level,flags=flags)
        error=np.linalg.norm((back-seeds).reshape(-1,2),axis=1)
        good=(ok.ravel()>0)&(bok.ravel()>0)&(error<.8)
        p=originals.reshape(-1,2)[good];q=nxt.reshape(-1,2)[good]
        if len(p)<8:
            raise RuntimeError(f'Only {len(p)} forward/backward tracks: {folders[index]}')
        estimator=cv2.estimateAffine2D if a.affine else cv2.estimateAffinePartial2D
        matrix,inliers=estimator(p,q,method=cv2.RANSAC,ransacReprojThreshold=1.5)
        if matrix is None or inliers.sum()<8:
            raise RuntimeError(f'Actual tool feature motion is not coherent at {folders[index]}: {0 if inliers is None else int(inliers.sum())} inliers / {len(p)} tracks')
        valid=inliers.ravel()>0
        if np.linalg.det(matrix[:,:2])<=0:
            raise RuntimeError('Image feature transform flipped orientation')
        previous_points=q[valid].astype('float32').reshape(-1,1,2)
        source_points=p[valid].astype('float32').reshape(-1,1,2)
        residual=np.linalg.norm(p[valid]@matrix[:,:2].T+matrix[:,2]-q[valid],axis=1)
        target=matrix[:,:2]@anchor+matrix[:,2]
        displacement=np.array(reports[index]['after']['ee_xyz_m'])-reports[0]['after']['ee_xyz_m']
        rows.append(dict(capture=str(folders[index]),delta_robot_m=displacement.tolist(),delta_image_px=(target-anchor).tolist(),
            anchor_px=target.tolist(),matrix=matrix.tolist(),tracks=len(p),inliers=int(valid.sum()),tracking_p95_px=float(np.quantile(residual,.95)),
            scale=float(np.sqrt(np.linalg.det(matrix[:,:2]))),rotation_deg=float(np.degrees(np.arctan2(matrix[1,0],matrix[0,0]))),background=background))
        im=Image.fromarray(images[index]);d=ImageDraw.Draw(im)
        for x,y in q[valid]:d.ellipse([x-2,y-2,x+2,y+2],fill='lime')
        x,y=target;d.ellipse([x-5,y-5,x+5,y+5],outline='red',width=2)
        im=im.rotate(-reports[index]['rotation_cw_deg'],expand=True)
        im.save(a.output/f'tracking-{index}.png')
        im.save(a.hub_root/'state/analysis/labowner'/f'empirical-{a.output.name}-{index}.jpg')
    assert_observable_tool_motion(rows)
    train=rows[:-1] if a.holdout_last else rows
    x=np.array([r['delta_robot_m'] for r in train]);y=np.array([r['delta_image_px'] for r in train])
    jacobian=np.asarray(fit_image_jacobian(x,y)['jacobian_px_per_m'])
    features=np.c_[y,[np.log(r['scale']) for r in train]]
    feature_jacobian=np.linalg.lstsq(x,features,rcond=None)[0].T
    if a.fixed_fit:
        jacobian=np.array(fixed['jacobian_px_per_m'])
        feature_jacobian=np.array(fixed['feature_jacobian_uv_logscale_per_m'])
    singular=np.linalg.svd(x,compute_uv=False)
    for row in rows:
        pred=jacobian@row['delta_robot_m'];row['predicted_image_px']=pred.tolist()
        row['prediction_error_px']=float(np.linalg.norm(pred-row['delta_image_px']))
        feature_pred=feature_jacobian@row['delta_robot_m']
        row['predicted_scale']=float(np.exp(feature_pred[2]))
        row['relative_scale_prediction_error']=float(abs(row['predicted_scale']/row['scale']-1))
    result=dict(baseline=str(a.baseline),baseline_sha256=baseline_sha256,feature_cache=str(feature_cache.resolve()),
        selection=spec,jacobian_px_per_m=jacobian.tolist(),motion_rank=int(np.linalg.matrix_rank(x)),
        feature_jacobian_uv_logscale_per_m=feature_jacobian.tolist(),visual_feature_rank=int(np.linalg.matrix_rank(feature_jacobian)),
        excitation_singular_values_m=singular.tolist(),rows=rows,holdout_last=a.holdout_last,
        tracking_model='affine' if a.affine else 'similarity',sequential_tracking=a.sequential,
        fixed_fit=str(a.fixed_fit) if a.fixed_fit else None,
        limits='Local image-motion and apparent-area-scale map only. Scale mixes perspective and rotation; no absolute depth or global camera calibration claim.',registered=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    sub=p.add_subparsers(dest='command',required=True)
    c=sub.add_parser('capture');c.add_argument('--arm',required=True);c.add_argument('--camera',required=True);c.add_argument('--output',type=Path,required=True)
    t=sub.add_parser('track');t.add_argument('--baseline',type=Path,required=True);t.add_argument('--samples',type=Path,nargs='+',required=True)
    t.add_argument('--selection',type=Path,required=True);t.add_argument('--output',type=Path,required=True);t.add_argument('--holdout-last',action='store_true')
    t.add_argument('--affine',action='store_true');t.add_argument('--sequential',action='store_true')
    t.add_argument('--fixed-fit',type=Path)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root));capture(a) if a.command=='capture' else track(a)

if __name__=='__main__':main()
