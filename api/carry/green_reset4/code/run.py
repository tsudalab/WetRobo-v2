"""Green reset4: compose current hub rack measurement and benchmark transfer steps.

Searched find_api and read microtube_grid_transfer plus the benchmark on
2026-12-11. This run adapter calls those shared primitives; coordinates are
run inputs, never reusable defaults. Measurements are saved for review.
"""
import argparse, json, sys, time
from pathlib import Path
import numpy as np
HUB = Path('/home/user/src/google/wetrobo-hub')
sys.path[:0] = [str(HUB)] + [str(HUB/'api'/p) for p in
    ('see/rack-holes','see/tip-in-cameras','cap/grip-cap-from-above','move/top-down-reach')]
import rack_holes, tip_in_cameras as tic, grip_cap, top_down_reach as reach
from hub.motion import Arm
from hub.multiview import snapshot_all

def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=lambda v:v.tolist() if hasattr(v,'tolist') else str(v)))

def run(a):
    out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
    cfg=json.loads(Path(a.config).read_text()) if a.config else {}
    arm=Arm('arm3',token=cfg.get('token'))
    up=grip_cap._up(arm); across=lambda d:d-up*np.dot(d,up)
    result={}
    if a.phase=='deck':
        result['corner']=tic.point_from_picks('arm3',cfg['picks'],cuts=cfg['cuts'],on='upright')
        result['deck_height_mm']=rack_holes.deck_height_from_point('arm3',result['corner']['point_m'])
        if cfg.get('grid_file'):
            g=json.loads(Path(cfg['grid_file']).read_text())[cfg['rack']]
            p=np.array(result['corner']['point_m'])
            result['nearest']=sorted([{**s,'across_mm':float(np.linalg.norm(across(p-np.array(s['centre_m']))))*1000} for s in g['sites']],key=lambda s:s['across_mm'])[:4]
    elif a.phase=='audit':
        before=json.loads(Path(cfg['before']).read_text());after=json.loads(Path(cfg['after']).read_text())
        for name in ['yellow_microtube_rack','green_microtube_rack']:
            old={(s['row'],s['col']):np.array(s['centre_m']) for s in before[name]['sites']}
            ds=[np.array(s['centre_m'])-old[(s['row'],s['col'])] for s in after[name]['sites'] if (s['row'],s['col']) in old]
            result[name]={'median_grid_displacement_mm':np.median(ds,axis=0)*1000,'median_distance_mm':float(np.median(np.linalg.norm(ds,axis=1))*1000)}
    elif a.phase=='grid':
        for name in cfg.get('racks',['yellow_microtube_rack','green_microtube_rack']):
            result[name]=rack_holes.grid(5,16,'arm3',name,cameras=['front','side'])
    elif a.phase=='source':
        g=json.loads(Path(cfg['grid_file']).read_text())[cfg.get('rack','yellow_microtube_rack')]
        result['eye']=tic.point_on_plane_by_eye('arm3',cfg['thing'],cfg.get('camera','front'),g['deck_height_mm']/1000+.015,save_to=out/'eye')
        p=np.array(result['eye']['point_m'])
        sites=sorted(g['sites'],key=lambda s:np.linalg.norm(across(p-np.array(s['centre_m']))))
        result['nearest']=sites[:3]
        result['top_m']=np.array(sites[0]['centre_m'])+up*.015
        result['reach']=reach.where('arm3',result['top_m'])
    elif a.phase=='hover':
        if cfg.get('home'): result['home']=arm.go_home()
        result['close']=arm.grip(0)
        top=np.array(cfg['top_m']); tip=float(arm.profile['tool']['jaw_tip_link6_m'][2])
        result['move']=grip_cap._to(arm,top+up*cfg.get('height_m',.03)+up*tip,pointing=-up)
        if cfg.get('aim'): result['aim']=tic.toward_by_eye(arm,np.array(cfg.get('reference_m',cfg['top_m'])),cameras=['front','side'],save_to=out/'eye')
    elif a.phase=='grip':
        def review(label, robot, receipt):
            save(out/(label+'.json'),receipt)
            print('REVIEW '+label,flush=True)
            if input().strip()!='continue': raise RuntimeError('Pose retained for correction')
        result['grip']=grip_cap.grip_camera_height(arm,np.array(cfg['aim_m']),11,depth_m=cfg.get('depth_m',.015),review=review)
        result['grasp_ee_m']=arm.ee();result['axis']=arm.tool_axis()
    elif a.phase=='transfer':
        start=np.array(arm.ee()); d=across(np.array(cfg['hole_m'])-np.array(cfg['top_m']))
        dh=cfg.get('deck_delta_m',0);axis=arm.tool_axis()
        e1=across(np.cross(up,d));e1/=np.linalg.norm(e1);e2=np.cross(up,e1)
        result['lift']=arm.move_path([(start+up*.03).tolist()],duration_s=3,preserve_rotation=True)
        result['rose_mm']=float((np.array(arm.ee())-start)@up)*1000
        result['width_mm']=arm.gripper()*70
        save(out/'lift.json',result);print('REVIEW lift',flush=True)
        if input().strip()!='continue': return result
        result['carry']=arm.move_path([(start+up*(.03+dh)+d).tolist()],duration_s=3,preserve_rotation=True)
        save(out/'carry.json',result);print('REVIEW carry',flush=True)
        if input().strip()!='continue': return result
        result['tries']=[]
        for k,(x,y) in enumerate([(0,0),(2.5,0),(-2.5,0),(0,2.5),(0,-2.5),(5,0),(-5,0),(0,5),(0,-5)]):
            goal=start+d+(e1*x+e2*y)/1000+up*(dh-.006)
            if k: arm.move_path([(goal+up*.026).tolist()],duration_s=2,preserve_rotation=True)
            went=arm.move_path([goal.tolist()],duration_s=3,preserve_rotation=True)
            if went.get('status')!='contact' and went.get('residual_mm',0)>3:
                went['correction']=grip_cap._to(arm,goal,pointing=axis)
            high=float((np.array(arm.ee())-start)@up)*1000-dh*1000
            result['tries'].append(dict(offset_mm=[x,y],above_mm=high,move=went,width_mm=arm.gripper()*70))
            save(out/'seat.json',result);print('SEAT',k,round(high,1),flush=True)
            if high<=3: result['seated']=True;break
            arm.move_path([(np.array(arm.ee())+up*.02).tolist()],duration_s=2,preserve_rotation=True)
    elif a.phase=='adjust':
        here=np.array(arm.ee()); delta=np.array(cfg['delta_m'])
        result['move']=arm.move_path([(here+up*.02).tolist(),(here+up*.02+delta).tolist(),(here+delta).tolist()],duration_s=6,preserve_rotation=True)
    elif a.phase=='close':
        result['grip']=grip_cap.close_reviewed(arm)
        result['grasp_ee_m']=arm.ee(); result['axis']=arm.tool_axis()
    elif a.phase=='release': result['release']=grip_cap.release(arm)
    elif a.phase=='park': result['home']=arm.go_home();result['park']=arm.park()
    result['state']=arm.state()
    save(out/'report.json',result)
    print(json.dumps(result,default=lambda v:v.tolist() if hasattr(v,'tolist') else str(v)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase');p.add_argument('--config');p.add_argument('--output',required=True)
    run(p.parse_args())
