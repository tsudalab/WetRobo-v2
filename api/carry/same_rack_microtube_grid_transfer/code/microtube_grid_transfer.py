"""Reviewable same-rack microtube transfer using the lab's requested units.

Reuse search 2026-12-11 found transfer_held_tube and reviewed_phase. This runner
adds rack grid addressing and a pre-pick destination inspection to that unit;
grasp logic stays in grip_cap and return-path logic stays in hub.routes.
Measurements and motion receipts are run data. No successful transfer presumed.
"""
import argparse
import json
import sys
import time
import pickle
from pathlib import Path
import numpy as np

ROOT = next(p for p in Path(__file__).resolve().parents if (p/'hub/motion.py').exists())
sys.path[:0] = [str(ROOT)] + [str(ROOT/'api'/p) for p in
    ('see/rack-holes', 'see/tip-in-cameras', 'move/top-down-reach', 'cap/grip-cap-from-above')]
from hub.motion import Arm
from hub import routes
import rack_holes
import tip_in_cameras as tic
import top_down_reach as reach
import grip_cap

def save(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, default=lambda x: x.tolist() if hasattr(x,'tolist') else str(x)))

def measure(cfg, output):
    """Grid plus stereo tube rim, with nearest unobserved-open site candidates."""
    g = rack_holes.grid(cfg['rows'], cfg['cols'], cfg['arm'], cfg['rack'], cameras=cfg['cameras'])
    save(output/'grid.json', g)
    eye = tic.point_by_eye(cfg['arm'], cfg['thing'], cameras=cfg['cameras'], save_to=output/'eye')
    save(output/'eye.json', eye)
    out = dict(grid=g, eye=eye)
    if g.get('ok') and eye.get('point_m'):
        up = np.array(g['up']); up /= np.linalg.norm(up)
        p = np.array(eye['point_m'])
        distance = lambda s: float(np.linalg.norm((np.array(s['centre_m'])-p)-up*np.dot(np.array(s['centre_m'])-p,up)))
        candidates = sorted([s for s in g['sites'] if not s['open']], key=distance)
        out['source_candidates'] = [{**s,'offset_mm':1000*distance(s),
            'rim_m':(np.array(s['centre_m'])+up*np.dot(p-np.array(s['centre_m']),up)).tolist()} for s in candidates[:5]]
    return out

def execute(cfg, phase, output, dry_run=False):
    """One reviewed phase; all actuator calls use the leased public Arm."""
    if phase == 'measure':
        return measure(cfg, output)
    arm = Arm(cfg['arm'])
    up = grip_cap._up(arm)
    tip = float(arm.profile['tool']['jaw_tip_link6_m'][2])
    run = Path(cfg['run'])
    routes.MARKS = run/'marks'
    routes.ROUTES = run/'routes'
    out = {'phase':phase,'before':arm.state()}
    if phase == 'placement_measure':
        for key,thing in [('held_tip','pointed bottom tip of the clear microtube held between arm3 black fingers above the near corner of the green rack'),
                          ('destination_eye','empty round hole at the corner of the GREEN rack nearest arm3 and farthest from the other robot arm, immediately below the held microtube')]:
            out[key]=tic.point_by_eye(arm.name,thing,cameras=cfg['cameras'],save_to=output/key)
            save(output/(key+'.json'),out[key])
        return out
    if phase == 'remeasure':
        out['park']=arm.park()
        background=tic.scene(cfg['cameras'],arm=arm)
        with (run/'background.pkl').open('wb') as f:
            pickle.dump(background,f)
        out['measure']=measure(cfg,output)
        return out
    if phase == 'geometry':
        from hub.clearance import link6_pose, jaw_point
        rot, origin = link6_pose(arm)
        out.update(geometry=jaw_point(arm), closing_axis_m=rot[:,1])
        return out
    if phase == 'reviewed_aim':
        seen=tic.point_from_picks(arm.name,cfg['tip_picks'],scale=1,on='upright')
        wanted=np.array(cfg['rim_m'])+up*grip_cap.HOVER_M
        delta=wanted-np.array(seen['point_m'])
        delta-=up*np.dot(delta,up)
        out.update(seen=seen,delta_m=delta)
        if not dry_run:
            start=np.array(arm.ee())
            out['move']=grip_cap._to(arm,start+delta,pointing=arm.tool_axis())
            save(run/'aim_offset.json',{'delta_m':arm.ee()-start,'seen':seen})
        return out
    def review(label, robot, receipt):
        save(output/(label+'.json'), receipt)
        print('REVIEW '+label, flush=True)
        if input().strip() != 'continue':
            raise RuntimeError('Agent review requested correction; pose retained')
    if phase in ('inspect_destination','orient_source'):
        point = np.array(cfg['destination_m'] if phase=='inspect_destination' else cfg['rim_m'])
        height = cfg['inspect_height_m'] if phase=='inspect_destination' else grip_cap.HOVER_M
        goal_tip = point+up*height
        out['reach'] = reach.where(arm.name, goal_tip)
        lean_points = [goal_tip, np.array(cfg['rim_m'])-up*cfg['depth_m']]
        if phase == 'orient_source':
            lean_points.append(np.array(cfg['rim_m'])+up*(cfg['lift_m']-cfg['depth_m']))
        lean = grip_cap.lean_that_reaches(arm.name,lean_points) or 0
        out['lean_deg']=lean
        axis = grip_cap.pointing(arm, point, lean)
        goal = goal_tip-axis*tip
        out['goal_m']=goal
        if not dry_run:
            out['close_empty']=arm.grip(0)
            out['move']=grip_cap._to(arm,goal,pointing=axis)
            if phase=='orient_source' and cfg.get('aim_by_cameras'):
                with (run/'background.pkl').open('rb') as f:
                    background=pickle.load(f)
                aim_start=np.array(arm.ee())
                out['aim']=grip_cap.aim_by_cameras(arm,background,goal_tip,axis)
                save(run/'aim_offset.json',{'delta_m':arm.ee()-aim_start,'aim':out['aim']})
                seen=tic.tip_seen(arm,background)
                out['seen']=seen
                out['aim_picture']=tic.draw(seen,tic.scene(cfg['cameras']),output/'aim.jpg')
                from hub.clearance import jaw_point
                out['hover_geometry']=jaw_point(arm)
    elif phase == 'grip':
        point=np.array(cfg['rim_m'])
        if cfg.get('aim_by_cameras'):
            point=point+np.array(json.loads((run/'aim_offset.json').read_text())['delta_m'])
        out['reach']=reach.where(arm.name,point-up*cfg['depth_m'])
        if not dry_run:
            out['grip']=grip_cap.grip_camera_height(arm,point,cfg['diameter_mm'],depth_m=cfg['depth_m'],review=review)
            save(run/'grasp_pose.json', {'ee_m':arm.ee(),'axis':arm.tool_axis(),'width_mm':out['grip']['closed_mm']})
    elif phase in ('lift','carry','seat','retreat','correct','tip_hover'):
        here=np.array(arm.ee())
        if phase=='lift':
            goal=here+up*cfg['lift_m']
        elif phase=='carry':
            delta=np.array(cfg['destination_m'])-np.array(cfg['source_m'])
            goal=here+delta-up*np.dot(delta,up)
        elif phase=='tip_hover':
            measured=tic.point_by_eye(arm.name,'pointed bottom tip of the clear microtube held between arm3 black fingers above the near corner of the green rack',cameras=cfg['cameras'],save_to=output/'held_tip')
            save(run/'held_tip.json',measured)
            out['tip_measurement']=measured
            goal=here+np.array(cfg['destination_m'])+up*.004-np.array(measured['point_m'])
        elif phase=='seat':
            grasp=json.loads((run/'grasp_pose.json').read_text())
            goal=here+up*(np.dot(grasp['ee_m'],up)-np.dot(here,up))
        elif phase=='correct':
            goal=here+np.array(cfg['delta_m'])
        else:
            goal=here+up*cfg['retreat_m']
        out['goal_m']=goal
        out['reach']=reach.where(arm.name,goal+np.array(arm.tool_axis())*tip)
        if not dry_run:
            if phase=='tip_hover':
                out['move']=grip_cap._to(arm,goal,pointing=arm.tool_axis())
            else:
                out['move']=arm.move_path([goal.tolist()],duration_s=cfg.get('duration_s',3),preserve_rotation=True)
            out['displacement_m']=arm.ee()-here
            out['jaw_width_mm']=arm.gripper()*float(arm.profile.get('gripper',{}).get('max_opening_m',.07))*1000
            if phase=='lift':
                out['mark']=routes.mark(arm.name,'extracted',arm,by='labowner')
            if phase=='tip_hover':
                out['return_route']=routes.save_trip(arm.name,cfg['rack'],'above_deck','extracted',by='labowner',fk=arm.fk,
                    note='Measured carry and tip alignment before insertion. Return after release and vertical retreat.')
    elif phase=='release':
        if not dry_run: out['release']=grip_cap.release(arm,up_m=cfg['retreat_m'])
    elif phase=='close':
        if not dry_run:
            out['grip']=grip_cap.close_reviewed(arm)
            save(run/'grasp_pose.json', {'ee_m':arm.ee(),'axis':arm.tool_axis(),'width_mm':out['grip']['closed_mm']})
    elif phase=='back':
        if not dry_run: out['back']=routes.play(arm,arm.name,cfg['rack'],'above_deck',reverse=True)
    elif phase=='park':
        if not dry_run: out['park']=arm.park()
    elif phase=='finish':
        if not dry_run:
            out['back']=routes.play(arm,arm.name,cfg['rack'],'above_deck',reverse=True)
            out['park']=arm.park()
            out['grid']=rack_holes.grid(cfg['rows'],cfg['cols'],arm.name,cfg['rack'],cameras=cfg['cameras'])
            out['placed_tube']=tic.point_by_eye(arm.name,'open top rim of the upright microtube at the near corner of the green rack closest to the yellow rack, with its lid hanging outside the green rack',cameras=cfg['cameras'],save_to=output/'placed_tube')
    out['after']=arm.state()
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--phase',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--dry-run',action='store_true')
    a=p.parse_args(); a.output.mkdir(parents=True,exist_ok=True)
    cfg=json.loads(a.config.read_text())
    try:
        out=execute(cfg,a.phase,a.output,a.dry_run)
    except Exception as exc:
        save(a.output/'error.json',{'error':type(exc).__name__+': '+str(exc)})
        raise
    save(a.output/'report.json',out)
    print(json.dumps(out,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__=='__main__': main()
