"""Read-only hub capture/SAM adapter for the existing semantic-scene pipeline.

Reuse audit2026-10-28: find_api returned reconstruct-3d-scene, hub.vision,
hub.segment and multiview-snapshot. The repository's scene_volume implements
projective occupancy; build_semantic_scene implements completion and exports.
This adapter only bridges saved hub frames/calibrations, fuses their classified
cells, and reports free/occupied/conflicting/unknown observations. It imports
those implementations instead of copying reconstruction or controlling a robot.
No region, pose, camera transform or object dimension is a portable default.

Structural completion reuse audit 2026-10-28: reconstruct-3d-scene already has
fit_box_to_semantic_volume and semantic_visual_templates. The complete phase
calls both with currently segmented parts instead of reusing the old Firstbench
template's fixed dimensions. Stage topology stays observed; all regularized
surfaces are explicitly inferred and do not rewrite measured free/unknown cells.
"""
from __future__ import annotations
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image, ImageDraw


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2)+'\n')


def default_hub_root():
    """The hub this file belongs to (WETROBO_HUB overrides): the first folder above it with hub/__init__.py."""
    import os
    if os.environ.get('WETROBO_HUB'):
        return Path(os.environ['WETROBO_HUB'])
    for base in Path(__file__).resolve().parents:
        if (base/'hub'/'__init__.py').is_file():
            return base
    return Path.home()/'src/google/wetrobo-hub'


def default_scene_root(hub_root=None):
    """Where rollout.scene_volume and src.build_* live: WETROBO_SCENE_ROOT, else the hub's own
    vendor/piper_robot (so a bench set up from GitHub needs nothing outside the hub, 2026-11-07),
    else firstbench's older layout, the robot repository behind ~/.codex/skills/reconstruct-3d-scene."""
    import os
    if os.environ.get('WETROBO_SCENE_ROOT'):
        return Path(os.environ['WETROBO_SCENE_ROOT'])
    vendor = Path(hub_root or default_hub_root())/'vendor'/'piper_robot'
    if (vendor/'rollout'/'scene_volume.py').is_file():
        return vendor
    legacy = Path.home()/'.codex/skills/reconstruct-3d-scene'
    return legacy.resolve().parents[1] if legacy.exists() else vendor


def dependencies(hub_root, scene_root):
    sys.path.insert(0, str(hub_root))
    sys.path.insert(0, str(scene_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'grasp/inspect-grasp-alignment/scripts'))
    from hub import vision, segment
    from face_plane import load_observed_frame
    from rollout import scene_volume
    return vision, segment, load_observed_frame, scene_volume


def segment_frames(capture, spec, output, vision, segment, loader):
    output.mkdir(parents=True, exist_ok=True)
    report = {}
    for camera, selection in spec['cameras'].items():
        observation = capture/camera
        frame = loader(observation, observation/'raw.png', vision)
        size = np.array([frame.rgb.shape[1]-1, frame.rgb.shape[0]-1])
        box = (np.asarray(selection['box']).reshape(2,2)*size).ravel().tolist()
        points = (np.asarray(selection['points'])*size).tolist()
        segmented = segment.segment(frame.rgb, box=box, points=points,
            labels=selection['labels'], multimask=False)
        mask = segmented['masks'][0]
        Image.fromarray(np.uint8(mask)*255).save(output/f'{camera}-mask.png')
        overlay = frame.rgb.copy()
        overlay[mask] = (.55*overlay[mask]+.45*np.array([240,40,190])).astype(np.uint8)
        im = Image.fromarray(overlay)
        ImageDraw.Draw(im).rectangle(box, outline='yellow', width=2)
        im.save(output/f'{camera}-overlay.png')
        report[camera] = dict(model=segmented['model'], score=segmented['scores'][0],
            selection=selection, frame_s=frame.unix_s, mask_pixels=int(mask.sum()),
            image_sha256=hashlib.sha256((observation/'raw.png').read_bytes()).hexdigest(),
            mask=str((output/f'{camera}-mask.png').resolve()),
            overlay=str((output/f'{camera}-overlay.png').resolve()))
    save(output/'segmentation.json', report)
    return report


def segment_parts(capture, spec, output, vision, segment, loader):
    """Use hub SAM on named current RGB parts before structural completion."""
    output.mkdir(parents=True,exist_ok=True)
    results={};overlays={}
    for part in spec['parts']:
        camera=part.get('camera',spec['camera'])
        frame=loader(capture/camera,capture/camera/'raw.png',vision)
        size=np.array([frame.rgb.shape[1]-1,frame.rgb.shape[0]-1])
        overlay=overlays.setdefault(camera,frame.rgb.copy())
        box=(np.array(part['box']).reshape(2,2)*size).ravel().tolist()
        result=segment.segment(frame.rgb,box=box,points=(np.array(part['points'])*size).tolist(),
                               labels=part['labels'],multimask=False,part=True)
        mask=result['masks'][0]
        Image.fromarray(np.uint8(mask)*255).save(output/f'{part["name"]}-sam.png')
        # The reviewed part box disambiguates adjacent fixture parts; depth is
        # unchanged. Retain both original SAM and box-selected part membership.
        yy,xx=np.indices(mask.shape)
        mask=mask & (xx>=box[0]) & (xx<=box[2]) & (yy>=box[1]) & (yy<=box[3])
        for exclusion in part.get('reviewed_exclusions',[]):
            # SAM may label an aperture as part of the plate. Preserve the
            # reviewed visible opening, with the original SAM mask retained.
            excluded=np.zeros(mask.shape,np.uint8)
            polygon=np.rint(np.asarray(exclusion['polygon'])*size).astype(np.int32)
            cv2.fillPoly(excluded,[polygon],1)
            mask &= ~excluded.astype(bool)
        Image.fromarray(np.uint8(mask)*255).save(output/f'{part["name"]}-mask.png')
        colour=np.array([int(part['color'][i:i+2],16) for i in (1,3,5)])
        overlay[mask]=(.3*overlay[mask]+.7*colour).astype(np.uint8)
        single=frame.rgb.copy();single[mask]=(.4*single[mask]+.6*np.array([220,50,160])).astype(np.uint8)
        Image.fromarray(single).save(output/f'{part["name"]}-overlay.png')
        results[part['name']]=dict(selection=part,model=result['model'],score=result['scores'][0],
            pixels=int(mask.sum()),camera=camera,frame_s=frame.unix_s,mask=str((output/f'{part["name"]}-mask.png').resolve()))
    for camera,overlay in overlays.items():
        Image.fromarray(overlay).save(output/f'{camera}-parts-overlay.png')
    Image.fromarray(overlays.get(spec['camera'],next(iter(overlays.values())))).save(output/'parts-overlay.png')
    save(output/'segmentation.json',results)
    return results


def volume_centres(volume):
    shape=volume['shape_xyz'];voxel=float(volume['voxel_m'])
    axes=[volume['origin'][i]+(np.arange(shape[i])+.5)*voxel for i in range(3)]
    return np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1).reshape(-1,3)


def triangulate_landmarks(capture, spec, source, output, hub_root):
    """Review archived RGB landmarks through the existing triangulation API.

    Reuse audit 2026-10-28: find_api identified capture-and-triangulate-reviewed-
    point and project_height_hypotheses. The former supports exact saved frames;
    this adapter batches its lower API and converts results to the scene frame.
    Archive age is reported, never represented as current motion evidence.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'cap/cap_rotation'))
    from triangulate_reviewed_point import triangulate_reviewed_point
    output.mkdir(parents=True,exist_ok=True)
    capture_report=capture/'report.json'
    captured=json.loads(capture_report.read_text())
    scene=json.loads((source/'report.json').read_text())
    age=time.time()-min(r['frame_unix_s'] for r in captured['frames'])
    results=[]
    for landmark in spec['landmarks']:
        selections={}
        for camera,pixel in landmark['pixels_uv'].items():
            size=np.array(Image.open(capture/camera/'raw.png').size)-1
            selections[camera]=dict(point=(np.asarray(pixel)/size).tolist(),review=landmark['review'])
        selected=output/(landmark['name']+'-selection.json')
        save(selected,dict(cameras=selections))
        measured=triangulate_reviewed_point(hub_root=hub_root,selections=selected,
            output=output/landmark['name'],capture_report=capture_report,
            max_frame_age_s=max(1.,age+60),max_frame_span_s=spec['max_frame_span_s'],
            ray_tolerance_m=spec['ray_tolerance_m'])
        point=np.array(measured['point_robot_m'])@np.array(scene['basis_robot_to_level']).T-np.array(scene['level_shift'])
        results.append(dict(name=landmark['name'],point_level_m=point.tolist(),
            height_m=float(point[2]),ray_distance_m=measured['ray_distance_m'],
            usable_candidate=measured['usable_candidate'],condition_number=measured['condition_number'],
            report=str((output/landmark['name']/'report.json').resolve())))
    heights=[r['height_m'] for r in results]
    result=dict(kind='archived_RGB_landmark_review',landmarks=results,
        median_height_m=float(np.median(heights)),height_range_m=float(np.ptp(heights)),
        capture=str(capture.resolve()),capture_age_s=age,
        motion_ready=False,calibration_changed=False,
        limitation='Manual correspondence hypotheses and accepted transforms; ray residual is not physical accuracy.')
    save(output/'report.json',result)
    return result


def project_part_outline(part,mask,plane_height,report,capture,hub_root,scene_root):
    """Use native RGB ray/plane intersections; never use this camera's depth."""
    vision,_,loader,volume_api=dependencies(hub_root,scene_root)
    from src.build_semantic_scene import _extrude_surface_mesh
    camera=part['camera'];frame=loader(capture/camera,capture/camera/'raw.png',vision)
    if camera in report.get('inputs',{}):
        transform=np.array(report['inputs'][camera]['T_level_camera'])
        r,t=transform[:3,:3],transform[:3,3]
    else:
        r,t=camera_transform(vision,camera,np.array(report['basis_robot_to_level']),np.array(report['level_shift']))
    plane=horizontal_plane_in_camera(r,t,plane_height)
    stride=part.get('pixel_stride',4);selected=mask[::stride,::stride]
    depth=np.full(selected.shape,np.nan)
    rows,cols=np.nonzero(selected)
    for row,col in zip(rows,cols):
        point=vision.ray_to_plane(frame,plane,float(col*stride),float(row*stride))
        if point is not None:depth[row,col]=point[2]
    matrix=np.array([[frame.fx/stride,0,frame.cx/stride],
                     [0,frame.fy/stride,frame.cy/stride],[0,0,1]])
    mesh=volume_api.organized_depth_mesh(depth,matrix,maximum_edge_m=part.get('mesh_edge_m',.035),min_depth_m=.05,max_depth_m=5.)
    vertices=mesh.vertices_xyz_m@r.T+t
    alignment=None
    if part.get('landmark_alignment'):
        selection=part['landmark_alignment'];reference=selection['reference_camera']
        ref_frame=loader(capture/reference,capture/reference/'raw.png',vision)
        transform=np.array(report['inputs'][reference]['T_level_camera'])
        rr,tt=transform[:3,:3],transform[:3,3]
        ref_plane=horizontal_plane_in_camera(rr,tt,plane_height)
        source_points=np.array([vision.ray_to_plane(frame,plane,*p) for p in selection['source_pixels_uv']])@r.T+t
        reference_points=np.array([vision.ray_to_plane(ref_frame,ref_plane,*p) for p in selection['reference_pixels_uv']])@rr.T+tt
        affine,_=cv2.estimateAffinePartial2D(np.ascontiguousarray(source_points[:,:2]),
                                           np.ascontiguousarray(reference_points[:,:2]))
        if affine is None:raise ValueError('Cannot align the selected part landmarks')
        before=source_points[:,:2]-reference_points[:,:2]
        after=source_points[:,:2]@affine[:,:2].T+affine[:,2]-reference_points[:,:2]
        vertices[:,:2]=vertices[:,:2]@affine[:,:2].T+affine[:,2]
        alignment=dict(selection=selection,source_points_m=source_points.tolist(),
            reference_points_m=reference_points.tolist(),affine_xy=affine.tolist(),
            before_landmark_rmse_m=float(np.sqrt(np.mean(before**2))),
            after_fit_residual_m=float(np.sqrt(np.mean(after**2))),
            validation='fit residual only; no held-out point; part-pose hypothesis, not camera calibration')
    faces=mesh.faces
    if part.get('thickness_hypothesis_m',0)>0:
        vertices,faces=_extrude_surface_mesh(vertices,faces,thickness_m=part['thickness_hypothesis_m'])
    return vertices,faces,dict(method='RGB mask rays intersect measured horizontal plane',
        camera=camera,frame_s=frame.unix_s,camera_depth_used=False,plane_height_m=plane_height,
        thickness_hypothesis_m=part['thickness_hypothesis_m'],holes_filled=False,
        landmark_alignment=alignment,
        metric_provenance='height measured from reference camera; outline position assumes accepted RGB extrinsics',
        T_level_camera=np.block([[r,t[:,None]],[np.array([[0,0,0,1.]])]]).tolist())


def complete_parts(source, spec, masks, output, capture, hub_root, scene_root):
    """Fit current semantic parts through native completion; preserve observations."""
    from dataclasses import asdict,replace
    dependencies(hub_root,scene_root)
    from rollout.semantic_scene_pipeline import robust_oriented_geometry,CatalogObject
    from src.build_multiview_semantic_scene import fit_box_to_semantic_volume
    from src.build_semantic_scene import _semantic_visual_parts,_primitive_mesh,_extrude_surface_mesh
    from rollout.semantic_scene_pipeline import sha256_file
    output.mkdir(parents=True,exist_ok=True)
    report=json.loads((source/'report.json').read_text())
    profile=json.loads((source/'profile.json').read_text())
    camera=spec['camera'];shape=tuple(profile['organized_shape_hw'])
    if camera!=profile['camera_id']:
        raise ValueError('Part masks must match the retained organized reference mesh')
    data=np.load(source/'organized.npz');world=data['vertices_xyz_m'];valid=data['valid_vertex_mask']
    volume=np.load(source/'space.npz');centres=volume_centres(volume)
    known_free=centres[volume['free'].ravel()];voxel=float(volume['voxel_m'])
    provenance=json.loads((masks/'segmentation.json').read_text())
    results=[];meshes=[]
    for part in spec['parts']:
        raster=np.array(Image.open(masks/f'{part["name"]}-mask.png'))>0
        if part['role']=='horizontal_rgb_outline':
            height_evidence=None
            if part.get('height_evidence'):
                height_evidence=json.loads(Path(part['height_evidence']).read_text())
                height=height_evidence['median_height_m']
            else:
                height=next(r['plane_height_m'] for r in results if r['name']==part['height_from'])
            vertices,faces,detail=project_part_outline(part,raster,height,report,capture,hub_root,scene_root)
            detail['height_evidence']=height_evidence
            if part.get('display',True):meshes=[m for m in meshes if m[0]!=part['height_from']]
            meshes.append((part['name'],vertices,faces,part['color']))
            results.append(dict(name=part['name'],label=part['label'],role=part['role'],
                inferred_visual_only=True,confidence_status='hypothesis',mask=provenance[part['name']],
                display=part.get('display',True),review_status=part.get('review_status'),**detail))
            import shutil
            shutil.copyfile(masks/f'{part["name"]}-overlay.png',output/'outline_source.png')
            continue
        part_camera=part.get('camera',camera)
        part_data=data if part_camera==camera else np.load(source/f'organized-{part_camera}.npz')
        part_shape=shape if part_camera==camera else tuple(report['inputs'][part_camera]['depth_shape'])
        part_world=part_data['vertices_xyz_m'];part_valid=part_data['valid_vertex_mask']
        selected=cv2.resize(raster.astype(np.uint8),part_shape[::-1],interpolation=cv2.INTER_NEAREST).ravel()>0
        selected &= part_valid
        points=part_world[selected]
        if len(points)<3:
            results.append(dict(name=part['name'],label=part['label'],point_count=int(len(points)),
                status='unobserved',inferred_visual_only=True,geometry=None))
            continue
        lower,upper=np.quantile(points,spec['priors']['quantiles'],axis=0)
        clean=points[np.all((points>=lower)&(points<=upper),axis=1)]
        if len(clean)<3:clean=points
        record=dict(name=part['name'],label=part['label'],role=part['role'],
            source='structural hypothesis fitted to measured part',inferred_visual_only=True,
            confidence_status=('hypothesis' if provenance[part['name']]['score']>=spec['priors'].get('minimum_part_score',.72)
                               else 'low_confidence_pending'),
            camera=part_camera,
            mask=provenance[part['name']],point_count=int(len(points)),
            cleaned_point_count=int(len(clean)),depth_bounds_m=[lower.tolist(),upper.tolist()])
        # The semantic surface role supplies a plane for dependent RGB outlines,
        # independently of whether its display primitive is a mesh or a box.
        if part['role']=='horizontal_surface':
            height=float(np.median(clean[:,2]))
            if part.get('height_evidence'):
                height_report=json.loads(Path(part['height_evidence']).read_text())
                height=height_report['median_height_m'];record['height_evidence']=height_report
            record.update(plane_height_m=height,
                absolute_height_residual_p90_m=float(np.quantile(abs(points[:,2]-height),.9)))
        if part['kind']=='observed_mesh':
            # Apply the same explicit quantile selection used for the reported
            # bounds and fitted primitives. Previously the statistics were
            # cleaned but the rendered surface still included rejected rays.
            # Delete unsupported triangles; never bridge the resulting gaps.
            trimmed=selected & np.all((part_world>=lower)&(part_world<=upper),axis=1)
            if int(trimmed.sum())>=3:selected=trimmed
            selected_faces=part_data['faces'][np.all(selected[part_data['faces']],axis=1)]
            used,remap=np.unique(selected_faces,return_inverse=True)
            vertices=part_world[used].copy();triangles=remap.reshape(-1,3)
            record['surface_filter']=dict(quantiles=spec['priors']['quantiles'],
                retained_points=int(selected.sum()),retained_triangles=len(triangles),
                discarded_points=int(len(points)-selected.sum()),holes_filled=False)
            if part['role']=='horizontal_surface':
                height=record['plane_height_m']
                vertices[:,2]=height
                thickness=part.get('thickness_hypothesis_m',0.)
                if thickness>0:
                    vertices,triangles=_extrude_surface_mesh(vertices,triangles,thickness_m=thickness)
                record.update(method='horizontal-plane prior on existing observed mesh only',
                    holes_filled=False,thickness_hypothesis_m=thickness,source_surface_connectivity_changed=False)
            else:
                record.update(method='retained observed complex surface',inferred_visual_only=False)
            meshes.append((part['name'],vertices,triangles,part['color']))
        else:
            catalog=CatalogObject.from_dict(dict(name=part['name'],prompts=[part['name']],primitive=part['kind']))
            initial=robust_oriented_geometry(clean,catalog=catalog,support_height_m=None)
            bottom=float(initial.center_xyz_m[2]-initial.size_xyz_m[2]/2)
            if part['role']=='table_supported':
                # Table contact is a declared structural prior; the top is measured.
                bottom=0.;height=float(upper[2])
                initial=replace(initial,center_xyz_m=(*initial.center_xyz_m[:2],height/2),
                                size_xyz_m=(*initial.size_xyz_m[:2],height))
            if part.get('connect_to'):
                support_record=next(r for r in results if r['name']==part['connect_to'])
                support=support_record.get('geometry')
                support_top=(support['center_xyz_m'][2]+support['size_xyz_m'][2]/2
                             if support else support_record['depth_bounds_m'][1][2])
                top=initial.center_xyz_m[2]+initial.size_xyz_m[2]/2
                record['support_connection_hypothesis']=dict(part=part['connect_to'],
                    inferred_extension_m=max(0.,bottom-support_top),support_top_m=support_top,
                    support_source='fitted primitive' if support else 'observed point quantile',
                    applied=support_top<top)
                if support_top<top:
                    bottom=support_top;height=top-bottom
                    initial=replace(initial,center_xyz_m=(*initial.center_xyz_m[:2],bottom+height/2),
                                    size_xyz_m=(*initial.size_xyz_m[:2],height))
            semantic=(np.unique(np.floor(clean/voxel),axis=0)+.5)*voxel
            if part['kind']=='box':
                fitted,metrics=fit_box_to_semantic_volume(clean,semantic,known_free,initial,
                    support_height_m=bottom,voxel_size_m=voxel,configuration=spec['priors']['fit'])
            else:
                # Native _primitive_mesh already uses size[0] as diameter. Make
                # the returned schema agree with that circular rendered solid;
                # the observed front-arc thickness is not a second diameter.
                # This remains a completion hypothesis, not a fitted axis.
                diameter=max(initial.size_xyz_m[:2])
                fitted=replace(initial,size_xyz_m=(diameter,diameter,initial.size_xyz_m[2]))
                metrics=dict(method='native measured major span with circular cross-section prior',
                    observed_size_xyz_m=list(initial.size_xyz_m),
                    axis_position='median of visible surface; not an independently fitted cylinder axis',
                    free_space_optimized=False)
            measured_record=dict(instance_id=part['name'],semantic_name=part['name'],
                geometry=asdict(fitted),color=part['color'])
            template={part['name']:dict(parts=[dict(name=part['name'],kind=part['kind'],
                size_xyz_m=list(fitted.size_xyz_m),center_xy_offset_m=[0.,0.],center_z_fraction=.5)])}
            inferred=_semantic_visual_parts(measured_record,dict(semantic_visual_templates=template))[0]
            vertices,faces=_primitive_mesh(inferred)
            meshes.append((part['name'],vertices,faces,part['color']))
            record.update(geometry=inferred['geometry'],fit=metrics,
                constraints=['gravity aligned',('circular cross-section' if part['kind']=='cylinder' else 'flat orthogonal faces'),
                             'hidden faces are hypotheses'])
        results.append(record)
    whole_mask=Path(report['segmentation'][camera]['mask'])
    whole=cv2.resize((np.array(Image.open(whole_mask))>0).astype(np.uint8),shape[::-1],
                     interpolation=cv2.INTER_NEAREST).ravel()>0
    result=dict(schema='object-structural-display-completion-v2',parts=results,
        object=spec.get('object',dict(name='microscope',label='顕微鏡')),
        source_model=str(source.resolve()),capture=report['capture'],priors=spec['priors'],
        source_space_sha256=sha256_file(source/'space.npz'),source_occupancy_modified=False,
        hidden_space_declared_free=False,stage_holes_preserved=True,
        low_confidence_parts=[r['name'] for r in results if r.get('confidence_status')=='low_confidence_pending'],
        display_ready=True,collision_ready=False,motion_ready=False,motion_commanded=False)
    save(output/'completion.json',result)
    np.savez_compressed(output/'parts.npz',**{f'{name}_{field}':value
        for name,vertices,triangles,color in meshes
        for field,value in [('vertices',vertices),('faces',triangles)]})
    render_completion(source,output,report,result,meshes,world[whole&valid],centres,volume)
    active={r['name'] for r in results if r.get('display',True)}
    outlines={r['name'] for r in results if r.get('role')=='horizontal_rgb_outline'}
    result['projection_reviews']={}
    for view in spec.get('projection_cameras',[camera]):
        result['projection_reviews'][view]=project_completion(capture,view,report,output,[m for m in meshes if m[0] in active],hub_root,scene_root,default_image=view==camera,outline_names=outlines)
    save(output/'completion.json',result)
    return result


def project_completion(capture,camera,report,output,meshes,hub_root,scene_root,*,default_image=True,outline_names=()):
    """Review all meshes through the existing CAD projection rasterizer.

    Reuse audit2026-10-28: calibrate_head_robot_from_cad._projected_mask and
    _iou already implement projection/overlap. Supplying each triangle as a
    convex primitive preserves openings; a whole-part convex hull would not.
    This measures silhouette consistency, not calibration or physical accuracy.
    """
    vision,_,loader,_=dependencies(hub_root,scene_root)
    from src.calibrate_head_robot_from_cad import _projected_mask,_iou
    frame=loader(capture/camera,capture/camera/'raw.png',vision)
    transform=np.array(report['inputs'][camera]['T_level_camera'])
    overlay=frame.rgb.copy();union=np.zeros(frame.rgb.shape[:2],bool)
    matrix=np.array([[frame.fx,0,frame.cx],[0,frame.fy,frame.cy],[0,0,1.]])
    for name,vertices,faces,color in meshes:
        mask,_=_projected_mask(dict(left=list(vertices[faces]),right=[]),transform,matrix,union.shape)
        union |= mask
        rgb=np.array([int(color[i:i+2],16) for i in (1,3,5)])
        overlay[mask]=(.6*overlay[mask]+.4*rgb).astype(np.uint8)
        contours,_=cv2.findContours(mask.astype(np.uint8),cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(overlay,contours,-1,(255,140,20),1)
    image=Image.fromarray(overlay)
    image.save(output/f'projection-{camera}.jpg')
    if default_image:image.save(output/'projection.jpg')
    reference=np.array(Image.open(report['segmentation'][camera]['mask']))>0
    overlap=int(np.count_nonzero(union&reference))
    metrics=dict(camera=camera,iou=float(_iou(union,reference)),
        projected_pixels=int(union.sum()),target_pixels=int(reference.sum()),
        projection_precision=overlap/max(1,int(union.sum())),
        target_coverage=overlap/max(1,int(reference.sum())),
        metric='projected triangle union versus SAM silhouette; occlusion and segmentation errors included',
        image=str((output/f'projection-{camera}.jpg').resolve()))
    save(output/f'projection-{camera}.json',metrics)
    return metrics


def completion_view_bounds(meshes,observed,visibility,*,padding_fraction=.08):
    """Frame the displayed object, so background depth cannot shrink its preview."""
    visible=[vertices for name,vertices,*_ in meshes if visibility.get(name,True) and len(vertices)]
    points=np.concatenate(visible) if visible else observed
    points=points[np.isfinite(points).all(axis=1)]
    low,high=points.min(axis=0),points.max(axis=0)
    padding=max(float(np.max(high-low)),np.finfo(float).eps)*padding_fraction
    return low-padding,high+padding


def render_completion(source,output,report,result,meshes,observed,centres,volume):
    """Offer measured/inferred/overlay views without changing the source volume."""
    import plotly.graph_objects as go
    traces=[]
    labels={r['name']:r['label']+('（低信頼・要確認）' if r.get('confidence_status')=='low_confidence_pending' else '')
            for r in result['parts']}
    visibility={r['name']:r.get('display',True) for r in result['parts']}
    for name,vertices,faces,color in meshes:
        label=labels.get(name,{'remaining-observed':'複雑な部分：実測',
            'stage-observed-topology':'ステージ：平面補正・穴を保存'}.get(name,name))
        traces.append(go.Mesh3d(x=vertices[:,0],y=vertices[:,1],z=vertices[:,2],
            i=faces[:,0],j=faces[:,1],k=faces[:,2],color=color,opacity=.95,
            name=label,flatshading=True,visible=True if visibility.get(name,True) else 'legendonly'))
    model_count=len(traces)
    initial_visibility=[True if visibility.get(name,True) else 'legendonly' for name,*_ in meshes]
    points=observed[::max(1,int(np.ceil(len(observed)/24000)))]
    traces.append(go.Scatter3d(x=points[:,0],y=points[:,1],z=points[:,2],mode='markers',
        marker=dict(size=2,color='#986ac2',opacity=.6),name='元の実測点',visible='legendonly'))
    for name,key,color in [('観測上の空き','free','#22aa66'),('測定の不一致','conflict','#e4ac24')]:
        ids=np.flatnonzero(volume[key].ravel());ids=ids[::max(1,int(np.ceil(len(ids)/9000)))]
        p=centres[ids]
        traces.append(go.Scatter3d(x=p[:,0],y=p[:,1],z=p[:,2],mode='markers',
            marker=dict(size=2,color=color,opacity=.17),name=name,visible='legendonly'))
    n=len(traces)
    fig=go.Figure(traces)
    title=result.get('object',{}).get('label','物体')
    fig.update_layout(title=title+'：実測と構造の補正',
        scene=dict(aspectmode='data',xaxis_title='X (m)',yaxis_title='Y (m)',zaxis_title='机からの高さ (m)',
            camera=dict(eye=dict(x=-1.4,y=1.4,z=.8))),
        legend=dict(orientation='h'),margin=dict(l=0,r=0,t=95,b=0),
        updatemenus=[dict(type='buttons',direction='right',x=0,y=1.08,buttons=[
            dict(label='補正後',method='update',args=[dict(visible=initial_visibility+['legendonly']*3)]),
            dict(label='実測',method='update',args=[dict(visible=['legendonly']*model_count+[True,'legendonly','legendonly'])]),
            dict(label='重ねる',method='update',args=[dict(visible=initial_visibility+[True,'legendonly','legendonly'])])])])
    fig.write_html(output/'index.html',include_plotlyjs=True)
    text=(output/'index.html').read_text()
    intro='''<div style="font:16px/1.6 sans-serif;padding:12px;background:#f1f5f9">
    <b>実測＋構造に基づく補正</b>：部品ごとに観測面・平面・箱・円柱などを選択。
    平滑な形状の裏面や厚みは<b>推定</b>を含みます。実測・補正後・重ねる、で比較できます。<br>
    元の空き／未観測判定は変更していません。幾何の精度やロボットの通過可否は未検証です。<br>
    <a href="../index.html">元の空間モデル</a> · <a href="overview.jpg">静止画</a> ·
    <a href="projection.jpg">画像への重ね合わせ</a> · <a href="completion.json">補正の根拠</a>
    </div>'''
    (output/'index.html').write_text(text.replace('<body>','<body>'+intro))
    if output.resolve().is_relative_to(source.resolve()) and (source/'index.html').exists():
        from urllib.parse import quote
        link=quote(output.resolve().relative_to(source.resolve()).as_posix())+'/'
        main=(source/'index.html').read_text()
        if 'id="structural-completion-link"' not in main:
            main=main.replace('<body>',f'<body><p id="structural-completion-link" style="font:18px sans-serif;padding:12px;background:#e4f1fc"><a href="{link}">構造を補正したモデル・実測との比較を開く →</a></p>')
            (source/'index.html').write_text(main)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    fig=plt.figure(figsize=(12,8));ax=fig.add_subplot(111,projection='3d')
    for name,vertices,faces,color in meshes:
        if not visibility.get(name,True):continue
        ax.add_collection3d(Poly3DCollection(vertices[faces],facecolors=color,
            edgecolors='#667788' if len(faces)<500 else 'none',linewidths=.3,alpha=.95))
    low,high=completion_view_bounds(meshes,observed,visibility)
    ax.set(xlim=(low[0],high[0]),ylim=(low[1],high[1]),zlim=(low[2],high[2]),
           xlabel='X (m)',ylabel='Y (m)',zlabel='Height above table (m)')
    ax.set_box_aspect(high-low);ax.view_init(elev=22,azim=140)
    ax.set_title('Measured parts + structural completion hypotheses\nObserved topology retained; inferred shapes are not calibrated geometry')
    fig.tight_layout();fig.savefig(output/'overview.jpg',dpi=160);plt.close(fig)


def depth_matrix(frame):
    # Match hub.vision's pixel-centre convention exactly at native depth size.
    return np.array([[frame.fx/frame.scale_x,0,(frame.cx+.5)/frame.scale_x-.5],
        [0,frame.fy/frame.scale_y,(frame.cy+.5)/frame.scale_y-.5],[0,0,1]])


def level_frame(vision, frame, table_point, up):
    pixel = None if table_point is None else tuple(np.array(table_point)*
        [frame.rgb.shape[1]-1, frame.rgb.shape[0]-1])
    try:
        plane = vision.table_plane(frame, table_pixel=pixel)
    except RuntimeError as exc:
        if pixel is None or 'no depth at the table pixel' not in str(exc):
            raise
        # The visual reasoner can select glare or a depth hole on a real table.
        # Reuse hub.vision's existing dominant/gravity plane estimator; preserve
        # the failed selection and mark the alternate plane for image review.
        # No camera registration changes and no replacement plane fitter.
        plane = dict(vision.table_plane(frame), selected_pixel_retry={
            'pixel': list(pixel), 'error': str(exc),
            'fallback': 'native automatic table_plane',
            'interpretation': 'Native alternate table hypothesis; inspect the measured plane'})
    normal = np.asarray(plane['normal'])
    table_camera = -plane['offset_m']*normal/(normal@normal)
    height = float(vision.to_robot(frame.camera, table_camera[None])[0]@up)
    x = np.eye(3)[np.argmin(abs(up))]
    x = x-up*(x@up); x /= np.linalg.norm(x)
    basis = np.stack([x,np.cross(up,x),up])
    return basis, np.array([0.,0.,height]), plane


def camera_transform(vision, camera, basis, shift):
    points = vision.to_robot(camera, np.vstack([np.zeros(3),np.eye(3)]))
    origin = points[0]@basis.T-shift
    rotation = basis@(points[1:]-points[0]).T
    return rotation, origin


def horizontal_plane_in_camera(rotation, translation, height_m):
    """Express a scene-level horizontal surface in a calibrated camera frame."""
    return dict(normal=np.asarray(rotation)[2].tolist(),
                offset_m=float(np.asarray(translation)[2]-height_m))


def part_plane_in_camera(vision, camera, *, completion, scene_report, part):
    """Reuse a reviewed model surface with the current accepted camera transform.

    Reuse audit2026-10-29: find_api found vision, measure_scene and this module's
    project_part_outline. This factors its plane expression and calls its current
    camera_transform; no calibration, depth fitter or collision check is added.
    A saved fixture must still correspond to the current image. Its capture and
    readiness remain archival evidence, never fresh clearance certification.
    """
    completed = json.loads(Path(completion).read_text())
    scene = json.loads(Path(scene_report).read_text())
    selected = next(p for p in completed['parts'] if p['name'] == part)
    height = float(selected['plane_height_m'])
    rotation, translation = camera_transform(vision, camera,
        np.asarray(scene['basis_robot_to_level']), np.asarray(scene['level_shift']))
    return dict(plane=horizontal_plane_in_camera(rotation, translation, height),
        part=part, plane_height_m=height, capture=completed.get('capture'),
        completion=str(Path(completion).resolve()),
        scene_report=str(Path(scene_report).resolve()),
        collision_ready=completed.get('collision_ready', False),
        motion_ready=completed.get('motion_ready', False),
        method='reviewed_model_plane_with_current_accepted_camera_transform',
        interpretation='Saved measured/inferred fixture plane; current correspondence requires image review')


def native_tool_vertices(arm, *, plan=None, opening_ratio=None):
    """Return native tool surfaces in robot coordinates at current/planned poses.

    The current hub clearance mesh provider represents the stock Piper tool.
    Other drivers supply a geometry_provider to tool_height_description; never
    label a Piper mesh as the shape of an unrelated robot or replacement tool.
    """
    if getattr(arm, 'profile', {}).get('driver', 'piper') != 'piper':
        raise NotImplementedError('This driver needs a measured tool geometry_provider')
    label = getattr(arm, 'profile', {}).get('tool', {}).get('gripper', '').lower()
    if label and not ('stock' in label and 'piper' in label):
        raise NotImplementedError('This replacement tool needs a measured geometry_provider; stock Piper mesh does not describe it')
    from hub import clearance
    q = np.asarray(arm.q())
    mounted, origin = clearance.link6_pose(arm)
    site = np.asarray(arm._fk_pose(q).rotation().as_matrix())
    site_to_mounted = site.T @ mounted
    ratio = arm.gripper() if opening_ratio is None else opening_ratio
    housing, fingers = clearance.tool_parts(ratio)
    poses = [('measured_current' if opening_ratio is None else 'current_pose_requested_aperture', mounted, origin)]
    for index, stage in enumerate((plan or {}).get('stages', [])):
        pose = arm._fk_pose(np.asarray(stage['q']))
        poses.append((f'planned_{index}', np.asarray(pose.rotation().as_matrix()) @ site_to_mounted,
                      np.asarray(pose.translation())))
    return dict(opening_ratio=float(ratio), source='hub.clearance stock Piper meshes',
        poses=[dict(pose=name, vertices_robot_m=(np.vstack([housing, fingers]) @ rotation.T + origin))
               for name, rotation, origin in poses])


def describe_tool_vertices(poses, obstacles, *, basis_robot_to_level, level_shift):
    """Describe supplied tool vertices beside fixture meshes in a measured frame.

    Pure arithmetic for any robot/tool; no joint-count, camera, mount or world-up
    assumption. Parts/poses can include upstream links when their provider does.
    Signed bounds are descriptions, never collision certification or a gate.
    """
    basis, shift = np.asarray(basis_robot_to_level), np.asarray(level_shift)
    rows = []
    for pose in poses:
        shape = np.asarray(pose['vertices_robot_m']) @ basis.T-shift
        low, high = shape.min(axis=0), shape.max(axis=0)
        row = dict(pose=pose['pose'], tool_bounds_level_m=[low.tolist(), high.tolist()], parts={})
        for label, vertices in obstacles.items():
            vertices = np.asarray(vertices)
            bottom, top = vertices.min(axis=0), vertices.max(axis=0)
            separation_xy = np.maximum(bottom[:2]-high[:2], low[:2]-top[:2])
            row['parts'][label] = dict(part_bounds_level_m=[bottom.tolist(), top.tolist()],
                underside_minus_tool_top_m=float(bottom[2]-high[2]),
                signed_xy_bounds_separation_m=separation_xy.tolist(),
                note='Positive XY component means separated bounds on that axis; height difference is not a nearest-surface clearance')
        rows.append(row)
    return rows


def tool_height_description(arm, *, completion, scene_report, parts, plan=None, opening_ratio=None,
                            geometry_provider=None):
    """Describe full tool height beside named model parts, without a motion gate.

    Reuse audit 2026-10-29: find_api returned hub.clearance (real tool meshes,
    mounted link6 pose) and reviewed_model_plane_fixture_entry. Import that
    geometry and use the native planner's poses; do not implement collision
    checking or change the site's path_check policy. Bounds are descriptions,
    not surface distances. Hidden geometry and the upstream arm are unverified.
    """
    scene = json.loads(Path(scene_report).read_text())
    completed = json.loads(Path(completion).read_text())
    with np.load(Path(completion).parent/'parts.npz') as meshes:
        obstacles = {name: np.asarray(meshes[name+'_vertices']) for name in parts}
    geometry = (geometry_provider or native_tool_vertices)(arm, plan=plan, opening_ratio=opening_ratio)
    rows = describe_tool_vertices(geometry['poses'], obstacles,
        basis_robot_to_level=scene['basis_robot_to_level'], level_shift=scene['level_shift'])
    return dict(kind='tool_and_fixture_height_description', opening_ratio=geometry.get('opening_ratio'), poses=rows,
        geometry_source=geometry.get('source'),
        opening_source='measured' if opening_ratio is None else 'requested_hypothesis',
        completion=str(Path(completion).resolve()), scene_report=str(Path(scene_report).resolve()),
        collision_ready=completed.get('collision_ready', False), motion_ready=completed.get('motion_ready', False),
        scope=geometry.get('scope', 'Supplied tool vertices at measured or native planned poses; unprovided geometry and between-knot motion not certified'),
        motion_gate=False)


def classify_fusion(free_votes, occupied_votes):
    """Do not convert either behind-surface unknown or cross-view conflict to free."""
    free = (free_votes > 0) & (occupied_votes == 0)
    occupied = (occupied_votes > 0) & (free_votes == 0)
    conflict = (occupied_votes > 0) & (free_votes > 0)
    unknown = (occupied_votes == 0) & (free_votes == 0)
    return free, occupied, conflict, unknown


def sample_volume(volume, camera_points):
    grid = volume.grid
    xyz = np.floor((camera_points-grid.origin_xyz_m)/grid.voxel_size_m).astype(int)
    inside = np.all((xyz >= 0)&(xyz < np.array(grid.shape_zyx[::-1])),axis=1)
    free = np.zeros(len(xyz),bool); occupied = free.copy()
    ids = xyz[inside][:,::-1]
    indices = tuple(ids.T)
    # Leave half the TSDF surface band unclassified on its camera-facing side.
    # This is a display setting, not a robot gate or a certified error bound.
    free[inside] = volume.free[indices] & (volume.tsdf[indices] > .5)
    occupied[inside] = volume.occupied[indices]
    return free, occupied


def build_model(capture, spec, output, masks, hub_root, scene_root, arm):
    vision, _, loader, volume_api = dependencies(hub_root, scene_root)
    from hub import registry
    from hub.calibrate import arm_vertical
    from hub.motion import Arm
    profile = json.loads((Path(hub_root)/'arms'/f'{arm}.json').read_text())
    # Use the same runtime kinematics as the hub's physical calibration check.
    # Retain a potentially stale descriptive profile vector as diagnostic data.
    up = np.asarray(arm_vertical(Arm(arm)),float); up /= np.linalg.norm(up)
    frames = {c:loader(capture/c, capture/c/'raw.png',vision)
              for c,selection in spec['cameras'].items() if selection.get('use_depth',True)}
    reference = spec['reference_camera']
    basis, shift, table = level_frame(vision, frames[reference], spec['table_point'], up)
    output.mkdir(parents=True, exist_ok=True)
    transforms = {c:camera_transform(vision,c,basis,shift) for c in frames}
    objects=[]; surfaces=[]; object_points=[]; inputs={}
    for camera, frame in frames.items():
        r,t=transforms[camera]
        mask=np.asarray(Image.open(masks/f'{camera}-mask.png'))>0
        native_mask=cv2.resize(mask.astype(np.uint8),frame.depth.shape[::-1],interpolation=cv2.INTER_NEAREST)>0
        yy,xx=np.indices(frame.depth.shape)
        points=vision.backproject(frame,yy.ravel(),xx.ravel())
        world=points@r.T+t
        valid=vision.valid_depth(frame.depth).ravel()
        object_points.append(world[valid & native_mask.ravel()])
        # Match the hub's valid-pixel indexing even at exact depth endpoints;
        # the native mesh API uses inclusive endpoints, the hub uses strict ones.
        mesh_depth=np.where(valid.reshape(frame.depth.shape),frame.depth,np.nan)
        mesh=volume_api.organized_depth_mesh(mesh_depth,depth_matrix(frame),rgb=frame.rgb[:,:,::-1],
            maximum_edge_m=spec['mesh_edge_m'],min_depth_m=.05,max_depth_m=5.)
        surfaces.append((mesh.vertices_xyz_m@r.T+t,mesh.faces,mesh.colors_rgb))
        inputs[camera]=dict(frame_s=frame.unix_s,depth_shape=list(frame.depth.shape),
            valid_depth_fraction=float(valid.mean()),mask_depth_points=int(np.sum(valid & native_mask.ravel())),
            T_level_camera=np.block([[r,t[:,None]],[np.array([[0,0,0,1.]])]]).tolist(),
            calibration=json.loads((Path(hub_root)/'registry/calibration'/f'{camera}.json').read_text()))
        # Preserve organized indexing in every view for part-specific sources.
        compact_to_organized=np.flatnonzero(valid)
        organized_faces=compact_to_organized[mesh.faces]
        np.savez_compressed(output/f'organized-{camera}.npz',vertices_xyz_m=world,
                            faces=organized_faces,valid_vertex_mask=valid)
        if camera==reference:
            np.savez_compressed(output/'organized.npz',vertices_xyz_m=world,faces=organized_faces,
                valid_vertex_mask=valid)
    # Scene bounds come from the current reviewed SAM object, never a historical box.
    # The complete reviewed reference silhouette defines the study region.
    # Other views may contain severe robot/fixture occlusion; their depth still
    # contributes, but a leaked semantic mask must not expand the region.
    all_objects=object_points[list(frames).index(reference)]
    low,high=np.quantile(all_objects,[.01,.99],axis=0)
    low-=spec['roi_margin_m'];high+=spec['roi_margin_m'];low[2]=max(-.02,low[2])
    voxel=spec['voxel_m']
    shape=np.ceil((high-low)/voxel).astype(int)
    axes=[low[i]+(np.arange(shape[i])+.5)*voxel for i in range(3)]
    xyz=np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1).reshape(-1,3)
    free_votes=np.zeros(len(xyz),np.uint8);occupied_votes=free_votes.copy()
    corners=np.array(list(itertools.product(*zip(low,high))))
    for camera,frame in frames.items():
        r,t=transforms[camera]
        camera_corners=(corners-t)@r
        grid_low=camera_corners.min(axis=0)-voxel
        grid_high=camera_corners.max(axis=0)+voxel
        grid_shape=np.ceil((grid_high-grid_low)/voxel).astype(int)
        grid=volume_api.VoxelGrid(grid_low,voxel,tuple(grid_shape[::-1]))
        volume=volume_api.integrate_projective_depth(frame.depth,depth_matrix(frame),grid,
            truncation_m=spec['surface_band_m'],min_depth_m=.05,max_depth_m=5.)
        free,occupied=sample_volume(volume,(xyz-t)@r)
        free_votes+=free;occupied_votes+=occupied
    free,occupied,conflict,unknown=classify_fusion(free_votes,occupied_votes)
    np.savez_compressed(output/'space.npz',origin=low,shape_xyz=shape,voxel_m=voxel,
        free=free.reshape(shape),occupied=occupied.reshape(shape),conflict=conflict.reshape(shape),
        unknown=unknown.reshape(shape),free_votes=free_votes.reshape(shape),occupied_votes=occupied_votes.reshape(shape),
        basis_robot_to_level=basis,level_shift=shift)
    report=dict(schema='hub-multiview-space-v1',capture=str(capture.resolve()),inputs=inputs,
        segmentation=json.loads((masks/'segmentation.json').read_text()),
        excluded_depth_cameras=[c for c,s in spec['cameras'].items() if not s.get('use_depth',True)],
        selection_review=spec.get('review'),object=spec.get('object',dict(name='microscope',label='顕微鏡')),
        reference_camera=reference,
        region_bounds_m=[low.tolist(),high.tolist()],shape_xyz=shape.tolist(),voxel_m=voxel,
        counts={k:int(v.sum()) for k,v in dict(free=free,occupied=occupied,conflict=conflict,unknown=unknown).items()},
        motion_commanded=False,display_ready=True,collision_ready=False,motion_ready=False,
        uncertainty='Voxel size and surface band are analysis settings, not calibrated accuracy. Missing depth and occlusion remain unknown; conflicting views are not free.',
        vertical_source='hub.calibrate.arm_vertical, current joint-1 axis',
        runtime_vertical_robot=up.tolist(),profile_vertical_robot=profile['frame']['vertical_m'],
        basis_robot_to_level=basis.tolist(),level_shift=shift.tolist(),table_plane_camera=table)
    save(output/'report.json',report)
    render_space(output,xyz,free,occupied,conflict,unknown,surfaces,object_points,report)
    canonical_scene(output,spec,frames[reference],masks/reference_mask(reference),inputs[reference],scene_root)
    return report


def reference_mask(camera):
    return f'{camera}-mask.png'


def audit_frames(capture, spec, output, hub_root, scene_root, arm):
    """Compare native table fits and retained depth without altering calibration."""
    vision,_,loader,_=dependencies(hub_root,scene_root)
    from hub.calibrate import arm_vertical, independent_checks
    from hub.motion import Arm
    up=arm_vertical(Arm(arm)); results={}
    for camera,selection in spec['cameras'].items():
        frame=loader(capture/camera,capture/camera/'raw.png',vision)
        entry=dict(check=independent_checks(camera,frame=frame))
        for name,point in [('automatic',None),('selected',selection.get('table_point'))]:
            try:
                _,shift,plane=level_frame(vision,frame,point,up)
                rotation=json.loads((Path(hub_root)/'registry/calibration'/f'{camera}.json').read_text())['T_robot_camera']
                normal=np.array(rotation)[:3,:3]@plane['normal']
                entry[name]=dict(plane=plane,table_height_robot_m=float(shift[2]),
                    tilt_deg=float(np.degrees(np.arccos(np.clip(abs(normal@up),0,1)))))
            except Exception as exc: entry[name]=dict(error=str(exc))
        results[camera]=entry
    output.mkdir(parents=True,exist_ok=True);save(output/'audit.json',results)
    return results


def canonical_scene(output,spec,frame,mask,transform,scene_root):
    """Call the skill's unchanged semantic builder with a reviewed observed mesh."""
    from src.build_semantic_scene import build
    obj=spec.get('object',dict(name='microscope',label='顕微鏡'))
    name=obj['name']
    catalog=dict(schema='piper_robot.scene_object_catalog/v1',objects=[dict(
        name=name,prompts=[obj.get('label',name)],completion='observed_mesh',
        transparent=obj.get('transparent',False),support='horizontal_surface',minimum_confidence=.72,color='#e333d1')])
    save(output/'catalog.json',catalog)
    profile=dict(schema='piper_robot.semantic_scene_profile/v1',catalog='catalog.json',objects=[name],
        organized_shape_hw=list(frame.depth.shape),observed_surface_objects=[name],
        observed_object_collision_voxel_size_m=spec.get('collision_voxel_m',.03),
        support_collision_tile_size_px=spec.get('support_tile_px',24),
        accepted_mask_score=json.loads((mask.parent/'segmentation.json').read_text())[frame.camera]['score'],
        accepted_camera_to_robot=False,
        camera_id=frame.camera,calibration_id='hub accepted transform; regional observation-only model',
        esdf_voxel_size_m=spec['voxel_m'],esdf_maximum_voxels=1000000)
    save(output/'profile.json',profile);save(output/'camera.json',transform)
    Image.fromarray(frame.rgb).save(output/'reference.png')
    try:
        result=build(SimpleNamespace(multiview_report=None,resume_confirmed=False,
            capture=None,rgb=str(output/'reference.png'),mesh=str(output/'organized.npz'),
            profile=str(output/'profile.json'),output_dir=str(output/'semantic'),
            mask=[f'{name}={mask}'],sam_endpoint=None,daily_scene=None,
            calibration_report=str(output/'camera.json'),scene_registration_report=None))
        save(output/'semantic_result.json',result)
    except Exception as exc:
        save(output/'semantic_error.json',dict(error=f'{type(exc).__name__}: {exc}'))


def render_space(output,xyz,free,occupied,conflict,unknown,surfaces,object_points,report):
    import plotly.graph_objects as go
    from scipy.ndimage import binary_dilation
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    traces=[];low,high=np.asarray(report['region_bounds_m'])
    clipped_surfaces=[]
    for camera,(points,faces,colors) in zip(report['inputs'],surfaces):
        inside=np.all((points>=low)&(points<=high),axis=1)
        chosen=faces[np.all(inside[faces],axis=1)]
        used,remapped=np.unique(chosen,return_inverse=True)
        points,colors,chosen=points[used],colors[used],remapped.reshape(-1,3)
        clipped_surfaces.append((camera,points,chosen,colors))
        traces.append(go.Mesh3d(x=points[:,0],y=points[:,1],z=points[:,2],
            i=chosen[:,0],j=chosen[:,1],k=chosen[:,2],
            vertexcolor=['rgb(%d,%d,%d)'%tuple(c) for c in colors],
            name=f'{camera} measured surface',opacity=.85,hoverinfo='skip',
            visible=True if camera==report.get('reference_camera',list(report['inputs'])[-1]) else 'legendonly'))
    shape=tuple(report['shape_xyz'])
    frontier=unknown.reshape(shape)&binary_dilation((~unknown).reshape(shape))
    groups=[('Observed free',free,'#22aa66',.16),('Observed surface',occupied,'#ed6845',.65),
        ('View conflict',conflict,'#e4ac24',.6),('Unknown boundary',frontier.ravel(),'#9b6bcc',.18)]
    for name,mask,color,opacity in groups:
        ids=np.flatnonzero(mask);ids=ids[::max(1,int(np.ceil(len(ids)/16000)))]
        p=xyz[ids]
        traces.append(go.Scatter3d(x=p[:,0],y=p[:,1],z=p[:,2],mode='markers',
            marker=dict(size=2,color=color,opacity=opacity),name=name,visible='legendonly' if name=='Observed surface' else True))
    fig=go.Figure(traces)
    fig.update_layout(title=report.get('object',{}).get('label','物体')+'：実測表面・空き空間・未観測',
        scene=dict(aspectmode='data',xaxis_title='level X (m)',yaxis_title='level Y (m)',zaxis_title='above table (m)'),
        margin=dict(l=0,r=0,t=55,b=0),legend=dict(orientation='h'))
    fig.write_html(output/'index.html',include_plotlyjs=True)
    html=(output/'index.html').read_text()
    help_text='''<div style="font:16px sans-serif;padding:12px;background:#f4f6fa">
    <b>対象周囲の空間モデル</b> — 保存したRGB-D観測。<br>
    緑＝観測上の空き、赤＝物体表面、黄＝カメラ間の不一致、紫＝未観測境界。
    ドラッグで回転、凡例クリックで表示切替。格子の細かさは測定精度ではありません。<br>
    採用したカメラと深度の根拠は測定記録に保存しています。透明物・黒い面・死角には不確かさが残ります。
    このモデルだけではグリッパーが通れるとは判定していません。<br>
    <a href="slices.jpg">高さ別の断面</a> · <a href="overview.jpg">3D静止画</a> ·
    <a href="report.json">測定記録</a> · <a href="semantic/index.html">既存パイプラインの表面モデル</a>
    </div>'''
    (output/'index.html').write_text(html.replace('<body>','<body>'+help_text))
    labels=np.zeros(len(xyz),np.uint8);labels[free]=1;labels[occupied]=2;labels[conflict]=3
    labels=labels.reshape(shape)
    from matplotlib.colors import ListedColormap
    cmap=ListedColormap(['#d8c6ed','#b1e5c7','#dd644a','#eab638'])
    fig,axs=plt.subplots(2,3,figsize=(14,8),constrained_layout=True)
    slices=np.linspace(0,shape[2]-1,8,dtype=int)[1:-1]
    for ax,index in zip(axs.ravel(),slices):
        ax.imshow(labels[:,:,index].T,origin='lower',extent=[low[0],high[0],low[1],high[1]],vmin=0,vmax=3,cmap=cmap)
        ax.set_title(f'Height {xyz.reshape(*shape,3)[0,0,index,2]*1000:.0f} mm above table')
        ax.set_xlabel('level X (m)');ax.set_ylabel('level Y (m)')
    fig.suptitle(f'Green: observed free | Red: surface | Yellow: view conflict | Purple: unknown\n{report["voxel_m"]*1000:g} mm voxels; camera/depth uncertainty not certified')
    fig.savefig(output/'slices.png',dpi=160)
    fig.savefig(output/'slices.jpg',dpi=160);plt.close(fig)
    fig=plt.figure(figsize=(12,8));ax=fig.add_subplot(111,projection='3d')
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    # A static companion uses the reference geometry, with no invented closure.
    camera,points,faces,colors=clipped_surfaces[-1]
    faces=faces[::max(1,int(np.ceil(len(faces)/18000)))]
    ax.add_collection3d(Poly3DCollection(points[faces],
        facecolors=colors[faces].mean(axis=1)/255.,linewidths=0,alpha=.20))
    microscope=object_points[-1]
    microscope=microscope[np.all((microscope>=low)&(microscope<=high),axis=1)]
    microscope=microscope[::max(1,int(np.ceil(len(microscope)/24000)))]
    ax.scatter(*microscope.T,c='#594c95',s=2,alpha=.7,label='SAM-labelled target surface')
    for name,mask,color,alpha in [('Observed free',free,'#22aa66',.045),
                                   ('Conflict',conflict,'#e4ac24',.45)]:
        ids=np.flatnonzero(mask);ids=ids[::max(1,int(np.ceil(len(ids)/6000)))]
        p=xyz[ids];ax.scatter(*p.T,c=color,s=2,alpha=alpha,label=name)
    ax.set(xlim=(low[0],high[0]),ylim=(low[1],high[1]),zlim=(low[2],high[2]),
        xlabel='level X (m)',ylabel='level Y (m)',zlabel='height above table (m)')
    ax.set_box_aspect(high-low);ax.view_init(elev=22,azim=140)
    ax.set_title('Measured target surroundings; green = observed free\nSurface-only model; hidden volume is unknown; not a gripper-clearance test')
    ax.legend();fig.tight_layout();fig.savefig(output/'overview.jpg',dpi=160);plt.close(fig)


def run_phase(args):
    """Dispatch one existing read-only scene operation."""
    spec=json.loads(args.selection.read_text())
    dep=dependencies(args.hub_root,args.scene_root)
    if args.phase=='segment':
        result=segment_frames(args.capture,spec,args.output,*dep[:3])
    elif args.phase=='segment-parts':
        result=segment_parts(args.capture,spec,args.output,*dep[:3])
    elif args.phase=='audit':
        result=audit_frames(args.capture,spec,args.output,args.hub_root,args.scene_root,args.arm)
    elif args.phase=='complete':
        result=complete_parts(args.source_model,spec,args.masks,args.output,args.capture,args.hub_root,args.scene_root)
    elif args.phase=='triangulate':
        result=triangulate_landmarks(args.capture,spec,args.source_model,args.output,args.hub_root)
    else:
        result=build_model(args.capture,spec,args.output,args.masks,args.hub_root,args.scene_root,args.arm)
    return result


def inspect_and_model(args, regions):
    """Compose existing image crops and scene API without copying either.

    Reuse audit2026-10-28: find_api(calls=[inspect_image_region,model_scene])
    found no composition. Source images and boxes are caller-selected run data.
    Saved-capture modelling does not measure or change the live robot state.
    Returned image generation is not an automated visual approval.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'camera_near_flask'))
    from inspect_image_region import inspect_image_region
    crops=[inspect_image_region(**region) for region in regions]
    model=run_phase(args)
    result=dict(regions=crops,phase=args.phase,model=model,motion_commanded=False)
    save(args.output/'review_and_model.json',result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=['segment','build','audit','segment-parts','complete','triangulate'])
    for name in ['hub-root','scene-root','capture','selection','output']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--masks',type=Path);p.add_argument('--arm',default='arm1')
    p.add_argument('--source-model',type=Path)
    p.add_argument('--review-regions',type=Path,help='JSON list of image/box/output/optional scale, composed with this phase')
    args=p.parse_args()
    result=(inspect_and_model(args,json.loads(args.review_regions.read_text()))
            if args.review_regions else run_phase(args))
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
