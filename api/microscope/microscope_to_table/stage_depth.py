"""Inspect minority stage depth from explicit frozen-image regions, 2026-10-17.

Native whole-scene plane detection missed the microscope stage. This read-only
diagnostic reports every selected pixel, region depth spread and height offset
against runtime vertical. It neither changes calibration nor excludes obstacles.
Regions are fresh observation inputs, never transferable scene coordinates.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--arm',required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import vision,identity,registry
    record=json.loads((a.observation/'report.json').read_text())
    saved=np.load(a.observation/'frame.npz')
    rgb=saved['rgb'];depth=saved['depth'];h,w=rgb.shape[:2];dh,dw=depth.shape
    f=vision.Frame(record['camera'],rgb,depth,*saved['intrinsics'],w/dw,h/dh,record['frame_s'])
    profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
    up=np.array(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    basis=vision.to_robot(f.camera,np.vstack([np.zeros(3),np.eye(3)]))
    normal=(basis[1:]-basis[0])@up
    spec=json.loads(a.selection.read_text());a.output.mkdir(parents=True,exist_ok=False)
    im=Image.fromarray(rgb);draw=ImageDraw.Draw(im);records={};all_points=[]
    for name,box in spec['support_boxes_raw_norm'].items():
        x0,y0,x1,y1=np.array(box)*[w-1,h-1,w-1,h-1]
        rr,cc=np.indices(depth.shape)
        uu=(cc+.5)*f.scale_x-.5;vv=(rr+.5)*f.scale_y-.5
        mask=(uu>=x0)&(uu<=x1)&(vv>=y0)&(vv<=y1)&vision.valid_depth(depth)
        rows,cols=np.nonzero(mask);points=vision.backproject(f,rows,cols)
        if len(points)<3:raise RuntimeError(f'Too few depth samples in {name}')
        offsets=points@normal;all_points.append(points)
        records[name]=dict(count=len(points),depth_quantiles_m=np.quantile(points[:,2],[0,.1,.5,.9,1]).tolist(),
            vertical_offsets_quantiles_m=np.quantile(offsets,[0,.1,.5,.9,1]).tolist(),
            samples=[dict(raw_uv=[float(uu[r,c]),float(vv[r,c])],camera_m=pt.tolist(),vertical_offset_m=float(off))
                     for r,c,pt,off in zip(rows,cols,points,offsets)])
        draw.rectangle([x0,y0,x1,y1],outline='yellow',width=2)
        draw.text((x0,y0),name,fill='yellow')
    points=np.vstack(all_points);offsets=points@normal
    report=dict(frame_s=f.unix_s,observation=str(a.observation),selection=spec,regions=records,
        camera_normal_from_registered_vertical=normal.tolist(),
        calibration=json.loads((a.hub_root/'registry/calibration'/f'{f.camera}.json').read_text()),
        pooled_offset_median_m=float(np.median(offsets)),
        pooled_offset_mad_m=float(np.median(abs(offsets-np.median(offsets)))),
        motion_authorized=False,limitation='Explicit region identity and support-plane uncertainty still require review.')
    if 'body_lower_raw_norm' in spec:
        def ray(uv):
            u,v=np.array(uv)*[w-1,h-1]
            return np.array([(u-f.cx)/f.fx,(v-f.cy)/f.fy,1.])
        offset=float(np.median(offsets))
        lower=ray(spec['body_lower_raw_norm']);lower*=offset/(lower@normal)
        upper_ray=ray(spec['body_upper_raw_norm'])
        scale,height=np.linalg.lstsq(np.column_stack([upper_ray,-normal]),lower,rcond=None)[0]
        if height<=0 or scale<=0:raise RuntimeError('Invalid selected edge correspondence')
        target_ray=ray(spec['body_grasp_raw_norm'])
        target=target_ray*(offset+height*spec['grasp_height_fraction'])/(target_ray@normal)
        report['selections']={'body_front_hypothesis':dict(point_robot_m=vision.to_robot(f.camera,target[None])[0].tolist(),
            point_camera_m=target.tolist(),body_height_m=float(height),edge_residual_m=float(np.linalg.norm(upper_ray*scale-lower-height*normal)),
            status='Support and silhouette hypothesis; far hover only pending visual review')}
    elif 'support_target_raw_norm' in spec:
        # Bare opaque support: no absent object's height is added to the plane.
        uv=np.asarray(spec['support_target_raw_norm'],float)
        if uv.shape!=(2,) or not np.isfinite(uv).all() or np.any(uv<0) or np.any(uv>1):
            raise ValueError('Normalized support target required')
        u,v=uv*[w-1,h-1]
        ray=np.array([(u-f.cx)/f.fx,(v-f.cy)/f.fy,1.])
        target=ray*float(np.median(offsets))/(normal@ray)
        if target[2]<=0:raise RuntimeError('Support intersection behind camera')
        support_target=dict(point_robot_m=vision.to_robot(f.camera,target[None])[0].tolist(),
            point_camera_m=target.tolist(),body_height_m=0.,edge_residual_m=None,
            status='Selected bare support-plane target; footprint and contact require independent review')
        report['selections']={'support_surface':support_target,'body_front_hypothesis':support_target}
    upright=im.rotate(-record['rotation_cw_deg'],expand=True)
    upright.save(a.output/'regions.png')
    # Magnified native evidence, with no synthesized geometry.
    rawbox=np.array(spec['detail_box_raw_norm'])*[w-1,h-1,w-1,h-1]
    detail=im.crop(tuple(rawbox.astype(int))).rotate(-record['rotation_cw_deg'],expand=True)
    detail.resize((detail.width*4,detail.height*4)).save(a.output/'detail.png')
    published=registry.ROOT/'state/analysis'/identity.current_member()
    upright.save(published/f'stage-regions-{int(f.unix_s*1000)}.png')
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('calibration','regions')},indent=2))
    print(json.dumps({k:{n:v for n,v in x.items() if n!='samples'} for k,x in records.items()},indent=2))


if __name__=='__main__':main()
