"""Read-only operator-photo pose transfer with fresh cap registration, 2026-10-17.

The operator explicitly requested the pictured near-grasp with only tool roll
changed. Reuse its measured flange pose only when the same camera/intrinsics,
stationary background, and visible cap template agree within three pixels.
This bounded same-scene exception is not a portable coordinate replay. Fresh
public-API IK and articulated collision checks remain required. No motion.
"""
import argparse
import json
from pathlib import Path
import sys
import cv2
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--photo',type=Path,required=True)
    p.add_argument('--current',type=Path,required=True)
    p.add_argument('--cap-box-upright',type=int,nargs=4,required=True)
    p.add_argument('--background-box-upright',type=int,nargs=4,required=True)
    p.add_argument('--lift-m',type=float,required=True)
    p.add_argument('--reviewed-cap-correspondence',type=Path,
                   help='Explicit visual review of same cap/body when shading changes correlation')
    p.add_argument('--arm',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    old=json.loads((a.photo/'report.json').read_text());now=json.loads((a.current/'report.json').read_text())
    first=np.load(a.photo/'frame.npz');second=np.load(a.current/'frame.npz')
    h,w=first['rgb'].shape[:2]
    corners=np.array([[0,0],[w-1,0],[0,h-1],[w-1,h-1]],float)
    f0=np.array(first['intrinsics']);f1=np.array(second['intrinsics'])
    intrinsic_shift=float(np.max(np.linalg.norm((corners-f0[2:])*f1[:2]/f0[:2]+f1[2:]-corners,axis=1)))
    (a.output/'camera_comparison.json').write_text(json.dumps(dict(maximum_corner_ray_shift_px=intrinsic_shift,
        policy='Same camera/resolution and under 0.5px intrinsic ray shift, plus independent object/background correspondence. No calibration change.'),indent=2)+'\n')
    if old['camera']!=now['camera'] or first['rgb'].shape!=second['rgb'].shape or intrinsic_shift>.5:
        raise RuntimeError('Camera or intrinsics changed')
    im0=cv2.imread(str(a.photo/'upright.png'));im1=cv2.imread(str(a.current/'upright.png'))
    if im0.shape!=im1.shape:raise RuntimeError('Image geometry changed')
    matches={}
    for name,box in [('cap',a.cap_box_upright),('background',a.background_box_upright)]:
        x0,y0,x1,y1=box;pad=20;sx=max(0,x0-pad);sy=max(0,y0-pad)
        crop=im0[y0:y1,x0:x1];search=im1[sy:min(im1.shape[0],y1+pad),sx:min(im1.shape[1],x1+pad)]
        corr=cv2.matchTemplate(search,crop,cv2.TM_CCOEFF_NORMED)
        _,score,_,xy=cv2.minMaxLoc(corr);shift=np.array(xy)+[sx-x0,sy-y0]
        matches[name]=dict(score=score,shift_px=shift.tolist(),box_upright=box)
        (a.output/'matches.json').write_text(json.dumps(matches,indent=2)+'\n')
        accepted=score>=.9 and np.linalg.norm(shift)<=3
        if name=='cap' and not accepted and a.reviewed_cap_correspondence:
            review=json.loads(a.reviewed_cap_correspondence.read_text())
            if (review['photo']!=str(a.photo) or review['current']!=str(a.current)
                or not review['same_visible_object_and_orientation']):
                raise RuntimeError('Visual review is not for these observations')
            pairs=np.array(review['corresponding_upright_xy'],float)
            if pairs.shape[0]<3 or pairs.shape[1:]!=(2,2):raise RuntimeError('At least three reviewed points required')
            displacements=pairs[:,1]-pairs[:,0]
            accepted=bool(score>=.7 and np.linalg.norm(shift)<=3
                          and np.max(np.linalg.norm(displacements,axis=1))<=3)
            matches[name]['visual_review']=review
            matches[name]['interpretation']='Manual contour review plus bounded template shift; score floor .7 is experimental, not calibrated confidence.'
            (a.output/'matches.json').write_text(json.dumps(matches,indent=2)+'\n')
        if not accepted:raise RuntimeError('Photo correspondence not verified: '+json.dumps(matches))
    arm=Arm(a.arm,token='')
    if np.max(abs(arm.q()-np.array(now['after']['q_rad'])))>.0015:raise RuntimeError('Current pose changed')
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    goal=np.array(old['after']['ee_xyz_m'])+a.lift_m*up
    plan=plan_pose(arm,goal,np.array(old['tool_axis']))
    audit=audit_sweep(arm,plan,now['camera'],False,[],a.output/'sweep') if plan['valid'] else {'ok':False,'reasons':['Invalid numerical plan']}
    report=[dict(candidate_index=0,hover_plan=plan,audit=audit,photo=str(a.photo),current=str(a.current),
                 image_correspondence=matches,lift_m=a.lift_m,hardware_motion=False,
                 limitation='Operator-photo same-scene pose hypothesis; no certified grasp/depth overlap.')]
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(matches=matches,valid=plan['valid'],reasons=plan['reasons'],audit=audit),indent=2))


if __name__=='__main__':main()
