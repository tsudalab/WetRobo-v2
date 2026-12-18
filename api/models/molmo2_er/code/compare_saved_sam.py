"""Compare exact saved SAM masks and raw RGB without re-segmentation, 2026-10-12.

Reports IoU, asymmetric overlap, boundary distances, centroid and source hashes.
Preserves original masks/scores and renders raw and overlay crops. No inference,
capture, motion, acceptance override or confidence-threshold change occurs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import binary_erosion,distance_transform_edt


def compare(old,new):
    old,new=np.asarray(old,bool),np.asarray(new,bool)
    if old.shape!=new.shape or not old.any() or not new.any():raise ValueError('Need nonempty masks with identical shapes')
    intersection=int((old&new).sum());union=int((old|new).sum())
    def centre(mask):y,x=np.nonzero(mask);return np.array([x.mean(),y.mean()])
    a,b=centre(old),centre(new);delta=b-a
    oldedge=old&~binary_erosion(old);newedge=new&~binary_erosion(new)
    distances=np.r_[distance_transform_edt(~oldedge)[newedge],distance_transform_edt(~newedge)[oldedge]]
    return {'old_area_pixels':int(old.sum()),'new_area_pixels':int(new.sum()),'intersection_pixels':intersection,
        'union_pixels':union,'iou':intersection/union,'old_mask_retained_fraction':intersection/int(old.sum()),
        'new_mask_inside_old_fraction':intersection/int(new.sum()),'old_centroid_raw':a.tolist(),'new_centroid_raw':b.tolist(),
        'centroid_delta_raw_px':delta.tolist(),'centroid_distance_px':float(np.linalg.norm(delta)),
        'symmetric_boundary_distance_mean_px':float(distances.mean()),'symmetric_boundary_distance_p95_px':float(np.percentile(distances,95)),
        'symmetric_boundary_distance_max_px':float(distances.max())}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--old-image',type=Path,required=True);p.add_argument('--old-mask',type=Path,required=True)
    p.add_argument('--new-arrays',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--rotation-cw',type=int,required=True,choices=[0,90,180,270]);p.add_argument('--index',type=int,default=0)
    args=p.parse_args();oldrgb=np.asarray(Image.open(args.old_image).convert('RGB'));old=np.load(args.old_mask)['mask'].astype(bool)
    saved=np.load(args.new_arrays);newrgb=saved['rgb'];masks=saved['masks'];new=np.asarray(masks[args.index],bool)
    if oldrgb.shape!=newrgb.shape or old.shape!=oldrgb.shape[:2]:raise ValueError('Image shape mismatch')
    report={'hardware_actions':False,'capture_actions':False,'segmentation_calls':False,
        'inputs':{str(path.resolve()):hashlib.sha256(path.read_bytes()).hexdigest() for path in [args.old_image,args.old_mask,args.new_arrays]},
        'new_array_keys':list(saved.files),'new_selected_index':args.index,'new_original_scores':np.asarray(saved['scores']).tolist(),
        'rotation_cw':args.rotation_cw,'metrics':compare(old,new),
        'interpretation':'Image-grid agreement only. Similar masks do not establish physical correctness; no acceptance override is performed.'}
    def rotate(im):return im.rotate(-args.rotation_cw,expand=True)
    combined=np.asarray(rotate(Image.fromarray((old|new).astype(np.uint8)*255)))>0;y,x=np.nonzero(combined)
    box=[max(0,int(x.min())-45),max(0,int(y.min())-40),min(combined.shape[1],int(x.max())+46),min(combined.shape[0],int(y.max())+65)]
    scale=4;cw=(box[2]-box[0])*scale;ch=(box[3]-box[1])*scale
    canvas=Image.new('RGB',(cw*2,ch*2+60),'white');draw=ImageDraw.Draw(canvas)
    for col,(rgb,mask,title) in enumerate([(oldrgb,old,'Reviewed saved hover'),(newrgb,new,f"New saved mask score {saved['scores'][args.index]:.6f}")]):
        raw=rotate(Image.fromarray(rgb)).crop(box).resize((cw,ch),Image.Resampling.NEAREST)
        painted=rgb.copy();painted[mask]=(.65*rgb[mask]+.35*np.array([0,255,255])).astype(np.uint8)
        overlay=rotate(Image.fromarray(painted)).crop(box).resize((cw,ch),Image.Resampling.NEAREST)
        canvas.paste(raw,(col*cw,25));canvas.paste(overlay,(col*cw,ch+55));draw.text((col*cw+5,5),title,fill='black')
        draw.text((col*cw+5,ch+35),'Unmodified mask overlay',fill='black')
    args.output.mkdir(parents=True,exist_ok=True);canvas.save(args.output/'comparison.png')
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
