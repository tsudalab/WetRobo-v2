"""List and display frozen cloud points within an explicitly reviewed image box.

2026-10-13. Read-only diagnostic; no semantic classification or movement.
The caller must inspect the resulting marked image before binding a review.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from reviewed_lift import review_source

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--box',nargs=4,type=float,required=True)
    p.add_argument('--rotation-cw',type=int,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--jaw-center',type=float,nargs=3)
    p.add_argument('--max-jaw-distance',type=float)
    a=p.parse_args();s=json.loads(a.source.read_text());selected=review_source(s)
    d=dict(np.load(selected['arrays_path']));m=json.loads(Path(selected['metadata_path']).read_text())
    intr=d.get('intrinsics',np.asarray(m.get('intrinsics')))
    cam=(d['cloud']-d['transform'][:3,3])@np.linalg.inv(d['transform'][:3,:3]).T
    uv=cam[:,:2]/cam[:,2,None]*intr[:2]+intr[2:]
    x0,y0,x1,y1=a.box;keep=(uv[:,0]>=x0)&(uv[:,0]<=x1)&(uv[:,1]>=y0)&(uv[:,1]<=y1)
    if (a.jaw_center is None) != (a.max_jaw_distance is None):
        raise ValueError('Both measured jaw and explicit distance prior required')
    distance=None
    if a.jaw_center is not None:
        if not np.isfinite(a.jaw_center).all() or not 0<a.max_jaw_distance<=.2:
            raise ValueError('Invalid jaw distance hypothesis')
        distance=np.linalg.norm(d['cloud']-a.jaw_center,axis=1)
        keep &= distance<=a.max_jaw_distance
    pic=Image.fromarray(d['rgb']);draw=ImageDraw.Draw(pic)
    for x,y in uv[keep]:draw.ellipse((x-2,y-2,x+2,y+2),outline='red',width=1)
    a.output.mkdir(parents=True,exist_ok=False)
    pic.rotate(-a.rotation_cw,expand=True).save(a.output/'marked.jpg')
    (a.output/'blockers.json').write_text(json.dumps({'source_report':str(a.source.resolve()),
        'raw_uv':uv[keep].tolist(),'selected_indices':np.flatnonzero(keep).tolist(),
        'region_raw_box':a.box,'jaw_center_m':a.jaw_center,'max_jaw_distance_prior_m':a.max_jaw_distance,
        'jaw_distances_m':None if distance is None else distance[keep].tolist(),
        'meaning':'candidate points only; not an exclusion or classification'},indent=2)+'\n')
    print(json.dumps({'count':int(keep.sum()),'image':str(a.output/'marked.jpg')}))

if __name__=='__main__':main()
