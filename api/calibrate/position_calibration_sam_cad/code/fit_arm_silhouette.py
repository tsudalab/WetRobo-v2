"""Candidate camera pose from complete arm silhouettes, checked 2026-10-16.

No motion or registration. Exact production CAD surface samples are rasterized
at half resolution, with a 3x3 closing to fill sampling holes. These numerical
choices and SAM masks are approximations, not measured accuracy. Independent
pose metrics and overlays are mandatory; the fit cannot certify itself.
"""
import argparse
import json
from pathlib import Path
import sys
import cv2
import numpy as np
from PIL import Image
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from fit_geometry import prepare,metrics,overlay

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ['hub-root','fit','validate','initial','output']:
        p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    arm=Arm(json.loads((a.fit/'report.json').read_text())['arm'])
    captures=[prepare(f,arm) for f in [a.fit,a.validate]]
    base=np.array(json.loads(a.initial.read_text())['candidate_transform'])
    for c in captures:
        c['points']=np.vstack([pts for i,pts in c['links'].items() if i>0])
        c['mask']=cv2.resize(c['allmask'].astype('uint8'),None,fx=.5,fy=.5,interpolation=cv2.INTER_NEAREST)
        c['distance']=cv2.distanceTransform(1-c['mask'],cv2.DIST_L2,5)
    def transform(x):
        t=base.copy();t[:3,:3]=Rotation.from_rotvec(x[3:]).as_matrix()@base[:3,:3];t[:3,3]+=x[:3];return t
    def render(c,t):
        cam=(c['points']-t[:3,3])@t[:3,:3]
        fx,fy,cx,cy=c['data']['intrinsics']*.5
        uv=np.rint(np.c_[cam[:,0]/cam[:,2]*fx+cx,cam[:,1]/cam[:,2]*fy+cy]).astype('int32')
        pred=np.zeros_like(c['mask']);h,w=pred.shape
        ok=(uv[:,0]>=0)&(uv[:,0]<w)&(uv[:,1]>=0)&(uv[:,1]<h)&(cam[:,2]>0)
        pred[uv[ok,1],uv[ok,0]]=1
        return cv2.morphologyEx(pred,cv2.MORPH_CLOSE,np.ones((3,3),'uint8'))
    def evaluate(c,t):
        pred=render(c,t);obs=c['mask'];dist=cv2.distanceTransform(1-pred,cv2.DIST_L2,5)
        distances=np.r_[c['distance'][pred>0],dist[obs>0]]*2
        iou=float((pred&obs).sum()/max(1,(pred|obs).sum()))
        return dict(iou=iou,mean_pixel=float(distances.mean()),p95_pixel=float(np.quantile(distances,.95)))
    def objective(x):
        m=evaluate(captures[0],transform(x));return m['mean_pixel']+5*(1-m['iou'])
    history=[]
    a.output.mkdir(parents=True,exist_ok=False)
    def callback(x):
        history.append(dict(x=x.tolist(),objective=objective(x)))
        (a.output/'progress.json').write_text(json.dumps(history)+'\n')
    best=minimize(objective,np.zeros(6),method='Powell',bounds=[(-.15,.15)]*3+[(-.25,.25)]*3,callback=callback,options={'maxiter':100,'xtol':.00005,'ftol':.00005})
    candidate=transform(best.x)
    report=dict(candidate_transform=candidate.tolist(),initial_transform=base.tolist(),fit_capture=str(a.fit),validation_capture=str(a.validate),
        optimizer_success=bool(best.success),optimizer_message=str(best.message),fit=evaluate(captures[0],candidate),validation=evaluate(captures[1],candidate),
        fit_before=evaluate(captures[0],base),validation_before=evaluate(captures[1],base),
        depth_fit=metrics(captures[0],candidate),depth_validation=metrics(captures[1],candidate),registered=False)
    for label,c in zip(['fit','validation'],captures):
        overlay(c,candidate,a.output/f'{label}_cad.png')
        pred=render(c,candidate);image=cv2.resize(c['data']['rgb'],(pred.shape[1],pred.shape[0])).copy()
        image[c['mask']>0,0]=255;image[pred>0,1]=255
        im=Image.fromarray(image).rotate(-c['report']['rotate_cw_deg'],expand=True)
        im.save(a.output/f'{label}.png')
        im.save(a.hub_root/'state/analysis/labowner'/f'position-calibration-{a.output.name}-{label}.jpg')
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))

if __name__=='__main__':
    main()
