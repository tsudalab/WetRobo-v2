"""Purple2 rack-first transfer; compose existing measured grid and transfer APIs.

Reuse search: rack-holes, microtube_grid_transfer, grip_cap and reviewed_phase.
Runtime configuration supplies all positions and motion distances. No guards added.
"""
import argparse
import sys
import json
import shutil
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import microtube_grid_transfer as t
import importlib.util
_spec=importlib.util.spec_from_file_location('purple2_grip_cap',Path(__file__).resolve().parents[3]/'cap/grip-cap-from-above/grip_cap.py')
_grip=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_grip)
t.grip_cap=_grip

def execute(cfg, phase, output, dry_run):
    if phase == 'audit':
        run=Path(cfg['run']);finish=json.loads((run/'finish01/report.json').read_text())
        initial=json.loads((run/'grid01/grid.json').read_text());final=finish['grid']
        site=lambda g,i:next(s for s in g['sites'] if [s['row'],s['col']]==i)
        before=site(initial,cfg['source_site']);after=site(final,cfg['source_site'])
        dest=site(final,cfg['destination_row_col']);up=np.array(final['up']);up/=np.linalg.norm(up)
        lift=json.loads((run/'lift01/report.json').read_text())
        out={'source_row_col':cfg['source_site'],'destination_row_col':cfg['destination_row_col'],
             'source_radius_before_m':t.reach.where(cfg['arm'],before['centre_m'])['radius_m'],
             'source_radius_after_m':t.reach.where(cfg['arm'],after['centre_m'])['radius_m'],
             'destination_radius_m':t.reach.where(cfg['arm'],dest['centre_m'])['radius_m'],
             'rack_source_site_displacement_mm':(np.array(after['centre_m'])-before['centre_m'])*1000,
             'lift_mm':float(np.dot(lift['displacement_m'],up)*1000),
             'held_width_mm':lift['jaw_width_mm'],'park':finish['park'],
             'return_completed':finish['back']['completed'],'final_grid_complete':final['complete'],
             'source_open':after['open'],'destination_open':dest['open'],
             'verification':'Reviewed post-release wrist, phone5 close-up and final full5x16 overlay: upright tube in1,0;4,0 empty. Loose deck tube displaced, fallen1211-0131-1.'}
        for name,path in cfg.get('evidence_images',{}).items():shutil.copy(path,output/(name+Path(path).suffix))
        return out
    if phase == 'lower_tip':
        arm=t.Arm(cfg['arm']);up=t.grip_cap._up(arm)
        t.routes.MARKS=Path(cfg['run'])/'marks';t.routes.ROUTES=Path(cfg['run'])/'routes'
        route=t.routes.save_trip(arm.name,cfg['rack'],'above_deck','extracted',by='labowner',fk=arm.fk,note='Measured extraction and carry before supported insertion') if not dry_run else None
        out=t.execute(dict(cfg,delta_m=(-up*cfg['descent_m']).tolist()),'correct',output,dry_run)
        out['route']=route;return out
    if phase == 'select_carry':
        g=json.loads(Path(cfg['placement_path']).read_text())['grid'];offset=cfg['grid_origin_row_col']
        lookup=lambda index:next(s['centre_m'] for s in g['sites'] if [s['row']+offset[0],s['col']+offset[1]]==index)
        cfg.update(source_m=lookup(cfg['source_site']),destination_m=lookup(cfg['destination_row_col']))
        t.save(Path(cfg['run'])/'config.json',cfg)
        return {'source_m':cfg['source_m'],'destination_m':cfg['destination_m'],'native_origin_in_full_rack':offset,'provenance':'Current grid overlay reviewed against the full rack corners; omitted nearest long-side row.'}
    if phase == 'plane_aim':
        arm=t.Arm(cfg['arm']);up=t.grip_cap._up(arm)
        height=float(np.dot(cfg['rim_m'],up)-arm.profile['frame']['table_up_m'])
        frames=t.tic.scene(['phone5'])
        seen=t.tic.point_on_table(arm.name,'phone5',cfg['plane_tip_pick'],height,frame=frames['phone5'],scale=1.)
        delta=np.array(cfg['rim_m'])-seen['point_m'];delta-=up*np.dot(delta,up)
        return {'seen':seen,'delta_m':delta,'assumption':'Reviewed closed fingertip at the tube rim height in phone5; plane-based lateral correction hypothesis, not calibration.'}
    if phase == 'select':
        m=json.loads(Path(cfg['measurement_path']).read_text());g=m['corner_addressed_grid']
        lookup=lambda index:next(s['centre_m'] for s in g['sites'] if [s['row'],s['col']]==index)
        cfg.update(source_m=lookup(cfg['source_site']),destination_m=lookup(cfg['destination_row_col']),rim_m=m['reviewed_source']['axis_measurements']['phone5']['rim_m'])
        t.save(Path(cfg['run'])/'config.json',cfg)
        return {'source':cfg['source_site'],'destination':cfg['destination_row_col'],'reach':t.reach.where(cfg['arm'],cfg['rim_m'])}
    if phase == 'prepare_source':
        out=t.execute(cfg,'orient_source',output,dry_run)
        if not dry_run:out['aim']=execute(cfg,'aim_eye',output,dry_run)
        return out
    if phase == 'review_measure':
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'purple_transfer_20261211'))
        import review_measurement
        review_measurement.run(cfg,output)
        return json.loads((output/'report.json').read_text())
    if phase == 'clear_measure':
        out={'park':t.execute(cfg,'park',output,dry_run)}
        out.update(t.measure(cfg,output));return out
    if phase == 'rack_finish':
        out={'retreat':t.execute(cfg,'retreat',output,dry_run)}
        out.update(t.measure(cfg,output));return out
    if phase in ('rack_lower','rack_push'):
        arm=t.Arm(cfg['arm']);up=t.grip_cap._up(arm)
        cfg=dict(cfg,delta_m=(-up*cfg['hover_m'] if phase=='rack_lower' else np.array(cfg['push_direction'])*cfg['push_m']).tolist())
        return t.execute(cfg,'correct',output,dry_run)
    if phase == 'plan_rack':
        g=json.loads(Path(cfg['grid_path']).read_text());up=np.array(g['up'])
        site=lambda r,c:np.array(next(s['centre_m'] for s in g['sites'] if s['row']==r and s['col']==c))
        along=site(2,15)-site(2,14);along/=np.linalg.norm(along)
        point=site(2,15)+along*cfg['end_offset_m']-up*cfg['below_deck_m']
        cfg.update(rack_contact_m=point.tolist(),rim_m=point.tolist(),push_direction=(-along).tolist())
        t.save(Path(cfg['run'])/'config.json',cfg)
        return {'contact_m':point,'push_direction':-along,'reach':t.reach.where(cfg['arm'],point,cfg['lean_deg'])}
    if phase == 'grid':
        g=t.rack_holes.grid(cfg['rows'],cfg['cols'],cfg['arm'],cfg['rack'],cameras=cfg['cameras'])
        t.save(output/'grid.json',g)
        return {'grid':g,'reach':{f"{s['row']},{s['col']}":t.reach.where(cfg['arm'],s['centre_m']) for s in g.get('sites',[]) if s['col'] in (0,cfg['cols']-1)}}
    if phase == 'aim_eye':
        arm=t.Arm(cfg['arm'])
        aim=t.tic.toward_by_eye(arm,cfg['rim_m'],cameras=cfg['cameras'],save_to=output/'eye')
        t.save(output/'aim.json',aim)
        return aim
    if phase == 'rack_approach':
        arm=t.Arm(cfg['arm']); up=t.grip_cap._up(arm)
        point=np.array(cfg['rack_contact_m'])
        axis=t.grip_cap.pointing(arm,point,cfg.get('lean_deg',0))
        tip=float(arm.profile['tool']['jaw_tip_link6_m'][2])
        goal=point+up*cfg['hover_m']-axis*tip
        result={'goal_m':goal,'reach':t.reach.where(arm.name,point)}
        if not dry_run:
            result['close']=arm.grip(0)
            result['move']=t.grip_cap._to(arm,goal,pointing=axis)
            result['after']=arm.state()
        return result
    return t.execute(cfg,phase,output,dry_run)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True)
    p.add_argument('--phase',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    out=execute(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
    t.save(a.output/'report.json',out);t.print_phase_receipt(out,a.output)
