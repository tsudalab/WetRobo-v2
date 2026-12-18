"""Clip a hypothetical attached payload by a reviewed current image silhouette.

Created 2026-10-13. Pure geometry and evidence validation; no actuation. Validity
depends on the reviewed polygon containing the whole object, including hidden
parts, and on no slip since the source view. No scene obstacle is excluded.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.optimize import linprog
from scipy.spatial import ConvexHull, HalfspaceIntersection


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def silhouette_halfspaces(polygon_px, intrinsics, camera_rotation, camera_origin,
                          tool_rotation, tool_origin):
    """Return local-tool halfspaces for the convex silhouette cone, z > 0."""
    polygon = np.asarray(polygon_px, dtype=float)
    if polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3 or not np.isfinite(polygon).all():
        raise ValueError('Finite polygon with at least three points required')
    hull2 = ConvexHull(polygon)
    fx, fy, cx, cy = np.asarray(intrinsics, dtype=float)
    if fx <= 0 or fy <= 0:
        raise ValueError('Positive focal lengths required')
    camera_from_local = np.asarray(camera_rotation).T @ np.asarray(tool_rotation)
    camera_translation = np.asarray(camera_rotation).T @ (np.asarray(tool_origin)-np.asarray(camera_origin))
    spaces = []
    for a, b, c in hull2.equations:
        plane = np.array([a*fx, b*fy, a*cx+b*cy+c])
        spaces.append(np.r_[plane @ camera_from_local, plane @ camera_translation])
    spaces.append(np.r_[-camera_from_local[2], -camera_translation[2]+1e-6])
    spaces = np.asarray(spaces)
    spaces /= np.linalg.norm(spaces[:, :3], axis=1)[:, None]
    return spaces


def intersect_payload(vertices, cone_halfspaces):
    """Intersect a bounded prior convex hull with a silhouette cone."""
    vertices = np.asarray(vertices, dtype=float)
    prior = ConvexHull(vertices)
    halfspaces = np.vstack([prior.equations, cone_halfspaces])
    halfspaces /= np.linalg.norm(halfspaces[:, :3], axis=1)[:, None]
    result = linprog([0, 0, 0, -1], A_ub=np.c_[halfspaces[:, :3], np.ones(len(halfspaces))],
                     b_ub=-halfspaces[:, 3], bounds=[(None,None)]*3+[(0,None)], method='highs')
    if not result.success or result.x[3] <= 1e-7:
        raise ValueError('Current silhouette and source payload have no nondegenerate common volume')
    clipped = HalfspaceIntersection(halfspaces, result.x[:3]).intersections
    if not np.isfinite(clipped).all() or np.max(clipped@halfspaces[:, :3].T+halfspaces[:, 3]) > 1e-7:
        raise ValueError('Visual-hull intersection failed numerical containment check')
    hull = ConvexHull(clipped)
    clipped = clipped[hull.vertices]
    return clipped, {'prior_vertices_local_m': vertices.tolist(),
        'refined_vertices_local_m': clipped.tolist(),
        'prior_dimensions_local_m': np.ptp(vertices, axis=0).tolist(),
        'refined_dimensions_local_m': np.ptp(clipped, axis=0).tolist(),
        'prior_volume_m3': float(prior.volume), 'refined_volume_m3': float(hull.volume),
        'interior_ball_radius_m': float(result.x[3]), 'halfspaces_local': halfspaces.tolist()}


def sphere_outer_halfspaces(center, radius, directions=128):
    """Tangent planes circumscribe the entire sphere, never inscribe it."""
    center=np.asarray(center,dtype=float)
    if center.shape!=(3,) or not np.isfinite(center).all() or not np.isfinite(radius) or radius<=0:
        raise ValueError('Finite sphere center and positive radius required')
    i=np.arange(directions,dtype=float)
    z=1-2*(i+.5)/directions
    theta=i*np.pi*(3-np.sqrt(5))
    normals=np.c_[np.sqrt(1-z*z)*np.cos(theta),np.sqrt(1-z*z)*np.sin(theta),z]
    normals=np.vstack([normals,-normals,np.eye(3),-np.eye(3)])
    return np.c_[normals,-normals@center-radius]


def conservative_cloud_gap(points, hull, lower, upper, required_margin):
    """Conservative clearance bound with exact threshold-equivalent broad phase.

    AABB distance is a lower bound on distance to the enclosed convex payload.
    Points already outside the required margin need no face calculation. Every
    other point keeps max(AABB gap, face gap), exactly as the exhaustive policy.
    The reported minimum and closest index are lower-bound diagnostics, not an
    exact Euclidean nearest pair; they can differ from exhaustive diagnostics.
    No cloud point is removed from the clearance decision.
    """
    points=np.asarray(points,dtype=float)
    lower=np.asarray(lower,dtype=float);upper=np.asarray(upper,dtype=float)
    required_margin=float(required_margin)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)==0 or not np.isfinite(points).all():
        raise ValueError('Nonempty finite Nx3 cloud required')
    if lower.shape!=(3,) or upper.shape!=(3,) or not np.isfinite([lower,upper]).all() or np.any(lower>upper):
        raise ValueError('Finite ordered 3D bounds required')
    if not np.isfinite(required_margin) or required_margin<=0:
        raise ValueError('Positive finite required margin required')
    # The broad phase is valid only when its box contains the whole hull.
    hull_vertices=np.asarray(hull.points)[hull.vertices]
    if np.any(lower>hull_vertices.min(axis=0)+1e-12) or np.any(upper<hull_vertices.max(axis=0)-1e-12):
        raise ValueError('Broad-phase AABB must contain the entire payload hull')
    gaps=np.linalg.norm(points-np.clip(points,lower,upper),axis=1)
    candidates=np.flatnonzero(gaps<required_margin)
    if len(candidates):
        equations=np.asarray(hull.equations,dtype=float)
        norm=np.linalg.norm(equations[:,:3],axis=1)
        if np.any(norm<=0) or not np.isfinite(equations).all():
            raise ValueError('Finite nonzero hull plane normals required')
        face_gap=np.max((points[candidates]@equations[:,:3].T+equations[:,3])/norm,axis=1)
        gaps[candidates]=np.maximum(gaps[candidates],np.maximum(face_gap,0))
    index=int(np.argmin(gaps))
    return {'minimum_lower_bound_m':float(gaps[index]),'closest_index':index,
        'passes_required_margin':bool(gaps[index]>=required_margin),
        'required_margin_m':required_margin,'cloud_point_count':len(points),
        'aabb_candidate_count':len(candidates),
        'closest_face_evaluated':bool(np.any(candidates==index)),
        'distance_kind':'conservative lower bound; not exact Euclidean nearest pair',
        'cloud_points_excluded':0}


def bound_catalogue(vertices, prior_path, *, jaw_local, jaw_tip_span_m,
                    half_aperture_m, geometry_source):
    """Bound distance from reviewed pad contact using catalog data, not metrology."""
    prior_path=Path(prior_path)
    prior=json.loads(prior_path.read_text())
    dimensions=np.asarray(prior['dimensions_m'],dtype=float)
    tolerance=float(prior['extra_tolerance_m'])
    if dimensions.shape!=(3,) or not np.isfinite(dimensions).all() or np.any(dimensions<=0):
        raise ValueError('Three finite positive catalogue dimensions required')
    if not np.isfinite(tolerance) or tolerance<0:
        raise ValueError('Finite nonnegative explicitly hypothesized tolerance required')
    for key in ('source_url','dimension_status','tolerance_status','reviewed_by','reason'):
        if not isinstance(prior.get(key),str) or not prior[key].strip():
            raise ValueError(f'Catalogue bound requires attributed {key}')
    if prior.get('contact_reviewed') is not True:
        raise ValueError('Catalogue bound requires reviewed contact between finger pads')
    if not np.isfinite([jaw_tip_span_m,half_aperture_m]).all() or min(jaw_tip_span_m,half_aperture_m)<0:
        raise ValueError('Runtime pad span and half aperture must be finite nonnegative')
    contact_offset=float(np.hypot(jaw_tip_span_m,half_aperture_m))
    diagonal=float(np.linalg.norm(dimensions))
    radius=diagonal+contact_offset+tolerance
    spaces=sphere_outer_halfspaces(jaw_local,radius)
    clipped,report=intersect_payload(vertices,spaces)
    report.update(kind='catalogue_contact_radius_outer_bound',prior=prior,
        prior_path=str(prior_path.resolve()),prior_sha256=sha(prior_path),
        jaw_center_local_m=np.asarray(jaw_local).tolist(),catalogue_diagonal_m=diagonal,
        runtime_jaw_tip_span_m=float(jaw_tip_span_m),runtime_half_aperture_m=float(half_aperture_m),
        contact_offset_bound_m=contact_offset,extra_tolerance_hypothesis_m=tolerance,
        radius_m=radius,runtime_geometry_source=geometry_source,
        construction='Intersection with tangent-plane circumscribed sphere; not inscribed vertex sphere',
        scene_obstacles_excluded=0,
        limitations=['Catalogue dimensions are reference values, not measurements or guarantees.',
            'Requires current reviewed contact within pad span/aperture and no slip.',
            'Explicit extra tolerance is an engineering hypothesis.',
            'Source support and image bounds remain; obstacle margins are unchanged.'])
    return clipped,report


def refine_reviewed(vertices, review_path, *, camera, arm_name, q, gripper_ratio,
                    camera_rotation, camera_origin, tool_rotation, tool_origin,
                    source_intrinsics, source_size, live_intrinsics, live_size,
                    now, calibration_path):
    """Validate exact fresh image/pose/calibration, then intersect in local frame."""
    review_path = Path(review_path)
    review = json.loads(review_path.read_text())
    observer_path = Path(review['observer_json'])
    if not observer_path.is_absolute():
        observer_path = review_path.parent / observer_path
    if sha(observer_path) != review['observer_sha256']:
        raise ValueError('Current silhouette observer hash mismatch')
    observer = json.loads(observer_path.read_text())
    if review.get('camera') != camera or observer.get('physical_arm') != arm_name:
        raise ValueError('Current silhouette camera/arm mismatch')
    if observer.get('stop_requested') or not observer.get('capture',{}).get('stationary'):
        raise ValueError('Current silhouette observation is stopped or not stationary')
    calibration = observer['calibration']
    if calibration.get('status') != 'registered' or calibration.get('camera') != camera:
        raise ValueError('Current silhouette camera calibration not registered')
    from workflow import digest
    if calibration.get('id') != digest(json.loads(Path(calibration_path).read_text())):
        raise ValueError('Calibration changed since current silhouette capture')
    for field in ('reviewed_by', 'reason'):
        if not isinstance(review.get(field), str) or not review[field].strip():
            raise ValueError(f'Attributed silhouette review requires {field}')
    for field in ('complete_object_enclosed','occluded_parts_enclosed','rigid_no_slip_reviewed'):
        if review.get(field) is not True:
            raise ValueError(f'Silhouette review must explicitly confirm {field}')
    frame = next(f for f in observer['frames'] if f['camera'] == camera and f['frame_id'] == review['frame_id'])
    if not frame.get('usable') or not 0 <= now-float(frame['captured_at_s']) <= 120:
        raise ValueError('Current silhouette image unusable or older than 120 seconds')
    raw_path = Path(frame['raw_path'])
    if sha(raw_path) != frame['raw_sha256'] or frame['raw_sha256'] != review['raw_sha256']:
        raise ValueError('Current silhouette raw image hash mismatch')
    with Image.open(raw_path) as raw:
        raw_size = raw.size
    if tuple(source_size) != raw_size or tuple(live_size) != raw_size:
        raise ValueError('Raw image dimensions changed; cannot reuse source intrinsics')
    if not np.allclose(source_intrinsics, live_intrinsics, rtol=0, atol=1e-6):
        raise ValueError('Camera intrinsics changed since source capture')
    measured = observer['measured_state']
    if np.max(np.abs(np.asarray(measured['q_rad'])-q)) > .0015:
        raise ValueError('Arm pose changed since current silhouette capture')
    if abs(measured['gripper_ratio']-gripper_ratio) > .01:
        raise ValueError('Aperture changed since current silhouette capture')
    polygon = np.asarray(review['raw_normalized_polygon'], dtype=float)
    if not np.isfinite(polygon).all() or np.any(polygon<0) or np.any(polygon>1):
        raise ValueError('Current silhouette polygon must be normalized raw coordinates')
    cone = silhouette_halfspaces(polygon*(np.asarray(raw_size)-1), source_intrinsics,
                                camera_rotation,camera_origin,tool_rotation,tool_origin)
    clipped, result = intersect_payload(vertices, cone)
    result.update({'kind':'reviewed_current_silhouette_visual_hull_intersection',
        'review_path':str(review_path.resolve()),'review_sha256':sha(review_path),
        'review':review,'frame':frame,'observer_json':str(observer_path.resolve()),
        'age_s':now-float(frame['captured_at_s']), 'scene_obstacles_excluded':0,
        'calibration_id':calibration['id'],
        'camera_rotation':np.asarray(camera_rotation).tolist(),
        'camera_origin':np.asarray(camera_origin).tolist(),
        'intrinsics':np.asarray(source_intrinsics).tolist(),
        'limitations':['Conditional on complete silhouette including occluded portions.',
            'Rigid no-slip attachment is reviewed, not metrologically proven.',
            'Calibration uncertainty is not a certified silhouette dilation.',
            'Native obstacle cloud and clearance margin are unchanged.']})
    return clipped, result


def inspect_archive():
    """Offline geometry diagnostic only; never makes an expired review usable."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arrays',type=Path,required=True)
    parser.add_argument('--review',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--object-size-prior',type=Path)
    parser.add_argument('--jaw-point-robot-m',type=float,nargs=3)
    parser.add_argument('--jaw-tip-span-m',type=float)
    parser.add_argument('--half-aperture-m',type=float)
    args = parser.parse_args()
    arrays = dict(np.load(args.arrays))
    review = json.loads(args.review.read_text())
    observer = json.loads(Path(review['observer_json']).read_text())
    if np.max(np.abs(np.asarray(observer['measured_state']['q_rad'])-arrays['q'][0])) > .0015:
        raise ValueError('Archived sample and silhouette capture poses differ')
    h,w = arrays['rgb'].shape[:2]
    cone = silhouette_halfspaces(np.asarray(review['raw_normalized_polygon'])*[w-1,h-1],
        arrays['intrinsics'],arrays['transform'][:3,:3],arrays['transform'][:3,3],
        arrays['rotations'][0],arrays['origins'][0])
    vertices, result = intersect_payload(arrays['tool_local'],cone)
    if args.object_size_prior:
        if args.jaw_point_robot_m is None or args.jaw_tip_span_m is None or args.half_aperture_m is None:
            parser.error('Offline catalogue audit needs archived runtime jaw point, pad span and half aperture')
        jaw_local=(np.asarray(args.jaw_point_robot_m)-arrays['origins'][0])@arrays['rotations'][0]
        vertices,size_report=bound_catalogue(vertices,args.object_size_prior,jaw_local=jaw_local,
            jaw_tip_span_m=args.jaw_tip_span_m,half_aperture_m=args.half_aperture_m,
            geometry_source='Explicit archived runtime readings; no live authority')
        result['catalogue_bound']=size_report
        result['refined_vertices_local_m']=vertices.tolist()
        result['refined_dimensions_local_m']=np.ptp(vertices,axis=0).tolist()
        result['refined_volume_m3']=size_report['refined_volume_m3']
    hull = ConvexHull(vertices)
    lower,upper = vertices.min(axis=0),vertices.max(axis=0)
    distances=[]
    for rotation,origin in zip(arrays['rotations'],arrays['origins']):
        local=(arrays['cloud']-origin)@rotation
        face_gap=np.maximum(0,np.max(local@hull.equations[:,:3].T+hull.equations[:,3],axis=1))
        box_gap=np.linalg.norm(local-np.clip(local,lower,upper),axis=1)
        distances.append(float(np.min(np.maximum(face_gap,box_gap))))
    world=np.array([vertices@r.T+o for r,o in zip(arrays['rotations'],arrays['origins'])])
    result.update(hardware_actions=False,live_motion_authority=False,
        expired_review_not_validated=True,archive_minimum_clearance_m=min(distances),
        sampling_allowance_m=float(np.max(np.linalg.norm(np.diff(world,axis=0),axis=2),initial=0)),
        archived_sample_count=len(distances),minimum_sample=int(np.argmin(distances)))
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items()
                      if 'vertices' not in k and 'halfspaces' not in k and k!='catalogue_bound'}))


if __name__ == '__main__':
    inspect_archive()
