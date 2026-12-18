"""Compare reviewed body-axis image lines with gravity in registered cameras.

Created 2026-10-22. No depth or matching landmark heights are needed: each line
back-projects to a direction plane. Manual axis choice remains a hypothesis.
Never commands motion or edits calibration. Use actual support imagery separately.

Reuse audit 2026-10-24: find_api found face_plane (RGB-D surface fitting) and
multiview-snapshot (capture). This extension reuses this file's direction-plane
measurement twice for a transparent face, without assuming its depth is valid.
inspect-grasp-alignment supplies projected face/finger comparison;
align-grasp-direction adjusts an empty tool; hub.calibrate registers cameras.
None replaces this existing held-object direction measurement. Their camera
and movement implementations are not copied or modified.
Two independently selected in-plane directions give an unsigned normal. Manual
edge identity, foreshortening and camera rotation uncertainty remain hypotheses.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
def review_lines(*, hub_root, views, lines, output):
    """Reuse registered rays for one reviewed direction; no motion or calibration."""
    from types import SimpleNamespace
    a=SimpleNamespace(hub_root=Path(hub_root),views=Path(views),output=Path(output))
    sys.path.insert(0,str(a.hub_root))
    from hub import vision,registry,identity
    views=json.loads((a.views/'report.json').read_text())
    profile=json.loads((a.hub_root/'arms'/f"{views['after']['arm']}.json").read_text())
    up=np.asarray(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    if len(lines)<2 or not views.get('stationary'):raise ValueError('Two registered camera lines and stationary snapshot required')
    rows={};normals=[];a.output.mkdir(parents=True,exist_ok=False)
    for camera,points in lines.items():
        rows[camera],normal=review_camera_line(a,camera,points,up,vision,registry,identity)
        normals.append(normal)
    direction,singular=direction_from_planes(normals,up)
    report=dict(views=rows,axis_robot_hypothesis=direction.tolist(),
        upright_error_hypothesis_deg=float(np.degrees(np.arccos(np.clip(direction@up,-1,1)))),
        constraint_singular_values=singular.tolist(),source=str(a.views),motion_commanded=False,
        limitation='Manually reviewed projected body lines, not metric landmark triangulation or support proof')
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def review_camera_line(a,camera,points,up,vision,registry,identity):
    """Return one image direction constraint and the unchanged-pixel overlay."""
    folder=a.views/camera;f=np.load(folder/'frame.npz');obs=json.loads((folder/'report.json').read_text())
    b=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]));rot=(b[1:]-b[0]).T
    fx,fy,cx,cy=f['intrinsics'];xy=np.asarray(points,float)
    if xy.shape!=(2,2) or not np.isfinite(xy).all() or np.linalg.norm(xy[1]-xy[0])<10:
        raise ValueError('Two finite raw-image points at least10pixels apart required')
    h,w=f['rgb'].shape[:2]
    if np.any(xy<0) or np.any(xy>np.array([w-1,h-1])):raise ValueError('Line outside source image')
    rays=np.c_[(xy[:,0]-cx)/fx,(xy[:,1]-cy)/fy,np.ones(2)]
    normal=rot@np.cross(*rays);normal/=np.linalg.norm(normal)
    centre=xy.mean(axis=0);uc=np.linalg.solve(rot,up)
    expected=np.array([fx*uc[0]-(centre[0]-cx)*uc[2],fy*uc[1]-(centre[1]-cy)*uc[2]])
    actual=xy[1]-xy[0];actual/=np.linalg.norm(actual);expected/=np.linalg.norm(expected)
    error=float(np.degrees(np.arccos(np.clip(abs(actual@expected),-1,1))))
    image=Image.fromarray(f['rgb']);draw=ImageDraw.Draw(image)
    draw.line([tuple(xy[0]),tuple(xy[1])],fill='red',width=3)
    draw.line([tuple(centre-65*expected),tuple(centre+65*expected)],fill='cyan',width=2)
    draw.text((8,8),f'Body(red) vs gravity(cyan): {error:.1f} deg',fill='red')
    image=image.rotate(-obs['rotation_cw_deg'],expand=True)
    name=f'{a.output.parent.name}-{a.output.name}-{camera}-vertical.png';image.save(a.output/name)
    published=registry.ROOT/'state/analysis'/identity.current_member();image.save(published/name)
    return dict(image_angle_error_deg=error,raw_points=points,url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}'),normal


def direction_from_planes(normals,up):
    """Intersect reviewed direction planes; retains the original diagnostic check."""
    _,singular,vh=np.linalg.svd(np.asarray(normals));direction=vh[-1]
    if singular[1]<.01:raise ValueError('Camera direction planes nearly parallel; body axis unresolved')
    if direction@up<0:direction=-direction
    return direction,singular


def face_from_directions(first,second,up):
    """Cross two observed in-plane directions; lengths and support stay unknown."""
    a=np.asarray(first,float);a/=np.linalg.norm(a)
    b=np.asarray(second,float);b/=np.linalg.norm(b)
    normal=np.cross(a,b);normal/=np.linalg.norm(normal)
    if normal@up<0:normal=-normal
    return dict(normal_robot_hypothesis=normal.tolist(),
        direction_angle_deg=float(np.degrees(np.arccos(np.clip(abs(a@b),-1,1)))),
        face_tilt_from_horizontal_deg=float(np.degrees(np.arccos(np.clip(normal@up,-1,1)))))


def attachment_angles(closing, normal, up):
    """Report rigid-grasp geometry; no gate, motion or attachment certification.

    Reuse audit2026-11-07: find_api found face_plane.line_plane_angle and native
    pointing geometry. Call that angle implementation instead of copying it.
    A rigid face cannot become level with a horizontal closing line unless the
    closing line lies in the face. The invariant angle is a geometric lower
    bound on face tilt, not an imposed motion limit.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skills/inspect-grasp-alignment/scripts'))
    from face_plane import line_plane_angle
    angle=line_plane_angle([[0.,0.,0.],closing],normal)
    return dict(closing_to_face_plane_deg=angle,
        minimum_face_tilt_with_horizontal_closing_deg=angle,
        measured_model_closing_tilt_deg=line_plane_angle([[0.,0.,0.],closing],up),
        assumption='Rigid attachment and reviewed face normal; slip or pivot invalidates prediction')


def compare_captured_closing(hub_root, views, normal):
    """Use native runtime tool axes and FK at the saved capture, without motion."""
    sys.path.insert(0,str(hub_root))
    from hub.motion import Arm
    from hub.pointing import level_closing_settings
    captured=json.loads((Path(views)/'report.json').read_text())
    robot=Arm(captured['after']['arm'])
    current=robot.q().copy()
    try:
        settings=level_closing_settings(robot,{})
        rotation=np.asarray(robot._fk_pose(np.asarray(captured['after']['q_rad'])).rotation().as_matrix())
        closing=rotation@np.asarray(settings['closing_axis_site'])
        return dict(attachment_angles(closing,normal,settings['normal_robot']),
            closing_axis_robot=closing.tolist(),capture_state=captured['after'])
    finally:
        robot.ik.update_configuration(current)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','views','lines','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--second-lines',type=Path,help='Second visible in-plane direction for a face normal hypothesis')
    p.add_argument('--compare-closing',action='store_true',help='Report rigid face/jaw compatibility using native captured-pose geometry')
    a=p.parse_args()
    if a.compare_closing and not a.second_lines:p.error('--compare-closing needs --second-lines')
    result=review_lines(hub_root=a.hub_root,views=a.views,lines=json.loads(a.lines.read_text()),output=a.output)
    if a.second_lines:
        second=review_lines(hub_root=a.hub_root,views=a.views,
            lines=json.loads(a.second_lines.read_text()),output=a.output/'second_direction')
        profile=json.loads((a.hub_root/'arms'/f"{json.loads((a.views/'report.json').read_text())['after']['arm']}.json").read_text())
        up=np.asarray(profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
        result['face']=face_from_directions(result['axis_robot_hypothesis'],second['axis_robot_hypothesis'],up)
        result['second_direction']=second
        if a.compare_closing:
            result['attachment']=compare_captured_closing(a.hub_root,a.views,result['face']['normal_robot_hypothesis'])
        (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
