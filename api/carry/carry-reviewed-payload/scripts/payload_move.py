"""Bounded Cartesian carry with source-ray payload sweep, first trial 2026-10-17.

Source is the reviewed post-close, pre-lift image and measured support. The
height envelope and rigid attachment are explicit hypotheses. Every new carry
requires fresh visual review and unchanged aperture. No transform or guard edits.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import itertools
import hashlib
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--workspace-root',type=Path,default=Path.cwd(),help='Workspace containing experiments and runtime adapters')
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--support',type=Path,required=True)
    p.add_argument('--review',type=Path,required=True)
    p.add_argument('--raw-box',nargs=4,type=float,required=True)
    p.add_argument('--height-bound',type=float,required=True)
    p.add_argument('--envelope-padding-m',type=float,default=0,
        help='Explicit conservative uncertainty expansion, recorded as a hypothesis')
    p.add_argument('--silhouette',type=Path,help='Fresh reviewed whole-object polygon, including hidden cap; no cloud exclusions')
    p.add_argument('--review-escape',type=Path,help='Reviewed same-start/delta refusal; permit only monotonic positive-clearance payload retreat')
    p.add_argument('--delta',nargs=3,type=float,required=True)
    p.add_argument('--axis-reference',type=Path,
        help='Reviewed observation or hypothesis with tool_axis; full articulated tool and payload sweeps still required')
    p.add_argument('--payload-part-label',action='append',default=[],
        help='Freshly visually verified label of a part moving with the payload; never a fixture label')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    root=a.workspace_root
    for name in ('see/molmo_er_grasp','carry/flask_cycles','calibrate/position_calibration'):sys.path.insert(0,str(root/name))
    from hub.motion import Arm
    from hub import vision,clearance,identity,leases
    from validate_pose import plan_pose,audit_sweep,_pose
    from translate import ray_points,audit_payload_cloud
    from settling import wait_capture
    from empirical_motion import save_observation
    source=json.loads((a.source/'report.json').read_text());review=json.loads((a.review/'report.json').read_text())
    support=json.loads(a.support.read_text());arm=Arm(source['after']['arm'])
    token=identity.load_token(arm.name)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(arm.name,token)
    q0=arm.q().copy();before=arm.state();camera=source['camera']
    if not 0<=time.time()-review['frame_s']<120:raise RuntimeError('Fresh visual review required')
    if np.max(abs(q0-review['after']['q_rad']))>.0015:raise RuntimeError('Review pose changed')
    if abs(before['gripper_ratio']-source['after']['gripper_ratio'])>.01:raise RuntimeError('Attachment aperture changed')
    if before['gripper_ratio']<=arm.profile['gripper']['empty_closed_ratio']+.05:raise RuntimeError('Empty candidate')
    delta=np.array(a.delta);distance=np.linalg.norm(delta)
    if not .01<=distance<=.12:raise ValueError('Bounded 10--120 mm carry only')
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(before=before,source=str(a.source),support=str(a.support),review=str(a.review),delta_m=delta.tolist(),
        raw_box=a.raw_box,height_bound_m=a.height_bound,envelope_padding_m=a.envelope_padding_m,motion_commanded=False,
        limitation='Source height envelope and rigid attachment hypotheses; caller must inspect actual flask pose after every move.')
    def save(): (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    dispatched=False
    try:
        basis=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]));origin=basis[0];rotation=(basis[1:]-origin).T
        accepted=np.array(support['calibration']['T_robot_camera'])
        if not np.allclose(rotation,accepted[:3,:3],atol=1e-6,rtol=0) or not np.allclose(origin,accepted[:3,3],atol=1e-6,rtol=0):raise RuntimeError('Source calibration changed; remeasure attachment')
        up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
        normal=rotation@np.array(support['camera_normal_from_registered_vertical'])
        offset=-support['pooled_offset_median_m']-normal@origin
        if normal@up<.999:raise RuntimeError('Support reference inconsistent')
        frame=np.load(a.source/'frame.npz')
        vertices_world=ray_points(a.raw_box,frame['rgb'].shape[1::-1],frame['intrinsics'],rotation,origin,normal,offset,a.height_bound)
        source_origin,source_rotation=_pose(arm,np.array(source['after']['q_rad']))
        vertices=(vertices_world-source_origin)@source_rotation
        if not 0<=a.envelope_padding_m<=.03:raise ValueError('Padding must be 0--30 mm')
        if a.envelope_padding_m:
            padding=np.array(list(itertools.product((-a.envelope_padding_m,a.envelope_padding_m),repeat=3)))
            vertices=(vertices[:,None,:]+padding[None,:,:]).reshape(-1,3)
        if a.silhouette:
            from payload_visual_hull import silhouette_halfspaces,intersect_payload
            spec=json.loads(a.silhouette.read_text())
            if Path(spec['observation']).resolve()!=a.review.resolve():raise RuntimeError('Silhouette observation mismatch')
            if hashlib.sha256((a.review/'raw.png').read_bytes()).hexdigest()!=spec['raw_sha256']:raise RuntimeError('Silhouette image mismatch')
            if spec.get('includes_occluded_cap') is not True:raise RuntimeError('Complete object envelope required')
            current_frame=np.load(a.review/'frame.npz')
            if not np.array_equal(current_frame['intrinsics'],frame['intrinsics']):raise RuntimeError('Intrinsics changed')
            polygon=np.array(spec['raw_normalized_polygon'])
            if polygon.shape[1]!=2 or not np.isfinite(polygon).all() or np.any(polygon<0) or np.any(polygon>1):raise ValueError('Normalized polygon required')
            current_origin,current_rotation=_pose(arm,q0)
            cone=silhouette_halfspaces(polygon*(np.array(frame['rgb'].shape[1::-1])-1),frame['intrinsics'],rotation,origin,current_rotation,current_origin)
            vertices,report['silhouette_refinement']=intersect_payload(vertices,cone)
            report['silhouette_review']=spec
        goal=arm.ee()+delta;axis=arm.tool_axis().copy()
        if a.axis_reference:
            axis=np.asarray(json.loads(a.axis_reference.read_text())['tool_axis'],float)
            if axis.shape!=(3,) or not np.isfinite(axis).all() or np.linalg.norm(axis)<1e-9:
                raise ValueError('Finite nonzero tool axis required')
            axis=axis/np.linalg.norm(axis)
            report['axis_reference']=str(a.axis_reference)
        report['tool_axis_requested']=axis.tolist()
        report['plan']=plan_pose(arm,goal,axis)
        if not report['plan']['valid']:raise RuntimeError('Public carry pose refused')
        ignore=['labowner_small_tabletop_flask']+a.payload_part_label
        report['carried_object_labels']=ignore
        # Attached parts move with the hand and are tested as the payload hull,
        # not stationary obstacles. Stage/microscope labels remain in the cloud.
        report['path']=clearance.check_path(arm,[goal],camera=camera,ignore=ignore)
        report['audit']=audit_sweep(arm,report['plan'],camera,False,ignore,a.output/'sweep')
        arrays=dict(np.load(report['audit']['evidence']['arrays_path']))
        rotations=np.array([_pose(arm,q)[1] for q in arrays['q']])
        pa=audit_payload_cloud(vertices,arrays['cloud'],rotations,arrays['origins'],report['audit']['margin_m'])
        gap=float(min(pa['distances']));height=float(np.min(pa['world_vertices']@normal+offset))
        report['payload']=dict(ok=bool(gap>=pa['required_margin_m'] and height>=pa['required_margin_m']),
            minimum_gap_m=gap,minimum_height_m=height,required_margin_m=pa['required_margin_m'])
        if a.review_escape and not report['payload']['ok']:
            prior=json.loads(a.review_escape.read_text())
            if np.max(abs(np.array(prior['before']['q_rad'])-q0))>.0015 or not np.allclose(prior['delta_m'],delta,atol=1e-8):raise RuntimeError('Reviewed escape pose or direction changed')
            if prior.get('silhouette_review',{}).get('raw_normalized_polygon')!=report.get('silhouette_review',{}).get('raw_normalized_polygon'):raise RuntimeError('Escape envelope review changed')
            gaps=pa['distances'];bad=np.flatnonzero(gaps<pa['required_margin_m'])
            prefix=gaps[:int(bad[-1])+2] if len(bad) else gaps[:1]
            accepted=bool(len(bad)>0 and gaps[0]>.01 and gaps[-1]>=pa['required_margin_m'] and
                np.array_equal(bad,np.arange(len(bad))) and np.min(np.diff(prefix))>=-1e-7 and height>=pa['required_margin_m'])
            report['payload_escape_review']=dict(accepted=accepted,source=str(a.review_escape),
                start_gap_m=float(gaps[0]),end_gap_m=float(gaps[-1]),below_margin_samples=len(bad),
                minimum_prefix_step_m=float(np.min(np.diff(prefix))) if len(prefix)>1 else None,
                policy='Reviewed occupied-start retreat only; positive >=10mm envelope clearance, every below-margin sample improves, reaches ordinary free-space margin. Native tool checks and actuator guards unchanged.')
            report['payload']['ok']=accepted
        np.savez_compressed(a.output/'payload.npz',**arrays,payload_world=pa['world_vertices'],payload_distances=pa['distances'])
        save()
        path_ok=report['path']['ok']
        if a.review_escape and not path_ok:
            from move_capture import monotonic_retreat_ok
            prior=json.loads(a.review_escape.read_text())
            if np.max(abs(np.array(prior['before']['q_rad'])-q0))>.0015 or not np.allclose(prior['delta_m'],delta,atol=1e-8):raise RuntimeError('Reviewed tool escape changed')
            evidence=report['path'].get('refusal_evidence',{}).get('arrays_path')
            if evidence:
                samples=json.loads(Path(evidence).with_suffix('.json').read_text())['samples']
                path_ok=monotonic_retreat_ok(report['path'],report['audit'],samples)
                report['tool_escape_review']=dict(accepted=path_ok,source=str(a.review_escape),policy='Existing monotonic_retreat_ok: only first static sample below margin, all following above margin and strictly increasing; full articulated sweep passes.')
        if not(path_ok and report['audit']['ok'] and report['payload']['ok']):raise RuntimeError('Tool or carried-object sweep refused')
        if a.execute:
            if np.max(abs(arm.q()-q0))>.0015:raise RuntimeError('Start changed during planning')
            report['motion_commanded']=True;dispatched=True;save()
            report['result']=arm.move_to(goal,tool_axis=axis,passes=1)
    except BaseException as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
        if not isinstance(exc,Exception):raise
    finally:
        if dispatched:arm.hold()
        gate_before=arm.state();frame,gate=wait_capture(arm,camera,after_s=time.time())
        report['after']=arm.state()
        save_observation(arm,camera,a.output/'observation',a.hub_root,frame,gate,gate_before,report['after'])
        save();print(json.dumps({k:report.get(k) for k in ('motion_commanded','error','payload','result','after')},indent=2))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
