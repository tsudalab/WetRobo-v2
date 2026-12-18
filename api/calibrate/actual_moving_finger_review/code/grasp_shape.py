"""Read-only flask silhouette width along actual jaw travel, 2026-10-10.

Uses a newly found object and registered camera rays intersected at a supplied
height. The projected width includes height/parallax uncertainty and is not a
replacement for the product's mechanical dimensions.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
sys.path.insert(0,'/home/user/src/google/wetrobo-hub')
from hub import clearance,objects,vision,segment
from hub.motion import Arm

p=argparse.ArgumentParser(); p.add_argument('--target-name',default='culture_flask'); p.add_argument('--height',type=float,default=.013); p.add_argument('--box',type=float,nargs=4); args=p.parse_args()
arm=Arm('arm1',token=''); frame=vision.snapshot('side'); table=vision.table_plane(frame)
if args.box:
    h,w=frame.rgb.shape[:2]; box=(np.array(args.box)*[w,h,w,h]).tolist()
    result=segment.segment(frame.rgb,box=box)
    if result['scores'][0]<.9: raise RuntimeError('Fresh box segmentation uncertain')
    mask=result['masks'][0]; yy,xx=np.nonzero(mask)
    found=[{'_mask':mask,'box_rgb_xyxy':[int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())],'match':None}]
else:
    found=[h for h in objects.find(args.target_name,frame,table)['found'] if h['accepted']]
if len(found)!=1: raise RuntimeError('Object is ambiguous')
y,x=np.nonzero(found[0]['_mask']); rays=np.c_[(x-frame.cx)/frame.fx,(y-frame.cy)/frame.fy,np.ones(len(x))]
cam=rays*((args.height-table['offset_m'])/(rays@np.array(table['normal'])))[:,None]
points=vision.to_robot('side',cam); r6,_=clearance.link6_pose(arm)
along=points@r6[:,1]; cross=points@r6[:,0]
report={'frame_unix_s':frame.unix_s,'target_name':args.target_name,'height_hypothesis_m':args.height,'width_along_jaw_travel_m':float(np.ptp(along)),
'central_90_percent_width_m':float(np.diff(np.percentile(along,[5,95]))[0]),'cross_width_m':float(np.ptp(cross)),
'open_gap_m':float(arm.gripper()*2*clearance.FINGER_TRAVEL_M),'mask_box':found[0]['box_rgb_xyxy'],'match':found[0]['match']}
out=Path(__file__).with_name(f'grasp-shape-{time.time_ns()}.json');out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
