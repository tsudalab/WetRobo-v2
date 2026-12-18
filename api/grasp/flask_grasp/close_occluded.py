"""Verify an occluded cap grasp from visible body motion and actual jaw pose.

2026-10-10: a tracking stop can leave usable finger overlap before the nominal
Cartesian endpoint. Uses a freshly selected visible body ROI, forward/backward
optical flow, the accepted camera transform, actual jaw pose and known cap size.
Does not resume the stalled descent or bypass arm-load monitoring. No fixed pixel
or recorded robot pose is reused as a future motion target.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, gripperfb, registry, vision
from hub.motion import Arm


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--descent', type=Path, required=True)
    p.add_argument('--roi', type=float, nargs=4, required=True)
    p.add_argument('--execute', action='store_true')
    args = p.parse_args()
    descent = json.loads(args.descent.read_text())
    if descent['target_before'].get('object_name') != 'flask_cap':
        raise RuntimeError('Requires a cap-targeted approach')
    reference = descent.get('cap_before', descent['target_before'])
    source = Path(reference['evidence'][0]['local'])
    before_rgb = np.asarray(Image.open(source).convert('RGB'))
    frame = vision.snapshot('side')
    if frame.age_s > 2 or frame.rgb.shape != before_rgb.shape:
        raise RuntimeError('Fresh matching image required')
    gray0, gray1 = [cv2.cvtColor(im, cv2.COLOR_RGB2GRAY) for im in (before_rgb, frame.rgb)]
    h, w = gray0.shape
    x0,y0,x1,y1 = np.rint(np.array(args.roi)*[w,h,w,h]).astype(int)
    mask = np.zeros_like(gray0); mask[y0:y1,x0:x1] = 255
    points = cv2.goodFeaturesToTrack(gray0, maxCorners=80, qualityLevel=.02, minDistance=3, mask=mask)
    if points is None or len(points) < 6:
        raise RuntimeError('Insufficient exposed body texture')
    moved, status, err = cv2.calcOpticalFlowPyrLK(gray0, gray1, points, None, winSize=(15,15), maxLevel=2)
    returned, back_status, _ = cv2.calcOpticalFlowPyrLK(gray1, gray0, moved, None, winSize=(15,15), maxLevel=2)
    good = (status[:,0] > 0) & (back_status[:,0] > 0) & (np.linalg.norm(returned[:,0]-points[:,0],axis=1) < 1.) & (err[:,0] < 20)
    a,b = points[good,0],moved[good,0]
    delta = b-a
    median = np.median(delta, axis=0)
    keep = np.linalg.norm(delta-median,axis=1) < 1.5
    a,b = a[keep],b[keep]
    print(json.dumps({'initial_features':len(points),'tracked_features':int(good.sum()),'consistent_features':len(a),'spread_pixels':np.ptp(a,axis=0).tolist() if len(a) else [],'median_flow_pixels':median.tolist()}),flush=True)
    if len(a) < 6 or min(np.ptp(a,axis=0)) < 10:
        raise RuntimeError('No distributed, consistent body correspondences')
    table = vision.table_plane(frame)
    normal = np.asarray(table['normal'])
    def rays(uv):
        r = np.c_[(uv[:,0]-frame.cx)/frame.fx,(uv[:,1]-frame.cy)/frame.fy,np.ones(len(uv))]
        cam = r*(-table['offset_m']/(r@normal))[:,None]
        return vision.to_robot('side', cam)
    shifts = rays(b)-rays(a)
    displacement = float(np.linalg.norm(np.median(shifts,axis=0)))
    uncertainty = float(np.max(np.linalg.norm(shifts-np.median(shifts,axis=0),axis=1)))
    arm = Arm('arm1')
    up = np.asarray(arm.profile['frame']['vertical_m'],float); up /= np.linalg.norm(up)
    if np.max(np.abs(arm.q()-descent['after']['q_rad'])) > .003:
        raise RuntimeError('Arm changed since the recorded stop')
    jaw = np.asarray(clearance.jaw_point(arm)['jaw_point_m'])
    tip = np.asarray(clearance.jaw_point(arm)['jaw_tip_m'])
    support = np.asarray(reference['support_m'])
    origin = vision.to_robot('side', np.zeros((1,3)))[0]
    ray = support-origin
    cap_centre = origin+(1+.015/(ray@up))*ray
    corrected_support = cap_centre-.015*up+np.median(shifts,axis=0)
    lateral = jaw-corrected_support; lateral -= up*(lateral@up)
    jaw_height = float((jaw-corrected_support)@up)
    tip_height = float((tip-corrected_support)@up)
    # Product cap diameter 23.1 mm; user-estimated overall height about 30 mm.
    usable_half_gap = (arm.gripper()*.070-.0231)/2-.005
    if np.linalg.norm(lateral)+uncertainty > usable_half_gap or displacement+uncertainty > usable_half_gap or not .012 <= jaw_height <= .036 or .030-tip_height < .006:
        raise RuntimeError(f'Insufficient jaw alignment/overlap: lateral={np.linalg.norm(lateral):.4f}, jaw height={jaw_height:.4f}, tip height={tip_height:.4f}')
    prefix = Path(__file__).with_name(f'occluded-close-{time.time_ns()}')
    picture = Image.fromarray(frame.rgb); draw=ImageDraw.Draw(picture)
    for x,y in b:
        draw.ellipse((x-2,y-2,x+2,y+2),fill='lime')
    picture.save(prefix.with_suffix('.jpg'))
    picture.save(registry.ROOT/'state/analysis/labowner'/prefix.with_suffix('.jpg').name)
    report={'reference':str(source),'frame_unix_s':frame.unix_s,'correspondences':len(a),
        'estimated_displacement_m':displacement,'spread_m':uncertainty,
        'jaw_height_m':jaw_height,'tip_height_m':tip_height,'lateral_error_m':float(np.linalg.norm(lateral)),
        'usable_cap_grasp_half_gap_m':usable_half_gap,'updated_cap_support_m':corrected_support.tolist(),
        'before':arm.state(),'finger_before':gripperfb.read('arm1'),
        'image_url':f'{registry.MONITOR_URL}/analysis/labowner/{prefix.with_suffix(".jpg").name}'}
    guard=None
    try:
        if args.execute:
            if time.time()-frame.unix_s > 5:
                raise RuntimeError('Visual checkpoint expired')
            with arm.tabletop_contact('close') as guard:
                report['grip']=arm.grip(0.)
            report['finger_after']=[gripperfb.read('arm1') for _ in range(5)]
    finally:
        if guard is not None: report['contact_load']=guard.report()
        report['after']=arm.state()
        prefix.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
