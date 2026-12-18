"""Historical read-only preflight, before the hub's stock-tool geometry existed.

Superseded by the executed zero and reach audits under geometry_ready/. The
hardcoded remaining-gate descriptions below describe the earlier investigation,
not the current installed tool. Running this obsolete entrypoint is refused.

Coordinates from a gripper-centre calibration are approach references, not
validated jaw contact points or geometric robot-world extrinsics. This program
never takes a lease, starts a motion server, or sends a robot/gripper command.
"""
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw

HUB=Path('/home/user/src/google/wetrobo-hub')
sys.path.insert(0,str(HUB))
from hub import vision,objects,armclient,calibrate


def main():
    raise RuntimeError(
        'Historical preflight superseded: see README.md and geometry_ready/. '
        'Use current hub.clearance geometry; do not reinstate the old tool-calibration blockers.'
    )
    out=Path(__file__).resolve().parent/'after_calibration'
    out.mkdir(exist_ok=True)
    registration_path=HUB/'registry/calibration/side.json'
    registration=json.loads(registration_path.read_text())
    validation=calibrate.check('arm1',['side'])
    if not registration.get('accepted') or not validation.get('side',{}).get('still_valid'):
        raise RuntimeError('Current side-camera calibration did not pass; no target prepared')
    rpc=armclient.connect('arm1')
    q_before=np.asarray(rpc.get_right_joint_positions())
    frame=vision.snapshot('side')
    q_after=np.asarray(rpc.get_right_joint_positions())
    if np.max(np.abs(q_after-q_before))>.0015:
        raise RuntimeError('Arm changed during snapshot')
    pose=rpc.get_right_ee_pose()
    plane=vision.table_plane(frame)
    found={name:objects.find(name,frame,plane) for name in ('culture_flask','gripper')}
    masks={};boxes=[];labels=[]
    for name,result in found.items():
        for i,item in enumerate(result['found']):
            mask=item.pop('_mask')
            if item['accepted']:
                masks[f'{name}_{i}']=mask; boxes.append(item['box_rgb_xyxy']); labels.append(name)
    hits=[x for x in found['culture_flask']['found'] if x['accepted']]
    if len(hits)!=1: raise RuntimeError('Flask identity ambiguous')
    source=np.asarray(hits[0]['measurement']['table_under_mask_centre_m'])
    normal=np.asarray(plane['normal']);normal/=np.linalg.norm(normal)
    tangent=np.array([0.,1.,0.]); tangent-=normal*np.dot(normal,tangent);tangent/=np.linalg.norm(tangent)
    destination=source+.10*tangent
    transform=np.asarray(registration['T_robot_camera'])
    source_robot=vision.to_robot('side',source[None,:])[0]
    destination_robot=vision.to_robot('side',destination[None,:])[0]
    def project(p):return [frame.fx*p[0]/p[2]+frame.cx,frame.fy*p[1]/p[2]+frame.cy]
    uv=project(destination)
    destination_depth=vision.point_at(frame,*uv)
    observed=destination_depth.get('point_m')
    plane_residual=abs(np.dot(normal,observed)+plane['offset_m']) if observed is not None else None
    original=Image.fromarray(frame.rgb)
    original.save(out/'side.jpg',quality=95)
    np.savez_compressed(out/'depth.npz',depth=frame.depth)
    np.savez_compressed(out/'masks.npz',**masks)
    (out/'calibration_used.json').write_text(json.dumps(registration,indent=2)+'\n')
    overlay=vision.overlay(frame,boxes=boxes,masks=list(masks.values()),labels=labels,max_width=frame.rgb.shape[1])
    (out/'detections.jpg').write_bytes(overlay)
    # Display-only rotation: source coordinates, depth and intrinsics stay raw.
    display=original.rotate(-90,expand=True)
    def upright(p):u,v=project(p);return (frame.rgb.shape[0]-1-v,u)
    draw=ImageDraw.Draw(display)
    for p,color,label in [(source,'red','flask support reference'),(destination,'cyan','10 cm candidate: NOT motion ready')]:
        u,v=upright(p);draw.ellipse((u-8,v-8,u+8,v+8),outline=color,width=3);draw.text((u+10,v),label,fill=color)
    draw.line((*upright(source),*upright(destination)),fill='cyan',width=2)
    display.save(out/'candidate_preview.jpg',quality=95)
    monitor=HUB/'state/analysis/labowner'
    for name in ('detections.jpg','candidate_preview.jpg'):
        (monitor/(time.strftime('%Y%m%d-%H%M%S')+'-flask-transfer-'+name)).write_bytes((out/name).read_bytes())
    for p in (HUB/'state/analysis/operator').glob('20261009-144*-locate-side.jpg'):
        (monitor/p.name).write_bytes(p.read_bytes())
    report=dict(status='camera_calibration_passed_contact_plan_blocked',created_s=time.time(),
        camera_calibration=validation,registration_sha256=hashlib.sha256(registration_path.read_bytes()).hexdigest(),
        registration_provenance=registration,frame_unix_s=frame.unix_s,
        image_sha256=hashlib.sha256((out/'side.jpg').read_bytes()).hexdigest(),
        measured_start=dict(q_rad=q_after.tolist(),ee_pose_wxyz_xyz=np.asarray(pose.parameters()).tolist()),
        source_camera_m=source.tolist(),candidate_destination_camera_m=destination.tolist(),
        source_effective_ee_reference_m=source_robot.tolist(),candidate_destination_effective_ee_reference_m=destination_robot.tolist(),
        candidate_displacement_m=float(np.linalg.norm(destination-source)),
        candidate_normalized_uv=[uv[0]/frame.rgb.shape[1],uv[1]/frame.rgb.shape[0]],
        candidate_depth=destination_depth,candidate_support_plane_residual_m=plane_residual,
        table=plane,found=found,
        motion_ready=False,lease_acquired=False,motion_commands_sent=0,
        remaining_gates=[
            'Jaw contact centre and axes relative to calibration marker centre are not validated. The new transform folds the visible-centre offset into translation; it is not a jaw-tip calibration.',
            'Current side-image point segmentation merges both jaws/housing; observed mask depth extent was 0.415-0.432 m and cannot calibrate individual pads.',
            'No accepted current semantic scene and complete robot/tool path collision audit.',
            'The generic planner must preserve this arm1 profile: sixth joint is welded and only joints 1-5 are driven; an unconstrained six-joint plan is not executable.'
        ],
        next_required_evidence='Separately identified jaw contact surfaces/tool offset and axes, then current semantic collision scene and audited route. Do not treat the candidate as an executable target.')
    (out/'preflight.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('status','camera_calibration','candidate_displacement_m','candidate_support_plane_residual_m','motion_ready')},indent=2))

if __name__=='__main__':main()
