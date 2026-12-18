"""Fit full camera pose to a SAM tool silhouette; validate a separate pose.

First tried 2026-10-16. Uses measured arm poses and production mounted-tool CAD.
No motion or registration. Raster optimization and masks are hypotheses until
independent image and depth validation; saves and publishes both overlays.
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
from fit_geometry import prepare,metrics

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--validate',type=Path,required=True)
    p.add_argument('--initial',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--validate-only',action='store_true')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import clearance
    arm=Arm(json.loads((a.fit/'report.json').read_text())['arm'])
    captures=[prepare(f,arm) for f in [a.fit,a.validate]]
    base=np.array(json.loads(a.initial.read_text())['candidate_transform'])
    for c in captures:
        arm.ik.update_configuration(np.array(c['report']['before']['q_rad']))
        pose=arm.ik.forward_kinematics()
        rot=pose.rotation().as_matrix()@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
        rot=rot@Rotation.from_euler('z',c['report']['profile']['tool']['mount_rotation_deg'],degrees=True).as_matrix()
        c['tri']=np.vstack(clearance.tool_parts(c['report']['before']['gripper_ratio'])).reshape(-1,3,3)@rot.T+pose.translation()
        mask=next(g['mask'] for g in c['groups'] if g['name']=='tool')
        c['mask']=cv2.resize(mask.astype('uint8'),None,fx=.5,fy=.5,interpolation=cv2.INTER_NEAREST)
        c['distance']=cv2.distanceTransform(1-c['mask'],cv2.DIST_L2,5)
    def transform(x):
        t=base.copy();t[:3,:3]=Rotation.from_rotvec(x[3:]).as_matrix()@base[:3,:3];t[:3,3]+=x[:3]
        return t
    def render(c,t):
        cam=(c['tri']-t[:3,3])@t[:3,:3]
        fx,fy,cx,cy=c['data']['intrinsics']*.5
        uv=np.stack([cam[...,0]/cam[...,2]*fx+cx,cam[...,1]/cam[...,2]*fy+cy],axis=-1)
        pred=np.zeros_like(c['mask'])
        for polygon in np.rint(uv).astype('int32'):
            cv2.fillConvexPoly(pred,polygon,1)
        return pred
    def evaluate(c,t):
        pred=render(c,t);obs=c['mask'];dist=cv2.distanceTransform(1-pred,cv2.DIST_L2,5)
        distances=np.r_[c['distance'][pred>0],dist[obs>0]]*2
        iou=float((pred&obs).sum()/max(1,(pred|obs).sum()))
        return dict(iou=iou,mean_pixel=float(distances.mean()),p95_pixel=float(np.quantile(distances,.95)))
    def objective(x):
        m=evaluate(captures[0],transform(x))
        return m['mean_pixel']+5*(1-m['iou'])
    if a.validate_only:
        from scipy.optimize import OptimizeResult
        best=OptimizeResult(x=np.zeros(6),success=True,message='Unchanged candidate validation only')
    else:
        best=minimize(objective,np.zeros(6),method='Powell',bounds=[(-.15,.15)]*3+[(-.25,.25)]*3,options={'maxiter':120,'xtol':.0001,'ftol':.0001})
    candidate=transform(best.x)
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(candidate_transform=candidate.tolist(),initial_transform=base.tolist(),fit_capture=str(a.fit),validation_capture=str(a.validate),
        validation_only=a.validate_only,optimizer_success=bool(best.success),optimizer_message=str(best.message),fit=evaluate(captures[0],candidate),validation=evaluate(captures[1],candidate),
        fit_before=evaluate(captures[0],base),validation_before=evaluate(captures[1],base),
        depth_fit=metrics(captures[0],candidate),depth_validation=metrics(captures[1],candidate),registered=False)
    for label,c in zip(['fit','validation'],captures):
        pred=render(c,candidate)
        image=cv2.resize(c['data']['rgb'],(pred.shape[1],pred.shape[0])).copy()
        image[c['mask']>0,0]=255;image[pred>0,1]=255
        im=Image.fromarray(image).rotate(-c['report']['rotate_cw_deg'],expand=True)
        im.save(a.output/f'{label}.png')
        public=a.hub_root/'state/analysis/labowner'/f'position-calibration-{a.output.name}-{label}.jpg'
        im.save(public)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    main()
