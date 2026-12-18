"""Saved-image hover comparison and bounded cap SAM prompt audit, 2026-10-12.

No capture or arm access. Native saved images retain hashes; display rotation
comes from recorded capture metadata. Cap SAM candidates remain separately
labelled; failed confidence stays failed. Sparse body/background optical flow
is advisory and cannot prove transparent-object identity or physical motion.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image,ImageDraw
from probe_saved_cap_flow import probe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--hover-dir',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--prompt',nargs=4,type=float,action='append',help='Positive U V then negative U V, raw fractions; may repeat')
    p.add_argument('--preview-only',action='store_true');args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    obs=json.loads((args.run_dir/'observation.json').read_text());views=json.loads((args.hover_dir/'report.json').read_text())
    side=next(x for x in views['frames'] if x['camera']=='side');cw=side['display_rotated_cw_deg']
    if cw!=90 or obs['display_rotation_cw']!=90:raise ValueError('This comparison requires recorded 90CW side views')
    paths=[args.run_dir/'raw_0.png',args.run_dir/'raw_1.png',args.hover_dir/'side-raw.png']
    images=[np.asarray(Image.open(path).convert('RGB')) for path in paths];h,w=images[0].shape[:2]
    if any(rgb.shape!=images[0].shape for rgb in images):raise ValueError('Different image shapes')
    frames=[np.load(args.run_dir/f'frame_{i}.npz') for i in range(2)]
    centers=[]
    for frame in frames:
        yy,xx=np.nonzero(frame['cap_mask']);centers.append(np.array([xx.mean(),yy.mean()]))
    center=centers[-1];upright=np.array([h-1-center[1],center[0]])
    box=[int(upright[0])-75,int(upright[1])-40,int(upright[0])+45,int(upright[1])+95]
    canvas=Image.new('RGB',(1080,430),'white');draw=ImageDraw.Draw(canvas)
    for i,rgb in enumerate(images):
        im=Image.fromarray(rgb).transpose(Image.Transpose.ROTATE_270).crop(box).resize((360,405),Image.Resampling.NEAREST)
        im.save(args.output/f'raw_crop_{i}.png');canvas.paste(im,(i*360,25));draw.text((i*360+4,5),['source frame0','source frame1','after hover side'][i],fill='black')
    canvas.save(args.output/'preview.png')
    if args.preview_only:print(args.output/'preview.png');return
    report={'hardware_actions':False,'capture_actions':False,'rotation_clockwise_deg':cw,
        'source_images':[{ 'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()} for path in paths],
        'source_cap_centroids_raw':np.asarray(centers).tolist(),'source_pair_centroid_distance_px':float(np.linalg.norm(centers[1]-centers[0])),
        'after_frame_unix_s':side['frame_unix_s'],'roi_upright':box,'sam_candidates':[],'flow':[]}
    # Saved-image ROIs only: body below/left of cap, bench well right of cap.
    for name,roi in [('cap',None),('body',[-60,10,-5,65]),('background_bench',[65,-20,150,75])]:
        if roi is None:mask=frames[-1]['cap_mask'].astype(bool)
        else:
            uprightmask=Image.new('1',(h,w));d=ImageDraw.Draw(uprightmask)
            d.rectangle([upright[0]+roi[0],upright[1]+roi[1],upright[0]+roi[2],upright[1]+roi[3]],fill=1)
            mask=np.asarray(uprightmask.transpose(Image.Transpose.ROTATE_90),bool)
        for tag,old,new in [('stationary_pair',images[0],images[1]),('source_to_hover',images[1],images[2])]:
            measured=probe(old,mask,new)
            if 'median_flow_raw_pixels_xy' in measured:
                dx,dy=measured['median_flow_raw_pixels_xy'];measured['median_flow_upright_pixels_xy']=[-dy,dx]
            report['flow'].append({'region':name,'interval':tag,**measured})
    sys.path.insert(0,str(args.hub_root));from hub import segment
    from assess_pregrasp import fresh_point_hit
    overlay_panels=[]
    for number,prompt in enumerate(args.prompt or []):
        calls=[]
        def call(*a,**kw):
            value=segment.segment(*a,**kw);calls.append(value);return value
        row={'index':number,'positive_raw_fractions':prompt[:2],'negative_raw_fractions':prompt[2:]}
        try:
            hit=fresh_point_hit(images[2],prompt[:2],call,prompt[2:]);row['accepted']=True
        except Exception as exc:row.update(accepted=False,error=f'{type(exc).__name__}: {exc}')
        if calls and len(calls[0]['masks']):
            result=calls[0];mask=np.asarray(result['masks'][0],bool);yy,xx=np.nonzero(mask);centroid=np.array([xx.mean(),yy.mean()])
            row.update(score=float(result['scores'][0]),area_pixels=int(mask.sum()),centroid_raw=centroid.tolist(),
                centroid_upright=[h-1-centroid[1],centroid[0]],delta_from_source_centroid_raw=(centroid-center).tolist(),
                source_to_hover_centroid_distance_px=float(np.linalg.norm(centroid-center)),
                all_scores=[float(s) for s in result['scores']],all_areas=[int(np.asarray(m).sum()) for m in result['masks']])
            np.savez_compressed(args.output/f'candidate{number}.npz',mask=mask)
            rgb=images[2].copy();rgb[mask]=(.65*rgb[mask]+.35*np.array([0,255,255])).astype(np.uint8)
            im=Image.fromarray(rgb).transpose(Image.Transpose.ROTATE_270);d=ImageDraw.Draw(im)
            for point,color in [(prompt[:2],'lime'),(prompt[2:],'red')]:
                u,v=np.asarray(point)*[w,h];x,y=h-1-v,u;d.ellipse((x-1,y-1,x+1,y+1),outline=color)
            crop=im.crop(box).resize((360,405),Image.Resampling.NEAREST);crop.save(args.output/f'candidate{number}.png')
            overlay_panels.append((crop,f"{number}: score={row['score']:.3f}, accepted={row['accepted']}, n={row['area_pixels']}"))
        report['sam_candidates'].append(row)
    if overlay_panels:
        rows=(len(overlay_panels)+2)//3;sheet=Image.new('RGB',(1080,430*rows),'white');d=ImageDraw.Draw(sheet)
        for i,(im,title) in enumerate(overlay_panels):x,y=(i%3)*360,(i//3)*430;sheet.paste(im,(x,y+25));d.text((x+4,y+5),title,fill='black')
        sheet.save(args.output/'sam_comparison.png')
    report['limits']=['No overhead pre-hover frame exists in this run, so overhead alone cannot measure before/after displacement.',
        'SAM centroid changes can reflect visibility/mask changes; optical flow can track table seen through transparent body.',
        'No robot-coordinate conversion, runtime motion guard or correction is produced.']
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'report':str(args.output/'report.json'),'source_pair_px':report['source_pair_centroid_distance_px'],'sam_candidates':report['sam_candidates']},indent=2))


if __name__=='__main__':main()
