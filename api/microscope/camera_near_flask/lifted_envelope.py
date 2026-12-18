"""Bound a source-clipped payload from a complete post-lift image, 2026-10-18.

Uses the measured source support plane transformed by the reviewed rigid grasp.
Height interval is an explicit hypothesis; lifted silhouette must include every
attached part. No motion, calibration edits, or hidden-part inference by clipping.
"""
import argparse,json,sys,itertools
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source','review','support','output'):p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--raw-box',nargs=4,type=float,required=True)
p.add_argument('--height-bound',type=float,required=True)
p.add_argument('--camera-depth-range',nargs=2,type=float,help='Explicit conservative camera-depth interval hypothesis anchored to reviewed opaque cap/tag depth')
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
for name in ('see/molmo_er_grasp','carry/flask_cycles'):sys.path.insert(0,str(Path(__file__).parents[2]/name))
from hub.motion import Arm
from hub import vision
from validate_pose import _pose
from translate import ray_points
s=json.loads((a.source/'report.json').read_text());r=json.loads((a.review/'report.json').read_text());support=json.loads(a.support.read_text())
arm=Arm(s['after']['arm']);so,sr=_pose(arm,np.array(s['after']['q_rad']));ro,rr=_pose(arm,np.array(r['after']['q_rad']))
data=np.load(a.review/'frame.npz');T=np.array(support['calibration']['T_robot_camera']);cr=T[:3,:3];co=T[:3,3]
basis=vision.to_robot(s['camera'],np.vstack([np.zeros(3),np.eye(3)]))
if not np.allclose(basis[0],co,atol=1e-6) or not np.allclose((basis[1:]-basis[0]).T,cr,atol=1e-6):raise RuntimeError('Calibration changed')
n=cr@np.array(support['camera_normal_from_registered_vertical']);off=-support['pooled_offset_median_m']-n@co
relative=rr@sr.T;current_n=relative@n;current_off=off+n@so-current_n@ro
world=ray_points(a.raw_box,data['rgb'].shape[1::-1],data['intrinsics'],cr,co,current_n,current_off,a.height_bound)
local=(world-ro)@rr
depth_report=None
if a.camera_depth_range:
    from payload_visual_hull import intersect_payload
    low,high=a.camera_depth_range
    if not 0<low<high:raise ValueError('Positive ordered camera depth bound required')
    row=(cr.T@rr)[2];translation=(cr.T@(ro-co))[2]
    local,depth_report=intersect_payload(local,np.array([np.r_[row,translation-high],np.r_[-row,low-translation]]))
result=dict(source_observation=str(a.source),review_observation=str(a.review),vertices_flange_local_m=local.tolist(),
 source_support=str(a.support),raw_box=a.raw_box,height_bound_m=a.height_bound,
 evidence='Whole flask, pink cap and attached white tag card visible after verified lift; rigid attachment from supported source is reviewed hypothesis.',
 current_world_vertices_m=(local@rr.T+ro).tolist(),source_plane_normal=n.tolist(),source_plane_offset=off,
 camera_depth_range_hypothesis_m=a.camera_depth_range,depth_intersection=depth_report)
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
