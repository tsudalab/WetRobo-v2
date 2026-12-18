"""Read-only metric audit of tracked housing in archived guarded moves, 2026-10-16.

Uses explicit saved affine tracks and actual RGB-D/encoder pairs. Native Kabsch
fit is diagnostic only; final frame is held out. No installed calibration or
hardware changes. Translation includes unknown housing-centroid offset and
cannot be used for object placement, even when residuals are small.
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
    p.add_argument('--tracks',type=Path,required=True)
    p.add_argument('--housing',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import vision,calibrate
    data=json.loads(a.tracks.read_text());spec=json.loads(a.housing.read_text())
    first=Path(data['baseline']);saved=np.load(first/'frame.npz')
    h,w=saved['rgb'].shape[:2];mask=np.zeros((h,w),np.uint8)
    cv2.fillPoly(mask,[np.rint(np.array(spec['housing_polygon_norm'])*[w-1,h-1]).astype('int32')],255)
    entries=[dict(capture=str(first),matrix=[[1,0,0],[0,1,0]])]+data['rows']
    rows=[]
    for entry in entries:
        folder=Path(entry['capture']);obs=json.loads((folder/'report.json').read_text())
        d=np.load(folder/'frame.npz');rgb=d['rgb'];depth=d['depth'];fx,fy,cx,cy=d['intrinsics']
        frame=vision.Frame(obs['camera'],rgb,depth,fx,fy,cx,cy,w/depth.shape[1],h/depth.shape[0],obs['frame_s'])
        m=cv2.warpAffine(mask,np.array(entry['matrix'],float),(w,h),flags=cv2.INTER_NEAREST)>0
        measured=vision.measure_mask(frame,m)
        rows.append(dict(capture=str(folder),frame_s=frame.unix_s,measurement=measured,
            robot_m=obs['after']['ee_xyz_m'],tool_axis=obs['tool_axis']))
    cam=np.array([r['measurement']['centroid_m'] for r in rows]);robot=np.array([r['robot_m'] for r in rows])
    transform,rms,keep=calibrate.fit(cam[:-1],robot[:-1])
    residuals=np.linalg.norm(cam@transform[:3,:3].T+transform[:3,3]-robot,axis=1)
    current=json.loads((a.hub_root/'state/frames/side.json').read_text())
    profile=json.loads((a.hub_root/'arms/arm1.json').read_text())
    up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    phone=np.array(current['up_in_camera']);phone/=np.linalg.norm(phone)
    result=dict(kind='archived_tracked_housing_metric_diagnostic',motion_commanded=False,
        registration_changed=False,rows=rows,train_rms_m=rms,train_inliers=keep.tolist(),
        all_residuals_m=residuals.tolist(),heldout_error_m=float(residuals[-1]),
        rank=int(np.linalg.matrix_rank(robot[:-1]-robot[0])),
        rotation_vs_gravity_deg=float(np.degrees(np.arccos(np.clip((transform[:3,:3]@phone)@up,-1,1)))),
        candidate_transform_includes_unknown_marker_offset=transform.tolist(),
        limitation='Not a robot-frame registration: centroid offset and metric depth bias remain unverified; historical validation only.')
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))


if __name__=='__main__':main()
