"""Audit a carried volume against a measured support footprint; 2026-10-17.

No actuation. A current complete silhouette may refine a source-ray bound only
when its projection agrees and a no-slip attachment is explicitly reviewed.
Containment is conditional on those measurement/attachment hypotheses; actual
support and post-release retention remain separate requirements.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw

def planar_margins(points, polygon):
    """Signed inward distance to every edge of a convex support polygon."""
    hull=ConvexHull(polygon)
    return -(np.asarray(points)@hull.equations[:,:2].T+hull.equations[:,2])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','payload','support','observation','selection','output'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--uncertainty-m',type=float,required=True,help='Explicit conservative engineering bound, not a measured confidence interval')
    p.add_argument('--offline',action='store_true')
    p.add_argument('--workspace-root',type=Path,default=Path.cwd())
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    root=a.workspace_root/'experiments'
    for folder in ('molmo_er_grasp','flask_cycles'):sys.path.insert(0,str(root/folder))
    from hub import vision,registry,identity
    from hub.motion import Arm
    from validate_pose import _pose
    from payload_visual_hull import silhouette_halfspaces,intersect_payload
    obs=json.loads((a.observation/'report.json').read_text());support=json.loads(a.support.read_text())
    spec=json.loads(a.selection.read_text());frame=np.load(a.observation/'frame.npz');data=np.load(a.payload)
    if Path(spec['observation']).resolve()!=a.observation.resolve():raise ValueError('Selection observation mismatch')
    if hashlib.sha256((a.observation/'raw.png').read_bytes()).hexdigest()!=spec['raw_sha256']:raise ValueError('Selected image changed')
    if obs['rotation_cw_deg']!=90:raise ValueError('Only the reviewed 90 degree camera adapter is supported')
    if not .005<=a.uncertainty_m<=.05:raise ValueError('Explicit 5--50mm uncertainty bound required')
    if a.uncertainty_m<3*support['pooled_offset_mad_m']:raise ValueError('Uncertainty below measured plane spread')
    arm=Arm(obs['after']['arm'],token='');q=np.array(obs['after']['q_rad'])
    live_match=bool(np.max(abs(arm.q()-q))<=.0015 and 0<=time.time()-obs['frame_s']<120)
    if not a.offline and not live_match:raise RuntimeError('Fresh same-pose observation required')
    basis=vision.to_robot(obs['camera'],np.vstack([np.zeros(3),np.eye(3)]))
    camera_origin=basis[0];camera_rotation=(basis[1:]-camera_origin).T
    if not np.allclose(camera_rotation,data['transform'][:3,:3],atol=1e-6,rtol=0) or not np.allclose(camera_origin,data['transform'][:3,3],atol=1e-6,rtol=0):raise RuntimeError('Attachment calibration changed')
    start_origin,start_rotation=_pose(arm,data['q'][0]);origin,rotation=_pose(arm,q)
    local=(data['payload_world'][0]-start_origin)@start_rotation
    world=local@rotation.T+origin
    h,w=frame['rgb'].shape[:2];fx,fy,cx,cy=frame['intrinsics']
    def raw_polygon(key):
        points=np.asarray(spec[key],float)
        if points.ndim!=2 or points.shape[1]!=2 or len(points)<3 or not np.isfinite(points).all() or np.any(points<0) or np.any(points>1):raise ValueError('Finite normalized upright polygon required')
        upright=points*[h-1,w-1]
        return np.c_[upright[:,1],h-1-upright[:,0]]
    def project(points):
        camera=(points-camera_origin)@camera_rotation
        if np.any(camera[:,2]<=0):raise ValueError('Envelope behind camera')
        return np.c_[fx*camera[:,0]/camera[:,2]+cx,fy*camera[:,1]/camera[:,2]+cy]
    object_pixels=raw_polygon('object_polygon_upright_norm')
    support_pixels=raw_polygon('support_polygon_upright_norm')
    projected=project(world);ph=ConvexHull(projected)
    outside=float(np.max(object_pixels@ph.equations[:,:2].T+ph.equations[:,2]))
    projection_ok=bool(outside<=3 and spec.get('complete_object_including_hidden_parts') is True and spec.get('rigid_attachment_reviewed') is True)
    refinement=None
    if projection_ok:
        cone=silhouette_halfspaces(object_pixels,frame['intrinsics'],camera_rotation,camera_origin,rotation,origin)
        local,refinement=intersect_payload(local,cone);world=local@rotation.T+origin
    normal_camera=np.array(support['camera_normal_from_registered_vertical'])
    rays=np.c_[(support_pixels[:,0]-cx)/fx,(support_pixels[:,1]-cy)/fy,np.ones(len(support_pixels))]
    surface_camera=rays*(support['pooled_offset_median_m']/(rays@normal_camera))[:,None]
    surface=surface_camera@camera_rotation.T+camera_origin
    normal=camera_rotation@normal_camera;normal/=np.linalg.norm(normal)
    offset=-support['pooled_offset_median_m']-normal@camera_origin
    tangent=np.array([1.,0.,0.]);tangent-=normal*(tangent@normal);tangent/=np.linalg.norm(tangent)
    plane_basis=np.c_[tangent,np.cross(normal,tangent)]
    margins=planar_margins(world@plane_basis,surface@plane_basis)
    minimum_margin=float(margins.min());heights=world@normal+offset
    contained=bool(minimum_margin>=a.uncertainty_m)
    near_plane=bool(-a.uncertainty_m<=float(heights.min())<=a.uncertainty_m)
    result=dict(camera=obs['camera'],frame_s=obs['frame_s'],q_rad=q.tolist(),offline=a.offline,
        release_candidate=bool(not a.offline and live_match and contained and near_plane and projection_ok),
        uncertainty_contained=contained,projection_review_passed=projection_ok,
        maximum_observed_outline_outside_prediction_px=outside,minimum_corner_margin_m=minimum_margin,
        lowest_envelope_plane_gap_m=float(heights.min()),highest_envelope_plane_gap_m=float(heights.max()),
        uncertainty_m=a.uncertainty_m,near_support_plane=near_plane,support_points_robot_m=surface.tolist(),
        carried_vertices_robot_m=world.tolist(),selection=spec,refinement=refinement,
        limitation='Conditional convex volume and rigid attachment; uncertainty is an engineering hypothesis. No contact or placement proof. Fresh visual support review and post-release verification still required.')
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    im=Image.fromarray(frame['rgb']);draw=ImageDraw.Draw(im)
    draw.polygon([tuple(v) for v in support_pixels],outline='yellow',width=2)
    projected=project(world);draw.polygon([tuple(v) for v in projected[ConvexHull(projected).vertices]],outline='cyan',width=2)
    draw.polygon([tuple(v) for v in object_pixels],outline='magenta',width=2)
    upright=im.rotate(-obs['rotation_cw_deg'],expand=True);upright.save(a.output/'overlay.png')
    name='support-envelope-'+str(int(obs['frame_s']*1000))+'.png'
    upright.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
    print(json.dumps({k:v for k,v in result.items() if k not in ('refinement','selection','carried_vertices_robot_m','support_points_robot_m')},indent=2))

if __name__=='__main__':main()
