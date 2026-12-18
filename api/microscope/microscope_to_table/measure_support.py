"""Audit selected small support-plane depth and silhouette height, 2026-10-16.

Read-only local alternative when hub.table cannot resolve a small microscope
stage. Support points and a matching lower/upper object edge pair are fresh
image selections, not reusable coordinates. Reports all disagreement; neither
the gravity-constrained plane nor selected edge correspondence is certified.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--normal-source',choices=('robot','camera'),default='robot',
        help='Camera gravity diagnoses height without assuming registered robot vertical agrees; never motion authority')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import vision, registry, identity
    frame=vision.snapshot(a.camera)
    if frame.age_s>1:raise RuntimeError('Stale camera')
    a.output.mkdir(parents=True,exist_ok=False)
    spec=json.loads(a.selection.read_text())
    profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
    up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    basis=vision.to_robot(a.camera,np.vstack([np.zeros(3),np.eye(3)]))
    rot=(basis[1:]-basis[0]).T;normal=rot.T@up
    meta=json.loads((a.hub_root/'state/frames'/f'{a.camera}.json').read_text())
    robot_normal=normal.copy()
    phone_up=np.asarray(meta.get('up_in_camera',[]),float)
    if a.normal_source=='camera':
        if phone_up.shape!=(3,) or np.linalg.norm(phone_up)<1e-8:raise RuntimeError('No camera gravity')
        normal=phone_up/np.linalg.norm(phone_up)
    h,w=frame.rgb.shape[:2]
    points=[];records=[];im=Image.fromarray(frame.rgb);draw=ImageDraw.Draw(im)
    for name,uv in spec['support_points'].items():
        u,v=np.array(uv)*[w-1,h-1]
        row,col=vision.rgb_to_depth_index(frame,u,v)
        patch=frame.depth[max(0,row-1):row+2,max(0,col-1):col+2]
        pt=np.array(vision.point_at(frame,u,v,window=0)['point_m'])
        points.append(pt);records.append(dict(name=name,camera_m=pt.tolist(),patch_m=patch.tolist(),normal_offset_m=float(pt@normal)))
        draw.ellipse((u-5,v-5,u+5,v+5),outline='red',width=2);draw.text((u+6,v),name,fill='red')
    offsets=np.array(points)@normal;offset=float(np.median(offsets))
    def ray(uv):
        u,v=np.array(uv)*[w-1,h-1]
        return np.array([(u-frame.cx)/frame.fx,(v-frame.cy)/frame.fy,1.])
    lower=ray(spec['body_lower']);lower*=offset/(lower@normal)
    upper_ray=ray(spec['body_upper'])
    fit=np.linalg.lstsq(np.column_stack([upper_ray,-normal]),lower,rcond=None)[0]
    upper=upper_ray*fit[0]
    target_ray=ray(spec['body_centre'])
    target=target_ray*((offset+float(fit[1])/2)/(target_ray@normal))
    meta=json.loads((a.hub_root/'state/frames'/f'{a.camera}.json').read_text())
    phone_up=np.asarray(meta.get('up_in_camera',[]),float)
    gravity_check=None
    if phone_up.shape==(3,) and np.linalg.norm(phone_up)>0:
        phone_up/=np.linalg.norm(phone_up)
        gravity_check=dict(phone_up_camera=phone_up.tolist(),
            angle_to_transformed_robot_vertical_deg=float(np.degrees(np.arccos(np.clip(robot_normal@phone_up,-1,1)))),
            support_offset_spread_using_phone_up_m=float(np.ptp(np.array(points)@phone_up)))
    rejected=[]
    if fit[1]<=0:rejected.append('nonpositive_height_from_selected_edges')
    if target[2]<=0:rejected.append('candidate_behind_camera')
    report=dict(frame_s=frame.unix_s,created_s=time.time(),selection=spec,points=records,
        normal_source=a.normal_source,
        support_normal_camera=normal.tolist(),support_offset_m=offset,
        selected_support_offset_spread_m=float(np.ptp(offsets)),
        body_height_from_selected_edges_m=float(fit[1]),
        edge_correspondence_residual_m=float(np.linalg.norm(upper-lower-fit[1]*normal)),
        candidate_body_centre_camera_m=target.tolist(),
        body_centre_robot_m=None if rejected else vision.to_robot(a.camera,np.array([target]))[0].tolist(),
        rejected_reasons=rejected,gravity_check=gravity_check,
        status='rejected_geometry' if rejected else 'unverified_support_and_edge_correspondence',motion_authorized=False)
    Image.fromarray(frame.rgb).save(a.output/'raw.png');np.save(a.output/'depth.npy',frame.depth)
    for name in ('body_lower','body_upper','body_centre'):
        u,v=np.array(spec[name])*[w-1,h-1]
        draw.ellipse((u-4,v-4,u+4,v+4),outline='lime',width=2);draw.text((u+6,v),name,fill='lime')
    im=im.rotate(-meta.get('display_rotated_cw_deg',0),expand=True)
    name=f'stage-support-{time.time_ns()}.jpg';im.save(a.output/name)
    im.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
    report['image_url']=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
