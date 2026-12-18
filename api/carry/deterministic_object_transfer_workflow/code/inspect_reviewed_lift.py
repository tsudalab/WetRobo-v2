"""All original-cloud blockers against saved current full sweep, 2026-10-13.

Read-only diagnostic; includes previously reviewed pixels so one combined review
can bind to the unchanged original archive. No automatic point classification.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial import cKDTree
from PIL import Image, ImageDraw
from reviewed_lift import review_source, sha
from workflow import atomic_json


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    report=json.loads(a.report.read_text())
    source_path=Path(report['source_report'])
    source=json.loads(source_path.read_text()); selected=review_source(source)
    with np.load(selected['arrays_path'],allow_pickle=False) as data:
        original={k:data[k].copy() for k in data.files}
    with np.load(report['sweep']['evidence']['arrays_path'],allow_pickle=False) as data:
        current={k:data[k].copy() for k in data.files}
    cloud=original['cloud']; required=report['sweep']['required_clearance_m']
    nearest=np.full(len(cloud),np.inf)
    for origin,rotation in zip(current['origins'],current['rotations']):
        tree=cKDTree(current['tool_local']@rotation.T+origin)
        nearest=np.minimum(nearest,tree.query(cloud,eps=0)[0])
    near=nearest<required
    cam=(cloud[near]-original['transform'][:3,3])@np.linalg.inv(original['transform'][:3,:3]).T
    intr=current['intrinsics']; uv=cam[:,:2]/cam[:,2,None]*intr[:2]+intr[2:]
    pic=Image.fromarray(original['rgb']);draw=ImageDraw.Draw(pic)
    for index,(x,y) in enumerate(uv):
        draw.ellipse((x-3,y-3,x+3,y+3),outline='red',width=2)
    sys.path.insert(0,str(a.hub_root))
    from hub import registry,identity
    camera=selected['geometry']['camera']
    camera_profile=next(v for v in registry.DEVICES['cameras'].values() if v['name']==camera)
    pic=pic.rotate(-int(camera_profile.get('rotate_cw_deg') or 0),expand=True)
    a.output.mkdir(parents=True,exist_ok=False)
    name='reviewed-lift-all-blockers-'+str(time.time_ns())+'.jpg'
    pic.save(a.output/name,quality=95)
    published=registry.ROOT/'state/analysis'/identity.current_member()/name
    published.write_bytes((a.output/name).read_bytes())
    result={'source_report':str(source_path.resolve()),'source_arrays_sha256':sha(selected['arrays_path']),
        'current_sweep_report':str(a.report.resolve()),'blocking_points':int(near.sum()),
        'raw_uv':uv.tolist(),'clearances_m':nearest[near].tolist(),'required_clearance_m':required,
        'classification':'requires visual review; includes previously reviewed blockers',
        'image':str((a.output/name).resolve()),
        'url':f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'}
    atomic_json(a.output/'blockers.json',result)
    print(json.dumps(result))


if __name__=='__main__':main()
