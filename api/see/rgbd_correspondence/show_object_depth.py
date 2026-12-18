"""Show native depth cells over a frozen RGB object/cap, without robot access.

First reviewed 2026-10-18. Input boxes are reviewed display-image coordinates;
returned medians are pixel depth readings, not certified object-surface depths.
Example: python show_object_depth.py --observation PATH --output PATH --rotation 90
  --crop 680 390 785 465 --cap 694 410 712 424 --body 720 414 751 435
"""
import argparse
import json
from pathlib import Path
from datetime import datetime, timezone
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def render_rgb_detail(*, observation, output, rotation, crop, boxes=None,
                      cap=None, body=None, publish=None):
    """Enlarge saved RGB pixels and named landmarks without requiring depth.

    Added after the failed 2026-12-04 hinged-lid trial. Extends the existing
    saved-detail renderer; boxes describe proposed identities, not measurements.
    Rotation and boxes use the same display coordinates as render_depth_detail.
    """
    observation, output = Path(observation), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with np.load(observation/'frame.npz') as frame:
        rgb = frame['rgb']
    meta = json.loads((observation/'report.json').read_text())
    camera = meta.get('camera', observation.name)
    stamp = datetime.fromtimestamp(meta['frame_s'], timezone.utc).isoformat(timespec='seconds')
    labels = dict(boxes or {})
    for label, box in [('cap', cap), ('body', body)]:
        if box is not None:
            labels.setdefault(label, box)
    scale = 6
    display = Image.fromarray(np.rot90(rgb, -rotation//90))
    cropped = display.crop(tuple(crop))
    # Keep an unannotated enlargement alongside the labelled copy.
    plain = cropped.resize((cropped.width*scale, cropped.height*scale), Image.Resampling.NEAREST)
    plain.save(output/'rgb-crop.png')
    panel = plain.copy()
    draw = ImageDraw.Draw(panel)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 18)
    for label, box in labels.items():
        x0, y0, x1, y1 = box
        xy = ((x0-crop[0])*scale, (y0-crop[1])*scale,
              (x1-crop[0])*scale, (y1-crop[1])*scale)
        draw.rectangle(xy, outline='magenta', width=2)
        draw.text(xy[:2], label, font=font, fill='white', stroke_width=1, stroke_fill='black')
    canvas = Image.new('RGB', (max(panel.width, 750), panel.height+60), 'white')
    ImageDraw.Draw(canvas).text((10, 8), f'{camera}: {stamp}\nSaved RGB; labels are hypotheses', font=font, fill='black')
    canvas.paste(panel, (0, 60))
    name = 'rgb-detail.png'
    canvas.save(output/name)
    result = dict(observation=str(observation), camera=camera, frame_s=meta['frame_s'],
                  rotation_cw_deg=rotation, crop_display_px=list(crop), boxes_display_px=labels,
                  scale=scale, hardware_actions=False, landmark_identity_verified=False,
                  unannotated_image=str(output/'rgb-crop.png'))
    (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    if publish:
        Path(publish).mkdir(parents=True, exist_ok=True)
        (Path(publish)/name).write_bytes((output/name).read_bytes())
    return dict(report=result, image=str(output/name))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--rotation',type=int,choices=[0,90,180,270],required=True)
    for key in ['crop','cap','body']:
        p.add_argument('--'+key,type=float,nargs=4,required=True)
    p.add_argument('--publish',type=Path)
    a=p.parse_args()
    return render_depth_detail(**vars(a))


def render_depth_detail(*, observation, output, rotation, crop, cap, body, publish=None):
    """Render unchanged saved RGB enlarged with depth cells; no robot access."""
    from types import SimpleNamespace
    a=SimpleNamespace(observation=Path(observation), output=Path(output), rotation=rotation,
                      crop=crop, cap=cap, body=body, publish=None if publish is None else Path(publish))
    a.output.mkdir(parents=True,exist_ok=True)
    with np.load(a.observation/'frame.npz') as f:
        rgb,depth=f['rgb'],f['depth']
    meta=json.loads((a.observation/'report.json').read_text())
    h,w=rgb.shape[:2];dh,dw=depth.shape
    sx,sy=w/dw,h/dh
    rr,cc=np.indices(depth.shape)
    u=(cc+.5)*sx-.5;v=(rr+.5)*sy-.5
    if a.rotation==0:x,y=u,v
    elif a.rotation==90:x,y=h-1-v,u
    elif a.rotation==180:x,y=w-1-u,h-1-v
    else:x,y=v,w-1-u
    disp=np.rot90(rgb,-a.rotation//90)
    dimage=cv2.resize(depth,(w,h),interpolation=cv2.INTER_NEAREST)
    dimage=np.rot90(dimage,-a.rotation//90)
    valid=np.isfinite(depth)&(depth>.05)&(depth<5)
    regions={};masks={}
    for label,box in [('cap',a.cap),('body',a.body)]:
        x0,y0,x1,y1=box
        mask=(x>=x0)&(x<=x1)&(y>=y0)&(y<=y1)&valid
        masks[label]=mask
        vals=depth[mask]
        if not vals.size:raise ValueError(f'No valid cells in {label}')
        regions[label]=dict(box_display_px=box,cells=int(vals.size),
            quantiles_mm=np.quantile(vals*1000,[0,.1,.5,.9,1]).tolist(),
            samples=[dict(depth_row=int(r),depth_col=int(c),display_xy=[float(x[r,c]),float(y[r,c])],
                          depth_mm=float(depth[r,c]*1000)) for r,c in zip(*np.nonzero(mask))])
    font_path='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    font=ImageFont.truetype(font_path,18)
    small=ImageFont.truetype(font_path,15)
    large=ImageFont.truetype(font_path,24)
    base=Image.fromarray(disp)
    cropbox=tuple(a.crop)
    cp=base.crop(cropbox)
    scale=6
    size=(cp.width*scale,cp.height*scale)
    rgbpanel=cp.resize(size,Image.Resampling.NEAREST)
    x0,y0,x1,y1=map(int,a.crop)
    patch=dimage[y0:y1,x0:x1]
    lo,hi=np.quantile(patch[np.isfinite(patch)&(patch>.05)],[.02,.98])
    colored=cv2.cvtColor(cv2.applyColorMap(np.uint8(np.clip((dimage-lo)/(hi-lo),0,1)*255),cv2.COLORMAP_TURBO),cv2.COLOR_BGR2RGB)
    blended=Image.fromarray(np.uint8(disp*.25+colored*.75)).crop(cropbox).resize(size,Image.Resampling.NEAREST)
    for panel in [rgbpanel,blended]:
        draw=ImageDraw.Draw(panel)
        for label,box,color in [('cap',a.cap,'magenta'),('body',a.body,'cyan')]:
            bx0,by0,bx1,by1=box
            draw.rectangle(((bx0-x0)*scale,(by0-y0)*scale,(bx1-x0)*scale,(by1-y0)*scale),outline=color,width=3)
    # Enlarged cap plus surrounding cells, preserving the raw samples.
    cx0,cy0,cx1,cy1=a.cap
    zoom=(int(cx0)-10,int(cy0)-10,int(cx1)+10,int(cy1)+10)
    zs=16
    zp=base.crop(zoom).resize(((zoom[2]-zoom[0])*zs,(zoom[3]-zoom[1])*zs),Image.Resampling.NEAREST)
    zd=ImageDraw.Draw(zp)
    near=(x>=zoom[0])&(x<zoom[2])&(y>=zoom[1])&(y<zoom[3])&valid
    for r,c in zip(*np.nonzero(near)):
        px=(x[r,c]-zoom[0])*zs;py=(y[r,c]-zoom[1])*zs
        halfx=(sy if a.rotation in [90,270] else sx)*zs/2
        halfy=(sx if a.rotation in [90,270] else sy)*zs/2
        color='magenta' if masks['cap'][r,c] else '#aaaaaa'
        zd.rectangle((px-halfx,py-halfy,px+halfx,py+halfy),outline=color,width=2)
        text=f'{depth[r,c]*1000:.0f}'
        zd.text((px,py),text,font=small,anchor='mm',fill='white',stroke_width=1,stroke_fill='black')
    width=max(size[0]*2+30,zp.width+630)
    canvas=Image.new('RGB',(width,size[1]+zp.height+150),'#fafafa')
    dr=ImageDraw.Draw(canvas)
    stamp=datetime.fromtimestamp(meta['frame_s'],timezone.utc).isoformat(timespec='seconds')
    dr.text((10,8),f'{meta.get("camera", a.observation.name)}: {stamp} | saved depth/RGB; no robot motion',font=font,fill='black')
    dr.text((10,38),'RGB: magenta = cap; cyan = body sample',font=font,fill='black')
    dr.text((size[0]+25,38),f'Depth overlay: {lo*1000:.0f} (blue) to {hi*1000:.0f} mm (red)',font=font,fill='black')
    canvas.paste(rgbpanel,(10,70));canvas.paste(blended,(size[0]+25,70))
    top=size[1]+110
    canvas.paste(zp,(10,top))
    tx=zp.width+30
    dr.text((tx,top),'Cap native depth cells (mm)',font=large,fill='black')
    lines=['Each grid square = one depth sample.',
        'Magenta squares: centres inside cap box.',
        'Grey squares: neighbouring samples.',
        'Numbers = camera-axis depth, not height.','']
    for label in ['cap','body']:
        reg=regions[label];q=reg['quantiles_mm']
        lines.extend([f'{label.upper()}: {reg["cells"]} cells',
            f'Median {q[2]:.1f} mm',f'10-90%: {q[1]:.1f} - {q[3]:.1f} mm',''])
    lines.extend(['Pixel readings are not verified surface depths.',
                  'Transparent-body readings may be background.',
                  'Cap boundary cells may mix nearby surfaces.'])
    for i,line in enumerate(lines):dr.text((tx,top+42+i*25),line,font=font,fill='black')
    name='flask-cap-depth-cells.png'
    canvas.save(a.output/name)
    result=dict(observation=str(a.observation),frame_s=meta['frame_s'],rotation_cw_deg=a.rotation,
        regions=regions,color_limits_m=[float(lo),float(hi)],hardware_actions=False,
        depth_definition='Camera-axis z, not range along ray or height above table.',
        surface_identity_verified=False,
        limitations=['Archived RGB/depth pairing lacks independent sensor sequence IDs.',
        'Cap ROI may contain boundary/background cells; depth confidence not archived.',
        'Transparent-body depth is not certified as its surface.'])
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    if a.publish:
        a.publish.mkdir(parents=True,exist_ok=True)
        (a.publish/name).write_bytes((a.output/name).read_bytes())
    print(json.dumps({k:v for k,v in result.items() if k!='regions'}))
    print(json.dumps({k:{kk:vv for kk,vv in v.items() if kk!='samples'} for k,v in regions.items()}))
    return dict(report=result, image=str(a.output/name))


if __name__=='__main__':main()
