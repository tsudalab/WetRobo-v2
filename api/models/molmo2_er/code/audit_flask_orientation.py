"""Saved image flask-axis annotation versus measured-q closing-axis projection.

Created 2026-10-12. No captures, Arm instances, segmentation or motion. Manual
image marks are source-hashed evidence. A table-parallel axis reconstructed from
equal-height ray intersections is explicitly a hypothesis, not measured 3D pose.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation
from lift_route import sha, project, raw_to_upright, upright_to_raw, intersect_height


def acute(a, b):
    a=np.asarray(a,float);b=np.asarray(b,float)
    return float(np.degrees(np.arccos(np.clip(abs(a@b)/(np.linalg.norm(a)*np.linalg.norm(b)),0,1))))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--annotation',type=Path)
    a=p.parse_args();out=a.run/'orientation_audit';out.mkdir(exist_ok=True)
    views=json.loads((a.run/'current_views/report.json').read_text())
    side=next(r for r in views['frames'] if r['camera']=='side')
    rawpath=Path(side['raw']);raw=Image.open(rawpath).convert('RGB');w,h=raw.size
    rotation=side['display_rotated_cw_deg'];im=raw.rotate(-rotation,expand=True)
    box=[380,500,495,600];im.crop(box).resize((690,600)).save(out/'flask_crop.png')
    if a.annotation is None:
        print(out/'flask_crop.png');return
    ann=json.loads(a.annotation.read_text())
    if ann['source_raw_sha256']!=sha(rawpath):raise ValueError('Annotation source mismatch')
    obs_path=a.run/'source/observation.json';obs=json.loads(obs_path.read_text())
    K=np.load(a.run/'source/frame_1.npz')['intrinsics'];r=np.array(obs['camera_to_robot_rotation']);origin=np.array(obs['camera_origin_robot_m']);inv=np.linalg.inv(r)
    up=np.array(obs['profile']['frame']['vertical_m']);up=up/np.linalg.norm(up)
    marks=np.array(ann['long_axis_body_to_neck_upright_xy'],float);long2=marks[1]-marks[0];cross2=np.array([-long2[1],long2[0]])
    normal=np.array(obs['table_camera']['normal']);d=obs['table_camera']['offset_m']
    def lift(pixel,height):
        uv=upright_to_raw(pixel,w,h,rotation)
        return r@intersect_height(uv,K,normal,d,inv@up,height)+origin
    pts=np.array([lift(pt,0) for pt in marks]);long3=pts[1]-pts[0];long3/=np.linalg.norm(long3)
    closing3=np.cross(up,long3);closing3/=np.linalg.norm(closing3)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,obs['profile']['checkout'])
    from hub import clearance
    from robot.arm.ik_solver import SingleArmIK
    ik=SingleArmIK(str(Path(obs['profile']['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
    def pixel(pt):return raw_to_upright(project(inv@(pt-origin),K),w,h,rotation)
    states=[('current',views['before'])]
    closepath=a.run.parent/'run08_level/close-1791766301417098024/report.json'
    if closepath.exists():states.append(('prior_close_after',json.loads(closepath.read_text())['after']))
    results=[]
    for name,state in states:
        ik.init(np.array(state['q_rad']));pose=ik.forward_kinematics()
        r6=pose.rotation().as_matrix()@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T@Rotation.from_euler('z',obs['profile']['tool']['mount_rotation_deg'],degrees=True).as_matrix()
        jaw=pose.translation()+r6@np.array(obs['profile']['tool']['jaw_point_link6_m']);close=r6[:,1]
        projected=np.array([pixel(jaw-sign*.025*close) for sign in (1,-1)]);v=projected[1]-projected[0]
        planar=close-(close@up)*up
        results.append({'state':name,'q_rad':state['q_rad'],'closing_axis_robot':close.tolist(),'tool_axis_robot':r6[:,2].tolist(),'FK_jaw_robot_m':jaw.tolist(),'FK_jaw_projected_upright_xy':pixel(jaw).tolist(),'closing_axis_projected_segment_upright_xy':projected.tolist(),'closing_axis_image_angle_deg':float(np.degrees(np.arctan2(v[1],v[0]))),'image_axis_acute_angle_to_flask_long_axis_deg':acute(v,long2),'image_angle_from_naive_perpendicular_deg':acute(v,cross2),'support_plane_closing_axis_acute_difference_deg':acute(planar,closing3),'closing_axis_tilt_from_level_deg':float(np.degrees(np.arcsin(np.clip(abs(close@up),0,1))))})
    target=lift(marks[1],.015);wanted=np.array([pixel(target+s*.025*closing3) for s in (-1,1)])
    report={'hardware_actions':False,'capture_actions':False,'operator_confirmed_flask_contact':True,'task':'Preserve successful approach; assess final finger orientation adjustment. Empty closure is not evidence of no contact.','source_raw':str(rawpath),'source_raw_sha256':sha(rawpath),'observation_sha256':sha(obs_path),'annotation':ann,'long_axis_image_deg':float(np.degrees(np.arctan2(long2[1],long2[0]))),'naive_image_perpendicular_deg':float(np.degrees(np.arctan2(cross2[1],cross2[0]))),'equal_height_support_plane_long_axis_robot':long3.tolist(),'desired_closing_axis_robot_under_equal_height_hypothesis':closing3.tolist(),'desired_axis_projection_at_neck_15mm_hypothesis':wanted.tolist(),'states':results,'limitations':['Manual image long-axis line has endpoint uncertainty; cap and body are not guaranteed equal height.','Desired 3D direction assumes a table-parallel flask axis; not a measured full 3D flask pose.','Image-perpendicular is not a 3D perpendicular under perspective.','FK projection uses saved measured joints and accepted calibration; not independent visual finger measurement.','No roll command or hardware feasibility is established. Overhead image is qualitative only.']}
    report['closing_direction_robot']=closing3.tolist()
    report['closing_direction_semantics']='Alias for equal-height support-plane hypothesis; sign is interchangeable for parallel jaws.'
    angles=[]
    radius=float(ann['endpoint_uncertainty_pixels'])
    offsets=[radius*np.array([np.cos(t),np.sin(t)]) for t in np.linspace(0,2*np.pi,16,endpoint=False)]
    current_close=np.array(results[0]['closing_axis_robot']);current_close-=up*(current_close@up)
    for da in offsets:
        for db in offsets:
            direction=lift(marks[1]+db,0)-lift(marks[0]+da,0)
            transverse=np.cross(up,direction)
            angles.append(acute(current_close,transverse))
    report['manual_endpoint_3px_sampling_planar_deviation_range_deg']=[min(angles),max(angles)]
    report['uncertainty_scope']='256 radial endpoint perturbations; excludes unknown unequal body/neck heights and calibration uncertainty.'
    canvas=Image.new('RGB',(1380,700),'white');d=ImageDraw.Draw(canvas)
    crop=im.crop(box).resize((690,600));canvas.paste(crop,(0,50));marked=crop.copy();draw=ImageDraw.Draw(marked)
    def loc(pt):return tuple((np.array(pt)-box[:2])*6)
    draw.line([loc(pt) for pt in marks],fill='yellow',width=4)
    centre=marks[1];v=cross2/np.linalg.norm(cross2)*25
    draw.line([loc(centre-v),loc(centre+v)],fill='orange',width=3)
    draw.line([loc(pt) for pt in wanted],fill='lime',width=4)
    for record,color in zip(results,['cyan','magenta']):
        segment=np.array(record['closing_axis_projected_segment_upright_xy']);v=(segment[1]-segment[0]);v=v/np.linalg.norm(v)*25
        # Translated display line compares direction only, not claimed current jaw location.
        draw.line([loc(centre-v),loc(centre+v)],fill=color,width=3)
    canvas.paste(marked,(690,50));d.text((10,10),'Current saved image | Orientation comparison (axes translated to neck for display)',fill='black')
    d.text((10,660),'Yellow: flask long axis. Orange: image perpendicular. Green: projected table-plane perpendicular.',fill='black')
    d.text((10,680),'Cyan: current FK closing direction. Magenta: previous closed FK direction. Lines are not motion commands.',fill='black')
    canvas.save(out/'comparison.png');(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
