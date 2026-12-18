"""Compare positive-only and positive/negative SAM prompts on saved raw images.

Created 2026-10-12 for run06 neck leakage. No capture, Arm, motion, live geometry
or color heuristic. Preview images are exact upright raw crops with prompt marks.
SAM uses only saved RGB; metric comparisons use the saved observation plane and
calibration and are conditional on its height hypothesis. Prompts are reviewed
image measurements, never a reusable position after robot or object motion.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw
from assess_pregrasp import fresh_point_hit


def saved_metric(uv, arrays, obs):
    fx,fy,cx,cy=arrays['intrinsics']
    ray=np.array([(uv[0]-cx)/fx,(uv[1]-cy)/fy,1.])
    rotation=np.asarray(obs['camera_to_robot_rotation'])
    normal=np.asarray(obs['table_camera']['normal'])
    up=np.asarray(obs['profile']['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    offset=obs['table_camera']['offset_m']-obs['height_hypothesis_m']*float(normal @ (rotation.T @ up))
    denominator=float(normal@ray)
    if abs(denominator)<1e-9 or -offset/denominator<=0:raise ValueError('Invalid saved height-plane ray')
    return rotation@(ray*(-offset/denominator))+np.asarray(obs['camera_origin_robot_m'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--positive',nargs=2,type=float,required=True)
    p.add_argument('--negative',nargs=2,type=float,required=True)
    p.add_argument('--preview-only',action='store_true')
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    obs=json.loads((args.run_dir/'observation.json').read_text())
    cw=int(obs['display_rotation_cw'])
    if cw!=90:raise ValueError('This diagnostic currently requires saved 90CW camera display')
    inputs=[];panels=[]
    for index in range(2):
        path=args.run_dir/f'raw_{index}.png';rgb=np.asarray(Image.open(path).convert('RGB'))
        h,w=rgb.shape[:2];positive=np.asarray(args.positive)*[w,h];negative=np.asarray(args.negative)*[w,h]
        center=np.array([h-1-positive[1],positive[0]])
        left=max(0,int(center[0])-65);top=max(0,int(center[1])-65)
        box=[left,top,min(h,left+130),min(w,top+150)]
        upright=Image.fromarray(rgb).transpose(Image.Transpose.ROTATE_270)
        plain=upright.crop(box).resize((390,450),Image.Resampling.NEAREST)
        plain.save(args.output/f'frame{index}_raw_crop.png')
        draw=ImageDraw.Draw(upright)
        for raw,label,color in [(positive,'+','lime'),(negative,'-','red')]:
            x,y=h-1-raw[1],raw[0]
            draw.ellipse((x-2,y-2,x+2,y+2),outline=color,width=1)
            draw.text((x+4,y-7),label,fill=color)
        marked=upright.crop(box).resize((390,450),Image.Resampling.NEAREST)
        marked.save(args.output/f'frame{index}_prompt_crop.png')
        panels.extend([plain,marked])
        inputs.append({'index':index,'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'positive_uv_raw':positive.tolist(),'negative_uv_raw':negative.tolist(),'crop_box_upright':box,'rgb':rgb})
    preview=Image.new('RGB',(780,900),'white')
    for k,panel in enumerate(panels):preview.paste(panel,((k%2)*390,(k//2)*450))
    preview.save(args.output/'preview.png')
    if args.preview_only:
        print(args.output/'preview.png');return
    sys.path.insert(0,str(args.hub_root));from hub import segment
    report={'hardware_actions':False,'capture_actions':False,'source_run':str(args.run_dir),
        'observation_sha256':hashlib.sha256((args.run_dir/'observation.json').read_bytes()).hexdigest(),
        'positive_raw_fractions':args.positive,'negative_raw_fractions':args.negative,
        'metric_basis':'same saved support plane, calibration, height hypothesis; no new 3D measurement',
        'frames':[]}
    overlay_panels=[]
    for item in inputs:
        index=item['index'];rgb=item.pop('rgb');record={**item,'conditions':{}}
        arrays=np.load(args.run_dir/f'frame_{index}.npz')
        for condition,negative in [('positive_only',None),('positive_negative',args.negative)]:
            called=[]
            def recorded_call(*a,**kw):
                result=segment.segment(*a,**kw);called.append(result);return result
            result={}
            try:
                hit=fresh_point_hit(rgb,args.positive,recorded_call,negative)
                result['accepted_by_existing_rules']=True
            except Exception as exc:
                result.update(accepted_by_existing_rules=False,error=f'{type(exc).__name__}: {exc}')
            if called and len(called[0]['masks']):
                raw_result=called[0];mask=np.asarray(raw_result['masks'][0],bool)
                np.savez_compressed(args.output/f'frame{index}_{condition}.npz',mask=mask)
                yy,xx=np.nonzero(mask);uv=np.array([xx.mean(),yy.mean()])
                point=saved_metric(uv,arrays,obs)
                result.update(area_pixels=int(mask.sum()),centroid_uv_raw=uv.tolist(),
                    centroid_upright=[rgb.shape[0]-1-uv[1],uv[0]],robot_m=point.tolist(),
                    selected_score=float(raw_result['scores'][0]),all_scores=[float(x) for x in raw_result['scores']],
                    all_areas=[int(np.asarray(x).sum()) for x in raw_result['masks']],model=raw_result.get('model'))
                painted=rgb.copy();painted[mask]=(.65*rgb[mask]+.35*np.array([0,255,255])).astype(np.uint8)
                im=Image.fromarray(painted).transpose(Image.Transpose.ROTATE_270)
                x,y=result['centroid_upright'];ImageDraw.Draw(im).ellipse((x-2,y-2,x+2,y+2),outline='magenta')
                crop=im.crop(item['crop_box_upright']).resize((390,450),Image.Resampling.NEAREST)
                crop.save(args.output/f'frame{index}_{condition}.png')
                overlay_panels.append((crop,f'frame {index}: {condition}, area={mask.sum()}'))
            record['conditions'][condition]=result
        report['frames'].append(record)
    report['paired_difference_m']={}
    for condition in ('positive_only','positive_negative'):
        a,b=[frame['conditions'][condition] for frame in report['frames']]
        if 'robot_m' in a and 'robot_m' in b:
            report['paired_difference_m'][condition]=float(np.linalg.norm(np.asarray(b['robot_m'])-a['robot_m']))
    canvas=Image.new('RGB',(780,960),'white');draw=ImageDraw.Draw(canvas)
    for k,(panel,label) in enumerate(overlay_panels):
        x,y=(k%2)*390,(k//2)*480;canvas.paste(panel,(x,y+30));draw.text((x+5,y+8),label,fill='black')
    canvas.save(args.output/'comparison.png')
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'report':str(args.output/'report.json'),'paired_difference_m':report['paired_difference_m']}))


if __name__=='__main__':main()
