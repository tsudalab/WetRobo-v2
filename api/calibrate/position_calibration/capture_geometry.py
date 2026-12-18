"""Capture stationary arm CAD and synchronized RGB-D for calibration diagnosis.

First checked 2026-10-16. No actuator calls or registry changes. Physical/model
mapping comes from the hub Arm adapter. Mesh geometry comes from its actual
production MJCF; the mounted stock tool comes from hub clearance geometry.
2026-11-10 reuse review also checked hub.calibrate (camera registration),
hub.clearance (mounted tool geometry, imported here), hub.cad_fixture (fixture
STEP meshes), and empirical-image-calibration (local response workflow).
This existing diagnostic only exposes all arm-link production meshes for
read-only pose previews; it neither registers a camera nor replaces those APIs.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw


def arm_geometry(arm, q, opening_ratio, reference=None):
    """Read production arm meshes and mounted tool at a supplied preview pose.

    Reuse audit2026-11-10: inspect_route and model_scene described only the
    tool. Extract this existing capture geometry for whole-arm previews;
    no calibration fitting, model replacement or actuator call is performed.
    """
    import mujoco
    from hub import clearance
    saved = arm.q().copy() if reference is None else np.asarray(reference['q']).copy()
    try:
        arm.ik.update_configuration(np.asarray(q))
        model = arm.ik.model
        data = arm.ik.configuration.data
        prefix = arm.ik.end_effector_task.frame_name.removesuffix('_ee')
        points, link_ids, frames = [], [], {}
        for i in range(7):
            name = f'{prefix}_link{i}'
            bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)
            if bid < 0:
                continue
            frames[name] = dict(position=data.xpos[bid].tolist(), rotation=data.xmat[bid].reshape(3,3).tolist())
            if i == 6:
                continue
            for g in range(model.ngeom):
                if model.geom_bodyid[g] != bid or model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH or model.geom_group[g] != 2:
                    continue
                mesh = int(model.geom_dataid[g])
                start, count = int(model.mesh_vertadr[mesh]), int(model.mesh_vertnum[mesh])
                xyz = model.mesh_vert[start:start+count] @ data.geom_xmat[g].reshape(3,3).T + data.geom_xpos[g]
                points.append(xyz)
                link_ids.extend([i]*len(xyz))
        # link6_pose reads live q; use its measured mounting relation with the
        # explicitly supplied preview FK, then restore the measured model.
        arm.ik.update_configuration(saved)
        if reference is None:
            mounted, _ = clearance.link6_pose(arm)
            current_site = np.asarray(arm._fk_pose(saved).rotation().as_matrix())
            site_to_mounted = current_site.T @ mounted
        else:
            site_to_mounted = np.asarray(reference['site_to_mounted'])
        pose = arm._fk_pose(np.asarray(q))
        rotation = np.asarray(pose.rotation().as_matrix()) @ site_to_mounted
        tool = clearance.tool_model(opening_ratio) @ rotation.T + np.asarray(pose.translation())
        points.append(tool)
        link_ids.extend([6]*len(tool))
        return dict(points=np.vstack(points), link_ids=np.asarray(link_ids), tool=tool, frames=frames, prefix=prefix)
    finally:
        arm.ik.update_configuration(saved)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import vision,clearance
    import mujoco
    arm=Arm(a.arm)
    before=arm.state()
    q=arm.q()
    frame=vision.snapshot(a.camera)
    after=arm.state()
    if frame.age_s>1 or np.max(np.abs(np.array(after['q_rad'])-before['q_rad']))>.0015:
        raise RuntimeError('Not a fresh stationary observation')
    geometry = arm_geometry(arm, q, arm.gripper())
    pts, link_ids, tool = geometry['points'], geometry['link_ids'], geometry['tool']
    frames, prefix = geometry['frames'], geometry['prefix']
    calibration=json.loads((a.hub_root/'registry/calibration'/f'{a.camera}.json').read_text())
    transform=np.array(calibration['T_robot_camera'])
    image=Image.fromarray(frame.rgb)
    draw=ImageDraw.Draw(image)
    def project(xyz):
        cam=(np.array(xyz)-transform[:3,3])@transform[:3,:3]
        return np.c_[cam[:,0]/cam[:,2]*frame.fx+frame.cx,cam[:,1]/cam[:,2]*frame.fy+frame.cy]
    for x,y in project(pts[::max(1,len(pts)//15000)]):
        draw.point((x,y),fill='cyan')
    for name,t in frames.items():
        x,y=project([t['position']])[0]
        draw.ellipse([x-5,y-5,x+5,y+5],outline='red',width=2)
        draw.text((x+7,y),name,fill='red')
    a.output.mkdir(parents=True,exist_ok=False)
    Image.fromarray(frame.rgb).save(a.output/'raw.png')
    meta=json.loads((a.hub_root/'state/frames'/f'{a.camera}.json').read_text())
    rotation=meta.get('display_rotated_cw_deg',0)
    image.rotate(-rotation,expand=True).save(a.output/'overlay.png')
    np.savez_compressed(a.output/'capture.npz',rgb=frame.rgb,depth=frame.depth,
        intrinsics=[frame.fx,frame.fy,frame.cx,frame.cy],depth_scale=[frame.scale_x,frame.scale_y],
        cad_robot=pts,link_ids=np.array(link_ids),tool_robot=tool,transform=transform)
    report=dict(arm=a.arm,camera=a.camera,before=before,after=after,frame_s=frame.unix_s,
        captured_s=time.time(),calibration=calibration,profile=arm.profile,frames=frames,
        model_path=str(a.hub_root/'hub/rt/cone-e-description/robot-welded-base-and-lift.mjcf'),
        physical_model_prefix=prefix,rotate_cw_deg=rotation,motion_commanded=False)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(output=str(a.output),mesh_points=len(pts),frames=frames),indent=2))


if __name__=='__main__':
    main()
