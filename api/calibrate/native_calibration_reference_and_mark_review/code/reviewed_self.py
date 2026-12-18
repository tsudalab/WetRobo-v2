"""Pose-bound visual robot-self classification for native geometry, 2026-10-16.

An explicitly reviewed image box/point identifies one attached robot part.
Only its SAM mask inside that box is removed from a fresh native obstacle cloud.
Does not change motion guards, margins, kinematics or other obstacle points.
Never reuse the review after the arm/camera moves. Saves every filtered frame.
"""
from contextlib import contextmanager
from functools import wraps
import json
from pathlib import Path
import time
import cv2
import numpy as np
from PIL import Image,ImageDraw


def cloud_mask(cloud,transform,intrinsics,mask):
    """Only measured projected pixels inside the explicit mask are selected."""
    fx,fy,cx,cy=intrinsics;h,w=mask.shape
    cam=(cloud-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
    positive=np.isfinite(cam).all(axis=1)&(cam[:,2]>0)
    uv=np.full((len(cloud),2),-1.,float)
    uv[positive]=np.c_[cam[positive,0]/cam[positive,2]*fx+cx,cam[positive,1]/cam[positive,2]*fy+cy]
    px=np.rint(uv).astype(int);valid=positive&(px[:,0]>=0)&(px[:,0]<w)&(px[:,1]>=0)&(px[:,1]<h)
    removed=np.zeros(len(cloud),bool);removed[valid]=mask[px[valid,1],px[valid,0]]
    return removed,uv


@contextmanager
def reviewed_self(arm,camera,review_path,output):
    from hub import clearance,segment
    if not clearance.path_check_enabled():
        yield
        return
    review=json.loads(review_path.read_text())
    source=Path(review['source_observation'])
    observation=json.loads((source/'report.json').read_text())
    if review['classification']!='visually_confirmed_attached_robot_part':raise ValueError('Explicit self-part review required')
    if observation['camera']!=camera or observation['after']['arm']!=arm.name:raise ValueError('Wrong arm/camera')
    expected=np.array(observation['after']['q_rad'])
    parts=review.get('parts',[review])
    for part in parts:
        box=np.array(part['box_norm'],float);point=np.array(part['point_norm'],float)
        if (box.shape!=(4,) or point.shape!=(2,) or not np.isfinite(np.r_[box,point]).all()
            or np.any(box<0) or np.any(box>1) or np.any(point<box[:2]) or np.any(point>box[2:])
            or np.any(box[2:]<=box[:2])):raise ValueError('Invalid normalized review')
    reference=cv2.cvtColor(np.array(Image.open(source/'raw.png')),cv2.COLOR_RGB2GRAY)
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/empirical-image-calibration/scripts'))
    from self_mask_boundary import reviewed_boundary
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'flask_cycles/visual_lift'))
    from verify_lift import background_check
    # check_path's explicit-table-point adapter calls this shared implementation
    # directly. Wrap it once so both native and articulated checks see the same
    # reviewed classification, preserving its validation and public guards.
    original=clearance._obstacles;receipts=[]
    output.mkdir(parents=True,exist_ok=False)
    @wraps(original)
    def filtered(*args,**kwargs):
        if np.max(np.abs(arm.q()-expected))>.0015:raise RuntimeError('Self-part review belongs to a different pose')
        observed=original(*args,**kwargs);frame=observed['evidence_frame']
        h,w=frame.rgb.shape[:2]
        if frame.camera!=camera or frame.age_s>5:raise RuntimeError('Fresh matching camera required for reviewed self mask')
        bg=background_check(reference,cv2.cvtColor(frame.rgb,cv2.COLOR_RGB2GRAY),np.zeros((h,w),np.uint8))
        if not bg['ok']:raise RuntimeError('Scene changed since robot-self review')
        mask=np.zeros((h,w),bool)
        for part in parts:
            box=np.array(part['box_norm']);point=np.array(part['point_norm'])
            b=np.rint(box*[w-1,h-1,w-1,h-1]).astype(int);p=(point*[w-1,h-1]).tolist()
            found=segment.segment(frame.rgb,points=[p],labels=[1],box=b.tolist(),multimask=False)
            inside=np.zeros((h,w),bool);inside[b[1]:b[3]+1,b[0]:b[2]+1]=True
            mask |= reviewed_boundary(found['masks'][0], inside,
                part.get('edge_padding_px',0), part.get('edge_review',''))
        cloud=observed['points'];transform=observed['evidence_transform']
        removed,uv=cloud_mask(cloud,transform,[frame.fx,frame.fy,frame.cx,frame.cy],mask)
        display=frame.rgb.copy();display[mask]=(display[mask]*.6+np.array([0,255,0])*.4).astype('uint8')
        image=Image.fromarray(display);draw=ImageDraw.Draw(image)
        for x,y in uv[removed]:draw.ellipse([x-2,y-2,x+2,y+2],outline='red')
        name=f'mask-{len(receipts)}.png';image.rotate(-observation['rotation_cw_deg'],expand=True).save(output/name)
        image.rotate(-observation['rotation_cw_deg'],expand=True).save(Path(review['hub_root'])/'state/analysis/labowner'/f'reviewed-self-{output.parent.name}-{len(receipts)}.png')
        receipts.append(dict(frame_s=frame.unix_s,removed=int(removed.sum()),retained=int((~removed).sum()),
                             background=bg,review=str(review_path),overlay=name,created_s=time.time()))
        (output/'receipts.json').write_text(json.dumps(receipts,indent=2)+'\n')
        return {**observed,'points':cloud[~removed],'reviewed_self':receipts[-1]}
    clearance._obstacles=filtered
    try:yield receipts
    finally:clearance._obstacles=original
