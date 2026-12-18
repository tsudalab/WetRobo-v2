"""Reviewed lying microtube reset composition, first trial 2026-12-11.

Reuses right_capped_tube motion phases, current hub rack grid and tip-in-cameras.
All targets are measured or explicitly supplied trial hypotheses. No new guards.
The existing reviewed_phase.js pairs each motion with public camera evidence.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np

def run(cfg, phase, output, dry_run=False):
    root = Path(cfg['hub_root'])
    sys.path[:0] = [str(root)] + [str(root/'api'/p) for p in
        ('carry/right-bottle-from-reviewed-cap', 'see/tip-in-cameras', 'see/rack-holes')]
    import right_capped_tube as rct
    import tip_in_cameras as tic
    import rack_holes
    out = Path(output)
    if phase == 'lift_and_measure_lid':
        rep=rct.run(cfg,'lift_empty',out,dry_run)
        if not dry_run:
            rep['lid']=tic.point_on_plane_by_eye(cfg['arm'],cfg['lid_description'],cfg['source_camera'],cfg['lid_height_hypothesis_m'],save_to=out/'lid')
            rct.save(out/'report.json',rep)
        return rep
    if phase == 'table_transfer':
        from hub.motion import Arm
        from hub.clearance import jaw_point
        robot=Arm(cfg['arm'],token=cfg['token'])
        jaw=np.asarray(jaw_point(robot)['jaw_point_m']); ee=robot.ee();up=-robot.down_axis()
        goal=ee+np.asarray(cfg['jaw_target_m'])-jaw
        rise=cfg['transit_lift_m']*up
        return rct.run(dict(cfg,waypoints_m=[(ee+rise).tolist(),(goal+rise).tolist(),goal.tolist()]),'move',out,dry_run)
    if phase == 'align_jaw':
        from hub.motion import Arm
        from hub.clearance import jaw_point
        robot=Arm(cfg['arm'],token=cfg['token'])
        jaw=np.asarray(jaw_point(robot)['jaw_point_m'])
        return rct.run(dict(cfg,goal_m=(robot.ee()+np.asarray(cfg['jaw_target_m'])-jaw).tolist()),'correct',out,dry_run)
    if phase in ('place_from_tip', 'place_landmark'):
        from hub.motion import Arm
        robot=Arm(cfg['arm'],token=cfg['token'])
        grid=json.loads(Path(cfg['grid_report']).read_text())
        site=next(s for s in grid['sites'] if [s['row'],s['col']]==cfg['destination_rc'])
        tip=(cfg['placement_landmark_m'] if phase=='place_landmark' else
             json.loads(Path(cfg['held_report']).read_text())['tip']['point_m'])
        height=cfg['landmark_above_deck_m'] if phase=='place_landmark' else cfg['tip_above_deck_m']
        delta=np.array(site['centre_m'])+np.array(grid['up'])*height-tip
        rep=rct.run(dict(cfg,goal_m=(robot.ee()+delta).tolist()),'correct',out,dry_run)
        rep['placement_input']=dict(site=site,landmark_m=tip,landmark_above_deck_m=height,delta_m=delta.tolist(),
            landmark=cfg.get('placement_landmark_name','closed tip') if phase=='place_landmark' else 'closed tip')
        rct.save(out/'report.json',rep)
        return rep
    if phase in ('right','preview_yaws') and 'jaw_delta_m' in cfg:
        from hub.motion import Arm
        from hub.clearance import jaw_point
        cfg=dict(cfg,jaw_m=(np.array(jaw_point(Arm(cfg['arm'],token=cfg['token']))['jaw_point_m'])+cfg['jaw_delta_m']).tolist())
    if phase == 'preview_yaws':
        return {'candidates':rct.preview_yaws(cfg,out)}
    if phase in ('measure_source', 'measure_held', 'reviewed_held', 'reviewed_source', 'grid', 'aim'):
        out.mkdir(parents=True, exist_ok=True)
        if phase == 'reviewed_held':
            frames=tic.scene(cfg['cameras'])
            rep={name:tic.point_from_picks(cfg['arm'],picks,frames=frames,scale=1.,on='upright') for name,picks in cfg['held_landmarks'].items()}
        elif phase == 'measure_held':
            rep=tic.ends_by_eye(cfg['arm'],cfg['held_ends'],cameras=cfg['cameras'],save_to=out/'ends')
        elif phase == 'measure_source':
            rep = tic.ends_by_eye(cfg['arm'], cfg['ends'], cameras=[cfg['source_camera']],
                height_m=cfg['height_hypothesis_m'], save_to=out/'ends')
        elif phase == 'reviewed_source':
            from PIL import Image, ImageDraw
            frames=tic.scene([cfg['source_camera']]); frame=frames[cfg['source_camera']]
            each=[tic.point_on_table(cfg['arm'],cfg['source_camera'],p,cfg['height_hypothesis_m'],frame=frame,scale=1.) for p in cfg['end_picks']]
            ends=np.array([e['point_m'] for e in each]); middle=ends[0]+cfg.get('grasp_fraction',0.35)*(ends[1]-ends[0])
            rep=dict(ends_m=ends.tolist(),point_m=middle.tolist(),length_m=float(np.linalg.norm(ends[1]-ends[0])),each=each,height_hypothesis_m=cfg['height_hypothesis_m'])
            im=Image.fromarray(frame.rgb).rotate(-tic._rotation(cfg['source_camera']),expand=True);d=ImageDraw.Draw(im)
            for label,p in zip(cfg.get('endpoint_labels',('mouth','closed tip')),cfg['end_picks']):
                x,y=np.array(p)*im.size;d.ellipse((x-5,y-5,x+5,y+5),outline='red',width=2);d.text((x+7,y),label,fill='red')
            im.save(out/'selected.png');rep['picture']=str(out/'selected.png')
        elif phase == 'grid':
            rep = rack_holes.grid(5,16,cfg['arm'],cfg['rack'],cameras=cfg.get('grid_cameras',cfg['cameras']))
        else:
            from hub.motion import Arm
            rep = tic.toward_by_eye(Arm(cfg['arm'],token=cfg['token']),cfg['cap_m'],
                cameras=cfg['cameras'],save_to=out/'eye')
        rct.save(out/'report.json',rep)
        return rep
    return rct.run(cfg,phase,out,dry_run)

if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--config');p.add_argument('--phase');p.add_argument('--output');p.add_argument('--dry-run',action='store_true')
    a=p.parse_args();cfg=json.loads(Path(a.config).read_text())
    rep=run(cfg,a.phase,a.output,a.dry_run)
    print(json.dumps({k:v for k,v in rep.items() if k not in ('plan','steps','before','after','sites','cameras')},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
