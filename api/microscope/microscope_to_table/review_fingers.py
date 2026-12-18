"""Display observed open/closed fingers without fitting geometry, 2026-10-17.

Reads a captured native mount measurement. Produces actual upright crop pairs
and changed-pixel evidence; never modifies a transform or commands actuators.

Reuse audit 2026-10-27: find_api's actual-moving-finger-review already names
this renderer and flask_grasp.calibrate_mount_run.record_mount. This is that
method's existing image comparison, not a replacement. main(argv) lets
record_mount compose it by import; capture-pair mode reuses compare_pair.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--record',type=Path);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--hub-root',type=Path);p.add_argument('--camera')
    p.add_argument('--box',nargs=4,type=float,help='Reviewed upright normalized crop')
    p.add_argument('--capture-first',type=Path)
    p.add_argument('--capture-second',type=Path)
    p.add_argument('--regions',type=Path,help='Reviewed raw normalized boxes for capture-pair mode')
    p.add_argument('--threshold',type=float,default=30.)
    p.add_argument('--max-pose-change-rad',type=float,default=.003)
    a=p.parse_args(argv)
    if a.capture_first or a.capture_second:
        if a.record or not (a.capture_first and a.capture_second and a.regions):
            p.error('Capture pair requires both reports and regions, without record')
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration'))
        from compare_capture_pair import compare_pair
        print(json.dumps(compare_pair(a.capture_first,a.capture_second,json.loads(a.regions.read_text()),
            a.output,threshold=a.threshold,max_pose_change_rad=a.max_pose_change_rad),indent=2))
        return
    if not (a.record and a.hub_root and a.camera and a.box):
        p.error('Native-record mode requires record, hub-root, camera and box')
    r=json.loads(a.record.read_text());d=np.load(r['data']);a.output.mkdir(parents=True,exist_ok=False)
    rot=json.loads((a.hub_root/'state/frames'/f'{a.camera}.json').read_text())['display_rotated_cw_deg']
    frames=[np.mean([d[f'rgb_{i}'] for i in range(start,start+4)],axis=0) for start in (0,4,8)]
    noise=abs(frames[0]-frames[2]).sum(2);change=abs(frames[0]-frames[1]).sum(2)>np.maximum(60,3*noise)
    out=frames[0].astype('uint8');out[change]=[255,0,0]
    panels=[]
    for name,array in zip(('Open','Closed','Open again','Changed pixels'),[*frames,out]):
        im=Image.fromarray(array.astype('uint8')).rotate(-rot,expand=True)
        w,h=im.size;box=np.array(a.box)*[w,h,w,h];im=im.crop(tuple(box.astype(int)))
        im=im.resize((im.width*4,im.height*4));ImageDraw.Draw(im).text((5,5),name,fill='yellow');panels.append(im)
    panel=Image.new('RGB',(panels[0].width*2,panels[0].height*2))
    for i,im in enumerate(panels):panel.paste(im,((i%2)*im.width,(i//2)*im.height))
    panel.save(a.output/'fingers.png');panel.save(a.hub_root/'state/analysis/labowner'/f'{a.output.name}-fingers.png')
    print(json.dumps({'changed_pixels_whole_image':int(change.sum()),'record':str(a.record),'calibration_changed':False}))

if __name__=='__main__':main()
