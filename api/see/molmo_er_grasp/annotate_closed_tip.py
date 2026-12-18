"""Compare saved projected tip geometry to manually reviewed image silhouette.

Created 2026-10-12. Reads saved offline-FK diagnostic and a source-bound annotation
file. The visible distal silhouette is not an independently observed opposing
contact pad or jaw center. Uses CAD assets only; no Arm, capture or motion calls.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import cKDTree
from lift_route import project,raw_to_upright,sha


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--diagnostic',type=Path,required=True)
    p.add_argument('--annotation',type=Path,required=True);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    obs=json.loads((args.run_dir/'observation.json').read_text());diag=json.loads(args.diagnostic.read_text())
    ann=json.loads(args.annotation.read_text());record=next(x for x in diag['records'] if x['name']=='close_after')
    image_path=Path(record['source'])
    if ann['source_sha256']!=sha(image_path):raise ValueError('Annotation source hash mismatch')
    rgb=Image.open(image_path).convert('RGB');w,h=rgb.size
    image=rgb.rotate(-obs['display_rotation_cw'],expand=True)
    K=np.load(args.run_dir/'frame_1.npz')['intrinsics'];R=np.asarray(obs['camera_to_robot_rotation']);origin=np.asarray(obs['camera_origin_robot_m'])
    inv=np.linalg.inv(R);geo=diag['archived_target_geometry']['close_after']
    axis=np.asarray(geo['tool_axis_robot']);closing=np.asarray(geo['closing_axis_robot']);transverse=np.cross(closing,axis)
    r6=np.stack([transverse,closing,axis],axis=1);jaw=np.asarray(geo['jaw_robot_m'])
    offset=np.asarray(obs['profile']['tool']['jaw_point_link6_m']);tipoffset=np.asarray(obs['profile']['tool']['jaw_tip_link6_m'])
    flange=jaw-r6@offset;tip=flange+r6@tipoffset
    def pixel(point):return raw_to_upright(project(inv@(point-origin),K),w,h,obs['display_rotation_cw'])
    sys.path.insert(0,str(args.hub_root));from hub import clearance
    _,fingers=clearance.tool_parts(diag['measured_ratio'])
    zmax=float(fingers[:,2].max());distal=fingers[fingers[:,2]>=zmax-1e-6]
    distalpx=np.asarray([pixel(point) for point in distal@r6.T+flange])
    box=np.asarray(diag['crop_box_original_upright_xyxy']);scale=float(diag['resize_scale'])
    marked=np.asarray(ann['visible_distal_edge_enlarged_crop_xy'])/scale+box[:2]
    errors=cKDTree(distalpx).query(marked)[0]
    report={'hardware_actions':False,'capture_actions':False,'annotation_source':str(args.annotation),'annotation_sha256':sha(args.annotation),
        'image_source':str(image_path),'image_sha256':sha(image_path),'FK_jaw_projected_upright_px':pixel(jaw).tolist(),
        'FK_axis_tip_projected_upright_px':pixel(tip).tolist(),'CAD_distal_vertices_bbox_upright_px':[distalpx.min(axis=0).tolist(),distalpx.max(axis=0).tolist()],
        'manually_marked_visible_outer_edge_upright_px':marked.tolist(),
        'manual_annotation_uncertainty_original_px':ann['uncertainty_original_pixels'],
        'manual_edge_to_CAD_distal_vertex_distance_px':errors.tolist(),
        'CAD_distal_model_is_not_measured_contact_pad':True,
        'FK_jaw_height_saved_plane_m':geo['jaw_height_above_saved_table_m'],
        'minimum_CAD_finger_height_saved_plane_m':geo['minimum_finger_height_above_saved_table_m'],
        'interpretation':'Compares only visible distal outline with projected CAD. Broad agreement cannot resolve depth along viewing ray, cap height or hidden opposing-pad contact.'}
    raw=image.crop(box).resize((570,570),Image.Resampling.NEAREST);overlay=raw.copy();d=ImageDraw.Draw(overlay)
    def local(point):return tuple((np.asarray(point)-box[:2])*scale)
    for point in distalpx:
        x,y=local(point);d.ellipse((x-1,y-1,x+1,y+1),fill='lime')
    d.line([local(point) for point in marked],fill='deepskyblue',width=3)
    for name,point,color in [('FK jaw',pixel(jaw),'yellow'),('Axis tip',pixel(tip),'magenta')]:
        x,y=local(point);d.line((x-6,y,x+6,y),fill=color,width=2);d.line((x,y-6,x,y+6),fill=color,width=2);d.text((x+8,y-12),name,fill=color,stroke_width=1,stroke_fill='black')
    canvas=Image.new('RGB',(1140,630),'white');d=ImageDraw.Draw(canvas)
    canvas.paste(raw,(0,30));canvas.paste(overlay,(570,30))
    d.text((5,5),'Original closed image (same crop, x3)',fill='black');d.text((575,5),'Green CAD distal edge; blue manual visible silhouette',fill='black')
    d.text((5,610),'Image silhouette is NOT measured inner contact pads. No cap height or calibration correction is inferred.',fill='black')
    args.output.mkdir(parents=True,exist_ok=True);canvas.save(args.output/'comparison.png');(args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
