"""Audit saved cap depth distributions and spatial support without hardware.

Created 2026-10-12. Uses saved negative-prompt SAM masks, raw depth, intrinsics
and selected support plane. Matches Hub nearest-neighbour mask resampling and
depth-pixel-center backprojection. Reports every selected depth return, interior
erosions, reviewed pink/neck/bench patches, and coherent 10-40 mm components.
No camera reads, robot imports, learned masks, colors-based selection or motion.
"""
import argparse
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import label


def backproject(depth, intrinsics, scale):
    """Exact Hub depth pixel-centre convention on a saved full grid."""
    rows,cols=np.indices(depth.shape);fx,fy,cx,cy=intrinsics;sx,sy=scale
    u=(cols+.5)*sx-.5;v=(rows+.5)*sy-.5
    return np.stack([(u-cx)*depth/fx,(v-cy)*depth/fy,depth],axis=-1)


def statistics(region, valid, heights):
    values=heights[region&valid];bands={}
    for lo,hi in [(-np.inf,-.006),(-.006,.006),(.006,.010),(.010,.040),(.040,np.inf)]:
        bands[f'{lo:g}_to_{hi:g}_m']=int(np.count_nonzero((values>=lo)&(values<hi)))
    elevated=region&valid&(heights>=.010)&(heights<=.040)
    components,count=label(elevated,np.ones((3,3)))
    sizes=sorted([int(np.count_nonzero(components==k)) for k in range(1,count+1)],reverse=True)
    return {'region_depth_pixels':int(region.sum()),'valid_depth_pixels':len(values),
        'height_percentiles_m':None if not len(values) else dict(zip(['min','p05','p25','median','p75','p95','max'],np.percentile(values,[0,5,25,50,75,95,100]).tolist())),
        'band_counts':bands,'connected_10_to_40mm_component_sizes_8_connected':sizes}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--pink-point',nargs=2,type=float,required=True)
    p.add_argument('--neck-point',nargs=2,type=float,required=True)
    p.add_argument('--bench-point',nargs=2,type=float,required=True)
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    obs_path=args.run_dir/'observation.json';obs=json.loads(obs_path.read_text());plane=obs['table_camera']
    n=np.asarray(plane['normal']);d=plane['offset_m']
    report={'hardware_actions':False,'capture_actions':False,'mask_source':'saved SAM cap_mask, no new segmentation',
        'observation_sha256':hashlib.sha256(obs_path.read_bytes()).hexdigest(),'selected_support_plane':plane,
        'height_definition':'signed perpendicular distance n*x+d in saved camera frame; normal follows table fitter',
        'selected_raw_fractions':{'pink':args.pink_point,'neck':args.neck_point,'bare_bench':args.bench_point},'frames':[]}
    panels=[]
    for index in range(2):
        path=args.run_dir/f'frame_{index}.npz';saved=np.load(path);rgb=saved['rgb'];depth=saved['depth'];mask=saved['cap_mask'].astype(bool)
        h,w=rgb.shape[:2];dh,dw=depth.shape
        valid=np.isfinite(depth)&(depth>.05)&(depth<5)
        xyz=backproject(depth,saved['intrinsics'],saved['depth_to_rgb_scale'])
        heights=xyz@n+d
        def to_depth(m):return cv2.resize(m.astype(np.uint8),(dw,dh),interpolation=cv2.INTER_NEAREST)>0
        regions={'full_cap':to_depth(mask)}
        for radius in [2,4,6]:regions[f'cap_eroded_{radius}_rgb_pixels']=to_depth(cv2.erode(mask.astype(np.uint8),np.ones((radius*2+1,radius*2+1),np.uint8)))
        regions['cap_eroded_1_depth_pixel']=cv2.erode(regions['full_cap'].astype(np.uint8),np.ones((3,3),np.uint8))>0
        yy,xx=np.indices((h,w));prompt_uv={}
        for name,point,radius in [('pink_center',args.pink_point,5),('neck',args.neck_point,5),('bare_bench',args.bench_point,12)]:
            uv=np.asarray(point)*[w,h];prompt_uv[name]=uv.tolist()
            regions[name]=to_depth((xx-uv[0])**2+(yy-uv[1])**2<=radius**2)
        regions['local_ring_unlabelled']=cv2.dilate(regions['full_cap'].astype(np.uint8),np.ones((11,11),np.uint8)).astype(bool)&~cv2.dilate(regions['full_cap'].astype(np.uint8),np.ones((5,5),np.uint8)).astype(bool)
        region_stats={key:statistics(region,valid,heights) for key,region in regions.items()}
        rows,cols=np.nonzero(regions['full_cap']&valid)
        np.savetxt(args.output/f'frame{index}_cap_pixels.csv',np.c_[rows,cols,depth[rows,cols],xyz[rows,cols],heights[rows,cols]],delimiter=',',
            header='depth_row,depth_col,depth_z_m,camera_x_m,camera_y_m,camera_z_m,support_height_m',comments='')
        np.savez_compressed(args.output/f'frame{index}_audit_arrays.npz',heights_m=heights,valid_depth=valid,**regions)
        report['frames'].append({'index':index,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'rgb_size_wh':[w,h],'depth_size_wh':[dw,dh],'rgb_per_depth_pixel':saved['depth_to_rgb_scale'].tolist(),
            'mask_positive_point':obs['target_observations'][index].get('prompt_uv_raw'),
            'mask_negative_point':obs['target_observations'][index].get('negative_prompt_uv_raw'),
            'regions':region_stats,'prompt_uv_raw':prompt_uv,'frame_unix_s':float(saved['frame_unix_s'])})
        center=np.asarray(args.pink_point)*[w,h];upright=np.array([h-1-center[1],center[0]])
        box=[int(upright[0])-55,int(upright[1])-40,int(upright[0])+70,int(upright[1])+70]
        display=Image.fromarray(rgb).transpose(Image.Transpose.ROTATE_270);draw=ImageDraw.Draw(display)
        for name,uv in prompt_uv.items():
            x,y=h-1-uv[1],uv[0];color={'pink_center':'magenta','neck':'orange','bare_bench':'lime'}[name]
            draw.ellipse((x-3,y-3,x+3,y+3),outline=color,width=1)
            draw.text((x+4,y-8),{'pink_center':'P','neck':'N','bare_bench':'B'}[name],fill=color)
        panels.append((display.crop(box).resize((500,440),Image.Resampling.NEAREST),f'frame {index}: raw RGB, reviewed patches'))
        # Fixed legend: blue below -6 mm, grey -6..6, yellow 6..10, red 10..40, purple >40.
        color=np.zeros((dh,dw,3),np.uint8);color[valid]=[140,140,140]
        color[valid&(heights<-.006)]=[30,80,220];color[valid&(heights>=.006)&(heights<.01)]=[240,210,40]
        color[valid&(heights>=.01)&(heights<=.04)]=[235,50,40];color[valid&(heights>.04)]=[150,0,190]
        image=Image.fromarray(cv2.resize(color,(w,h),interpolation=cv2.INTER_NEAREST)).transpose(Image.Transpose.ROTATE_270)
        contours,_=cv2.findContours(mask.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        draw=ImageDraw.Draw(image)
        for contour in contours:
            points=[(h-1-float(y),float(x)) for x,y in contour[:,0,:]]
            if points:draw.line(points+[points[0]],fill='cyan',width=1)
        panels.append((image.crop(box).resize((500,440),Image.Resampling.NEAREST),f'frame {index}: depth height; cyan=SAM contour'))
    canvas=Image.new('RGB',(1000,980),'white');draw=ImageDraw.Draw(canvas)
    draw.text((10,5),'Native depth cells enlarged. Grey +/-6 mm; yellow 6-10; RED 10-40; purple >40; blue <-6; black invalid.',fill='black')
    for k,(im,title) in enumerate(panels):
        x,y=(k%2)*500,30+(k//2)*470;draw.text((x+5,y+3),title,fill='black');canvas.paste(im,(x,y+25))
    canvas.save(args.output/'comparison.png')
    cap_counts=[f['regions']['full_cap']['band_counts']['0.01_to_0.04_m'] for f in report['frames']]
    report['conclusion']='No 10-40 mm returns inside either saved cap mask; saved depth cannot measure cap height.' if not any(cap_counts) else 'Elevated returns exist; inspect connected support and confounds before interpreting object height.'
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'output':str(args.output/'report.json'),'conclusion':report['conclusion'],
        'cap':[f['regions']['full_cap'] for f in report['frames']],
        'pink':[f['regions']['pink_center'] for f in report['frames']],
        'bench':[f['regions']['bare_bench'] for f in report['frames']]},indent=2))


if __name__=='__main__':main()
