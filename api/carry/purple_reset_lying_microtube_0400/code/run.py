"""Compose measured lying-tube recovery with existing righting and rack APIs.

Reuse search 2026-12-11: right_capped_tube owns grasp and upright rotation;
rack_holes owns rack addressing; tip_in_cameras owns pixel geometry. This
runner adds saved run inputs and fresh snapshots after each phase. No new guards.
Last evaluated on the bench: ongoing purple reset, 2026-12-11.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

HUB = Path('/home/user/src/google/wetrobo-hub')
sys.path[:0] = [str(HUB)] + [str(HUB/'api'/p) for p in
    ['carry/right-bottle-from-reviewed-cap','see/tip-in-cameras','see/rack-holes']]
import right_capped_tube as right
import tip_in_cameras as tic
import rack_holes
from hub.motion import Arm
from hub.multiview import snapshot_all

def save(path, obj):
    Path(path).write_text(json.dumps(obj,indent=2,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))

def run(cfg, phase, output, dry=False):
    """Run a measurement or existing physical phase and retain its image evidence."""
    output.mkdir(parents=True,exist_ok=True)
    if phase == 'measure':
        g=rack_holes.grid(5,16,cfg['arm'],'purple_microtube_rack',cameras=['phone5','head'])
        frames=tic.scene(['phone5'])
        points={name:tic.point_on_table(cfg['arm'],'phone5',v['pixel'],v['height_m'],frame=frames['phone5'],scale=1.) for name,v in cfg['picks'].items()}
        im=Image.fromarray(frames['phone5'].rgb).rotate(-tic._rotation('phone5'),expand=True)
        draw=ImageDraw.Draw(im)
        for name,v in cfg['picks'].items():
            x,y=np.array(v['pixel'])*im.size
            draw.ellipse((x-4,y-4,x+4,y+4),outline='red',width=2);draw.text((x+6,y),name,fill='red')
        im.save(output/'selected.png')
        a=np.array(points['rim']['point_m']);b=np.array(points['bottom']['point_m'])
        up=np.array(g['up']);up/=np.linalg.norm(up)
        jaw=a+cfg['grasp_fraction']*(b-a)
        table=Arm(cfg['arm']).profile['frame']['table_up_m']
        jaw+=up*(table+cfg['jaw_height_m']-jaw@up)
        cfg.update(cap_m=jaw.tolist(),body_direction=(b-a).tolist())
        save(Path(cfg['run'])/'config.json',cfg)
        result={'grid':g,'points':points,'length_m':np.linalg.norm(b-a),'jaw_goal_m':jaw,'note':'Endpoint heights and grip fraction are hypotheses from reviewed image; camera transforms unchanged.'}
    elif phase=='preview_yaws':
        result={'candidates':right.preview_yaws(cfg,output/'candidates')}
    elif phase in ('placement','seat_plane'):
        arm=Arm(cfg['arm']);up=-arm.down_axis()
        folder=Path(cfg['run'])
        measured=json.loads((folder/'measure01/report.json').read_text())
        before=json.loads((folder/'approach01/report.json').read_text())
        a=arm._fk_pose(np.array(before['after']['q_rad']))
        z=arm._fk_pose(arm.q())
        turn=z.rotation().as_matrix()@a.rotation().as_matrix().T
        oldjaw=np.array(before['geometry']['jaw_point_m'])
        from hub.clearance import jaw_point
        jaw=np.array(jaw_point(arm)['jaw_point_m'])
        predicted={k:jaw+turn@(np.array(v['point_m'])-oldjaw) for k,v in measured['points'].items()}
        tip_height=float(predicted['bottom']@up-arm.profile['frame']['table_up_m'])
        tip_height=cfg.get('actual_tip_height_hypothesis_m',tip_height)
        tip=tic.point_on_table(arm.name,'phone5',cfg['held_tip_pixel'],tip_height,scale=1.)
        g=rack_holes.grid(5,16,arm.name,'purple_microtube_rack',cameras=['phone5','head'])
        save(output/'grid.json',g)
        if cfg.get('grid_reference'):
            g=json.loads(Path(cfg['grid_reference']).read_text())['grid']
        hole=next(s for s in g['sites'] if [s['row'],s['col']]==cfg['destination_row_col'])
        frame=tic.scene(['phone5'])['phone5']
        im=Image.fromarray(frame.rgb).rotate(-tic._rotation('phone5'),expand=True);draw=ImageDraw.Draw(im)
        for label,xyz in dict(hole=hole['centre_m'],**predicted).items():
            uv=tic.project(tic.transform('phone5',arm.name),frame,xyz)
            xy=np.array(tic.to_upright('phone5',frame,*uv,scale=1.))*im.size
            x,y=xy;draw.ellipse((x-4,y-4,x+4,y+4),outline='red',width=2);draw.text((x+6,y),label,fill='red')
        im.save(output/'projection.png')
        goal=np.array(arm.ee())+np.array(hole['centre_m'])+up*cfg['entry_clearance_m']-tip['point_m']
        result={'predicted':predicted,'height_hypothesis_m':tip_height,'tip':tip,'grid':g,'hole':hole,'goal_m':goal,'note':'Rigid attachment predicts height; current phone5 ray measures lateral position. Verify after translation.'}
        cfg.update(goal_m=goal.tolist(),hole_m=hole['centre_m'])
        save(folder/'placement_config.json',cfg)
        if phase=='seat_plane':
            result['motion']=right.run(cfg,'correct',output/'phase',dry_run=dry)
    elif phase=='state':
        from hub.clearance import jaw_point
        arm=Arm(cfg['arm']);result={'state':arm.state(),'geometry':jaw_point(arm)}
    elif phase=='eye':
        result=tic.toward_by_eye(Arm(cfg['arm']),cfg['target_m'],cameras=['phone5','head'],save_to=output/'eye')
    elif phase=='offset':
        arm=Arm(cfg['arm']);up=-arm.down_axis()
        here=np.array(arm.ee());goal=here+np.array(cfg['delta_m'])+cfg.get('up_m',0)*up
        cfg=dict(cfg,goal_m=goal.tolist())
        action='correct'
        if 'transit_lift_m' in cfg:
            cfg['waypoints_m']=[(here+cfg['transit_lift_m']*up).tolist(),(goal+cfg['transit_lift_m']*up).tolist(),goal.tolist()];action='move'
        result=right.run(cfg,action,output/'phase',dry_run=dry)
    elif phase=='grid':
        result={'grid':rack_holes.grid(5,16,cfg['arm'],'purple_microtube_rack',cameras=['phone5','head'])}
    elif phase=='eye_endpoints':
        result={name:tic.point_by_eye(cfg['arm'],words,cameras=cfg['cameras'],save_to=output/name) for name,words in cfg['end_descriptions'].items()}
    elif phase=='triangulate':
        result=tic.point_from_picks(cfg['arm'],cfg['image_picks'],scale=1000,on='upright',cuts=cfg.get('cuts'))
        result['picks']=cfg['image_picks'];result['cuts']=cfg.get('cuts')
    elif phase=='identify_hole':
        frame=tic.scene([cfg['camera']])[cfg['camera']]
        point=tic.point_on_table(cfg['arm'],cfg['camera'],cfg['pixel'],rack_holes.facts('purple_microtube_rack')['deck_height_mm']/1000,frame=frame,scale=1.)
        g=json.loads(Path(cfg['grid_reference']).read_text())['grid']
        g['sites']=[dict(s,row=s['row']+cfg.get('reviewed_row_offset',0)) for s in g['sites']]
        sites=sorted([dict(s,distance_mm=float(np.linalg.norm(np.array(s['centre_m'])-point['point_m'])*1000)) for s in g['sites']],key=lambda s:s['distance_mm'])
        im=Image.fromarray(frame.rgb).rotate(-tic._rotation(cfg['camera']),expand=True);draw=ImageDraw.Draw(im)
        x,y=np.array(cfg['pixel'])*im.size;draw.ellipse((x-6,y-6,x+6,y+6),outline='red',width=2)
        draw.text((x+10,y),f"upright tube: row {sites[0]['row']}, column {sites[0]['col']}",fill='red');im.save(output/'verified.png')
        result={'point':point,'nearest':sites[:3],'reference':cfg['grid_reference'],'reviewed_row_offset':cfg.get('reviewed_row_offset',0),'image':str(output/'verified.png')}
    elif phase=='grid_offset':
        arm=Arm(cfg['arm']);up=-arm.down_axis()
        g=json.loads(Path(cfg['grid_reference']).read_text())['grid']
        site=lambda rc:np.array(next(s['centre_m'] for s in g['sites'] if [s['row'],s['col']]==rc))
        previous=json.loads(Path(cfg['pose_reference']).read_text())
        goal=np.array(previous['after']['ee_xyz_m'])+site(cfg['offset_to'])-site(cfg['offset_from'])+cfg.get('up_m',0)*up
        result=right.run(dict(cfg,goal_m=goal.tolist()),'correct',output/'phase',dry_run=dry)
    elif phase=='image_correct':
        arm=Arm(cfg['arm']);up=-arm.down_axis();frame=tic.scene(['phone5'])['phone5']
        tip=tic.point_on_table(arm.name,'phone5',cfg['actual_tip_pixel'],cfg['actual_tip_height_hypothesis_m'],frame=frame,scale=1.)
        hole=tic.point_on_table(arm.name,'phone5',cfg['actual_hole_pixel'],rack_holes.facts('purple_microtube_rack')['deck_height_mm']/1000,frame=frame,scale=1.)
        delta=np.array(hole['point_m'])-tip['point_m'];delta-=up*(delta@up)
        here=np.array(arm.ee());raised=here+cfg['correction_lift_m']*up
        waypoints=[raised.tolist(),(raised+delta).tolist()]
        if 'landing_up_m' in cfg:
            waypoints=[raised.tolist(),(here+delta+cfg['landing_up_m']*up).tolist()]
        cfg=dict(cfg,waypoints_m=waypoints)
        result=right.run(cfg,'move',output/'phase',dry_run=dry)
        result.update(tip=tip,hole=hole,delta_m=delta)
    else:
        result=right.run(cfg,phase,output/'phase',dry_run=dry)
    save(output/'report.json',result)
    # reviewed_phase.js invokes MCP snapshot_all after this process; publication
    # is owned by the hub because state/analysis is read-only in this workspace.
    print(json.dumps({'report':str(output/'report.json'),'error':result.get('error'),'geometry':result.get('geometry'),'after':result.get('after'),'summary':result.get('execution_summary'),'snapshot':result.get('snapshot'),'length_m':result.get('length_m')},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--phase',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    run(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
