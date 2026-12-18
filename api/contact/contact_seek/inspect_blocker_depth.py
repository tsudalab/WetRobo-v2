"""Read-only archived blocker/background depth audit, reviewed 2026-10-12.

Projects retained cloud neighbors and intersects measured support/other plane
hypotheses along each blocker ray. A filtered cloud omits pixels, so this can show
depth disagreement but cannot prove which sensor artifact caused it. No exclusions,
geometry edits, robot access, or inferred contact permissions are produced.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blockers',type=Path,required=True)
    parser.add_argument('--radius-px',type=float,default=30)
    args = parser.parse_args()
    blockers = json.loads(args.blockers.read_text())
    source = Path(blockers['source_arrays'])
    meta = json.loads(source.with_suffix('.json').read_text())
    with np.load(source,allow_pickle=False) as bundle:
        cloud = bundle['cloud'].copy()
        transform = bundle['transform'].copy()
    points = (cloud-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
    fx,fy,cx,cy = meta['intrinsics']
    uv = points[:,:2]/points[:,2,None]*[fx,fy]+[cx,cy]
    table = meta['result']['table_contact']['plane']
    planes = [dict(normal=table['normal'],offset_m=table['offset_m'],label='selected_support')]
    planes += [dict(p,label=f'other_measured_plane_{i}') for i,p in enumerate(table.get('other_surfaces',[]))]
    results = []
    for item in blockers['points']:
        index = item['cloud_index']
        pixel = uv[index]
        ray = np.array([(pixel[0]-cx)/fx,(pixel[1]-cy)/fy,1.])
        neighborhood = np.linalg.norm(uv-pixel,axis=1)
        indices = np.flatnonzero((neighborhood<=args.radius_px)&(neighborhood>.01))
        indices = indices[np.argsort(neighborhood[indices])]
        plane_results = []
        for plane in planes:
            normal = np.asarray(plane['normal'])
            denominator = float(normal@ray)
            predicted_z = None if abs(denominator)<1e-9 else float(-plane['offset_m']/denominator)
            plane_results.append({'label':plane['label'],'normal':plane['normal'],'offset_m':plane['offset_m'],
                'signed_blocker_plane_distance_m':float((normal@points[index]+plane['offset_m'])/np.linalg.norm(normal)),
                'predicted_camera_z_on_ray_m':predicted_z,
                'blocker_z_minus_ray_plane_z_m':None if predicted_z is None else float(points[index,2]-predicted_z)})
        results.append({'number':item['number'],'raw_uv':pixel.tolist(),'robot_m':cloud[index].tolist(),
            'camera_xyz_m':points[index].tolist(), 'measured_planes':plane_results,
            'retained_neighbors_within_radius':len(indices),
            'neighbor_camera_z_quantiles_m': None if not len(indices) else np.quantile(points[indices,2],[0,.25,.5,.75,1]).tolist(),
            'nearest_retained_neighbors':[
                {'raw_uv':uv[j].tolist(),'camera_z_m':float(points[j,2]),
                 'pixel_distance':float(neighborhood[j]),'robot_m':cloud[j].tolist()}
                for j in indices[:40]]})
    result = {'source_arrays':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
              'radius_px':args.radius_px,'points':results,
              'limitation':'Already filtered obstacle cloud; absent neighborhood pixels are unknown, not measured free space. Plane membership and mixed-depth cause require visual review.'}
    output = args.blockers.parent/'blocker_depth_audit.json'
    output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'output':str(output),'points':[
        {k:v for k,v in item.items() if k!='nearest_retained_neighbors'} for item in results]},indent=2))


if __name__=='__main__':
    main()
