"""Offline payload support/frame diagnosis from saved measurements, 2026-10-13.

No robot access or geometry authorization. Source bounds remain hypotheses.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from translate import ray_points
from payload_visual_hull import silhouette_halfspaces,intersect_payload,bound_catalogue

def diagnose(path,output):
    report=json.loads(path.read_text())
    obs_path=Path(report['payload_assumptions']['source_observation'])
    obs=json.loads(obs_path.read_text()); frame=dict(np.load(obs_path.parent/'frame_1.npz'))
    rotation=np.asarray(obs['camera_to_robot_rotation']);origin=np.asarray(obs['camera_origin_robot_m'])
    normal=rotation@np.asarray(obs['table_camera']['normal']);offset=obs['table_camera']['offset_m']-normal@origin
    # Runtime up as recorded by the target observer, or explicit calibration-table
    # comparison only if this older schema omitted runtime frame facts.
    arrays=dict(np.load(path.parent/'payload-sweep.npz'))
    vertices=arrays['tool_local']; worlds=np.asarray([vertices@r.T+o for r,o in zip(arrays['rotations'],arrays['origins'])])
    assumed=ray_points(report['payload_assumptions']['raw_box'],frame['rgb'].shape[1::-1],frame['intrinsics'],rotation,origin,normal,offset,report['payload_assumptions']['height_bound_m'])
    prior=np.asarray(report['payload_refinement']['prior_vertices_local_m'])
    mapped=prior@arrays['rotations'][0].T+arrays['origins'][0]
    mapping=np.linalg.lstsq(np.c_[assumed,np.ones(len(assumed))],mapped,rcond=None)[0]
    moved_normal=normal@mapping[:3]
    hull=ConvexHull(vertices); local=(arrays['cloud']-arrays['origins'][0])@arrays['rotations'][0]
    interior=np.flatnonzero(np.max(local@hull.equations[:,:3].T+hull.equations[:,3],axis=1)<=0)
    payload=report['payload_sweep']
    result={'report':str(path),'source_observation':str(obs_path),'source_table_normal_robot':normal.tolist(),
        'source_table_offset_robot_m':float(offset),'source_ray_hull_world_dimensions_m':np.ptp(assumed,axis=0).tolist(),
        'source_ray_hull_max_pair_distance_m':float(np.linalg.norm(assumed[:,None]-assumed,axis=2).max()),
        'source_hull_support_heights_m':(assumed@normal+offset).tolist(),
        'mapped_source_support_normal_robot':moved_normal.tolist(),
        'lift_rotation_of_support_plane_deg':float(np.rad2deg(np.arccos(np.clip(normal@moved_normal/(np.linalg.norm(normal)*np.linalg.norm(moved_normal)),-1,1)))),
        'current_payload_support_height_range_m':[float((worlds[0]@normal+offset).min()),float((worlds[0]@normal+offset).max())],
        'swept_payload_support_height_range_m':[float((worlds@normal+offset).min()),float((worlds@normal+offset).max())],
        'minimum_cloud_gap_m':payload['minimum_clearance_m'],'interior_current_cloud_count':len(interior),
        'interior_cloud_robot_points_m':arrays['cloud'][interior].tolist(),
        'interior_cloud_support_heights_m':(arrays['cloud'][interior]@normal+offset).tolist(),
        'prior_local_dimensions_m':np.ptp(prior,axis=0).tolist(),
        'final_local_dimensions_m':np.ptp(vertices,axis=0).tolist(),
        'source_lift_transform_residual_m':float(np.linalg.norm(np.c_[assumed,np.ones(len(assumed))]@mapping-mapped,axis=1).max())}
    world_to_local=np.linalg.lstsq(np.c_[assumed,np.ones(len(assumed))],prior,rcond=None)[0]
    refin=report['payload_refinement'];size=report['payload_size_bound'];h,w=frame['rgb'].shape[:2]
    cone=silhouette_halfspaces(np.asarray(refin['review']['raw_normalized_polygon'])*[w-1,h-1],
        frame['intrinsics'],rotation,origin,arrays['rotations'][0],arrays['origins'][0])
    variants=[]
    for height in (.04,.031):
        rays=ray_points(report['payload_assumptions']['raw_box'],(w,h),frame['intrinsics'],rotation,origin,normal,offset,height)
        local_prior=np.c_[rays,np.ones(len(rays))]@world_to_local
        clipped,_=intersect_payload(local_prior,cone)
        clipped,_=bound_catalogue(clipped,size['prior_path'],jaw_local=size['jaw_center_local_m'],
            jaw_tip_span_m=size['runtime_jaw_tip_span_m'],half_aperture_m=size['runtime_half_aperture_m'],geometry_source='Archived measured runtime tool')
        swept=np.asarray([clipped@r.T+o for r,o in zip(arrays['rotations'],arrays['origins'])])
        heights=swept@normal+offset
        variants.append({'height_hypothesis_m':height,'swept_bottom_m':float(heights.min()),
            'start_bottom_m':float(heights[0].min()),'end_bottom_m':float(heights[-1].min()),
            'dimensions_local_m':np.ptp(clipped,axis=0).tolist(),
            'minimum_sample':int(np.argmin(heights.min(axis=1)))})
    result['offline_height_hypothesis_comparison']=variants
    support_heights=worlds@normal+offset
    worst=int(np.argmin(support_heights.min(axis=1)))
    result['worst_sample_decomposition']={'sample':worst,
        'flange_height_change_m':float((arrays['origins'][worst]-arrays['origins'][0])@normal),
        'payload_bottom_change_m':float(support_heights[worst].min()-support_heights[0].min()),
        'site_rotation_change_deg':float(np.rad2deg(np.arccos(np.clip((np.trace(arrays['rotations'][0].T@arrays['rotations'][worst])-1)/2,-1,1)))),
        'q_delta_rad':(arrays['q'][worst]-arrays['q'][0]).tolist()}
    pic=Image.fromarray(frame['rgb']);draw=ImageDraw.Draw(pic);w,h=pic.size
    box=np.asarray(report['payload_assumptions']['raw_box'])*[w-1,h-1,w-1,h-1]
    draw.rectangle(tuple(box),outline='red',width=3)
    output.mkdir(parents=True,exist_ok=True)
    pic.rotate(-90,expand=True).save(output/'source-box-display.jpg')
    (output/'diagnosis.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if 'interior_cloud_' not in k},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();diagnose(a.report,a.output)
