"""Compare equivalent nearest-pair queries for rigid mesh sweeps, 2026-10-12.

Read-only current camera/state. A static tree on exact local mesh vertices can
query inverse-rotated obstacles instead of querying every rotated mesh vertex.
Measures equality and timings; performs no path decisions or hardware commands.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import clearance
    from hub.motion import Arm
    arm=Arm('arm1',token='');before=arm.state()
    base=clearance.obstacles(arm,'side');cloud=base['points']
    local=np.vstack(clearance.tool_parts(arm.gripper()));r,origin=clearance.link6_pose(arm)
    localtree=cKDTree(local);cloudtree=cKDTree(cloud);rows=[]
    unique=np.unique(local,axis=0)
    for angle in (0.,45.,94.):
        rot=r@Rotation.from_euler('z',angle,degrees=True).as_matrix()
        started=time.perf_counter();world=np.einsum('ij,kj->ki',rot,local)+origin
        forward=cloudtree.query(world)[0];forward_s=time.perf_counter()-started
        started=time.perf_counter();inverse=np.einsum('ij,ki->kj',rot,cloud-origin)
        reverse=localtree.query(inverse)[0];reverse_s=time.perf_counter()-started
        started=time.perf_counter();world_unique=np.einsum('ij,kj->ki',rot,unique)+origin
        seed=cloudtree.query(world_unique[::max(1,len(unique)//64)])[0].min()
        bounded=cloudtree.query(world_unique,distance_upper_bound=seed+1e-9)[0]
        bounded_s=time.perf_counter()-started
        started=time.perf_counter()
        seed2=cloudtree.query(world_unique[::max(1,len(unique)//64)])[0].min()+1e-9
        keep=np.all((cloud>=world_unique.min(axis=0)-seed2)&(cloud<=world_unique.max(axis=0)+seed2),axis=1)
        filtered=cKDTree(cloud[keep]).query(world_unique,distance_upper_bound=seed2)[0]
        filtered_s=time.perf_counter()-started
        rows.append({'angle_deg':angle,'forward_m':float(min(forward)), 'reverse_m':float(min(reverse)),
                     'absolute_difference_m':float(abs(min(forward)-min(reverse))),
                     'forward_s':forward_s,'reverse_s':reverse_s,
                     'deduplicated_bounded_m':float(min(bounded)),
                     'deduplicated_bounded_s':bounded_s,
                     'box_filtered_m':float(min(filtered)), 'box_filtered_s':filtered_s,
                     'box_filtered_cloud_count':int(sum(keep))})
    result={'hardware_motion':False,'before':before,'after':arm.state(),
            'mesh_vertex_count':len(local),'unique_mesh_vertex_count':len(np.unique(local,axis=0)),
            'obstacle_count':len(cloud),'measurements':rows}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
