"""Track an inspected opaque housing patch for native calibration, 2026-10-16.

Temporary detector adapter only: native fit, refinement and motion guards remain
unchanged. Forward/backward optical flow and background checks bind every patch
to the reviewed baseline. No saved pixels are used without tracking. The mask is
a housing patch, not an independently surveyed jaw point. Native registration
still requires held-out physical validation before manipulation.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image


@contextmanager
def tracked_gripper(spec_path, output):
    from hub import objects, vision, registry, identity
    spec=json.loads(spec_path.read_text())
    source=Path(spec['baseline'])
    observation=json.loads((source/'report.json').read_text())
    rgb=np.array(Image.open(source/'raw.png'))
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY);h,w=gray.shape
    mask=np.zeros((h,w),np.uint8)
    polygon=np.rint(np.array(spec['housing_polygon_norm'])*[w-1,h-1]).astype('int32')
    cv2.fillPoly(mask,[polygon],255)
    points=cv2.goodFeaturesToTrack(gray,maxCorners=160,qualityLevel=.01,minDistance=3,mask=mask)
    if points is None or len(points)<8:raise RuntimeError('Insufficient housing features')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/flask_cycles/visual_lift'))
    from verify_lift import background_check
    output.mkdir(parents=True,exist_ok=False)
    original=objects.find;receipts=[]
    def find(name,frame,*args,**kwargs):
        if name!='gripper':return original(name,frame,*args,**kwargs)
        if frame.camera!=observation['camera'] or frame.age_s>2:raise RuntimeError('Fresh matching camera required')
        current=cv2.cvtColor(frame.rgb,cv2.COLOR_RGB2GRAY)
        bg=background_check(gray,current,mask)
        if not bg['ok']:raise RuntimeError('Camera/background changed')
        nxt,ok,_=cv2.calcOpticalFlowPyrLK(gray,current,points,None,winSize=(25,25),maxLevel=4)
        back,bok,_=cv2.calcOpticalFlowPyrLK(current,gray,nxt,None,winSize=(25,25),maxLevel=4)
        good=(ok.ravel()>0)&(bok.ravel()>0)&(np.linalg.norm((back-points).reshape(-1,2),axis=1)<.8)
        p=points.reshape(-1,2)[good];q=nxt.reshape(-1,2)[good]
        if len(p)<8:raise RuntimeError('Housing tracks lost')
        affine,inliers=cv2.estimateAffine2D(p,q,method=cv2.RANSAC,ransacReprojThreshold=1.5)
        if affine is None or inliers.sum()<8 or np.linalg.det(affine[:,:2])<=0:raise RuntimeError('Housing motion incoherent')
        tracked=cv2.warpAffine(mask,affine,(w,h),flags=cv2.INTER_NEAREST)>0
        measured=vision.measure_mask(frame,tracked)
        if measured.get('valid_fraction',0)<.8:raise RuntimeError('Housing depth missing')
        rows,cols=np.nonzero(vision._mask_to_depth(frame,tracked)&vision.valid_depth(frame.depth))
        depths=frame.depth[rows,cols]
        spread=float(np.quantile(depths,.95)-np.quantile(depths,.05))
        if spread>spec['maximum_depth_spread_m']:raise RuntimeError('Housing depth includes background')
        index=len(receipts);stem=f'tracked-housing-{time.time_ns()}'
        display=frame.rgb.copy();display[tracked]=(display[tracked]*.6+np.array([0,255,0])*.4).astype('uint8')
        im=Image.fromarray(display).rotate(-observation['rotation_cw_deg'],expand=True)
        im.save(output/f'{stem}.jpg')
        published=registry.ROOT/'state/analysis'/identity.current_member();published.mkdir(parents=True,exist_ok=True)
        im.save(published/f'{stem}.jpg')
        receipt=dict(index=index,frame_s=frame.unix_s,affine=affine.tolist(),inliers=int(inliers.sum()),
            depth_spread_m=spread,measurement=measured,background=bg,
            image_url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{stem}.jpg')
        receipts.append(receipt);(output/'report.json').write_text(json.dumps(receipts,indent=2)+'\n')
        # match=1 is the native adapter's passed-tracking flag, not model confidence.
        return dict(found=[dict(match=1.,measurement=measured,_mask=tracked,
            tracking_receipt=receipt,match_semantics='passed explicit patch tracking gates')])
    objects.find=find
    try:yield receipts
    finally:objects.find=original
