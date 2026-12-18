"""Compare exact query direction on saved sweep data; no hardware, 2026-10-22."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial import cKDTree
spec=importlib.util.spec_from_file_location('baseline_roll',Path(__file__).parent/'baseline/hub/tool_roll.py')
baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)
original=baseline._nearest_surface_pair


def reverse_pair(world,cloud,tree):
    stride=max(1,len(world)//64)
    bound=float(np.min(tree.query(world[::stride])[0]))+1e-9
    keep=np.all((cloud>=world.min(axis=0)-bound)&(cloud<=world.max(axis=0)+bound),axis=1)
    indices=np.flatnonzero(keep)
    if not len(indices):raise ValueError('No conservative obstacle candidate')
    distance,nearest=cKDTree(world).query(cloud[indices],distance_upper_bound=bound)
    obstacle=int(np.argmin(distance));vertex=int(nearest[obstacle])
    value=float(distance[obstacle]);obstacle=int(indices[obstacle])
    if not np.isfinite(value):raise ValueError('No finite exact pair')
    return value,vertex,obstacle


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--samples',type=int,default=32)
    a=p.parse_args();data=np.load(a.input)
    local=np.unique(data['local'],axis=0);cloud=data['cloud'];tree=cKDTree(cloud)
    rows=[]
    for i in np.unique(np.linspace(0,len(data['origins'])-1,a.samples).astype(int)):
        world=local@data['rotations'][i].T+data['origins'][i]
        start=time.monotonic();old=original(world,cloud,tree);old_s=time.monotonic()-start
        start=time.monotonic();new=reverse_pair(world,cloud,tree);new_s=time.monotonic()-start
        error=abs(old[0]-new[0])
        if error>1e-13:raise AssertionError((i,old,new))
        rows.append(dict(pose=int(i),old_s=old_s,new_s=new_s,error_m=error,distance_m=new[0]))
    out=dict(input=str(a.input),vertices=len(local),poses=len(data['origins']),cloud=len(cloud),
        sampled_poses=len(rows),old_s=sum(r['old_s'] for r in rows),new_s=sum(r['new_s'] for r in rows),
        maximum_error_m=max(r['error_m'] for r in rows),rows=rows,hardware_motion=False)
    a.output.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out))

if __name__=='__main__':main()
