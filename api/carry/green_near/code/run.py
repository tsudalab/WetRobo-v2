"""Measured rack relocation, extending purple2's supported push phases.

Reuse: purple2/run.py, microtube_grid_transfer, rack_holes and top_down_reach.
Runtime grid and reviewed edge select the push; no positions or guards added.
First physical trial: 2026-12-11, results under green_near.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import numpy as np

spec = importlib.util.spec_from_file_location('rack_push', Path(__file__).resolve().parent.parent/'purple2_transfer_20261211/run.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

def execute(cfg, phase, out, dry_run=False):
    if phase == 'park_table':
        return {name:p.execute(dict(cfg,arm=name),'park',out,dry_run) for name in cfg['finish_arms']}
    if phase == 'side_reseat':
        arm=p.t.Arm(cfg['arm']);up=p.t.grip_cap._up(arm)
        outward=-np.array(cfg['push_direction'])*cfg['relief_m']
        relief=p.execute(dict(cfg,delta_m=outward.tolist()),'correct',out,dry_run)
        lower=p.execute(dict(cfg,delta_m=(-up*cfg['reseat_down_m']).tolist()),'correct',out,dry_run)
        return {'relief':relief,'lower':lower}
    if phase == 'plan_vector':
        g=json.loads(Path(cfg['grid_path']).read_text());up=np.array(g['up']);up/=np.linalg.norm(up)
        site=lambda r,c:np.array(next(s['centre_m'] for s in g['sites'] if (s['row'],s['col'])==(r,c)))
        along=site(2,15)-site(2,14);along/=np.linalg.norm(along)
        point=site(2,15)+along*cfg['end_offset_m']-up*cfg['below_deck_m']
        delta=np.array(cfg['relocation_delta_m']);direction=delta/np.linalg.norm(delta)
        cfg.update(rack_contact_m=point.tolist(),rim_m=point.tolist(),push_direction=direction.tolist())
        p.t.save(Path(cfg['run'])/'config.json',cfg)
        radii=[p.t.reach.where('arm3',np.array(s['centre_m'])+delta)['radius_m'] for s in g['sites']]
        return {'contact_m':point,'push_direction':direction,'translation_hypothesis_range_m':[min(radii),max(radii)]}
    if phase == 'engage':
        aim=json.loads(Path(cfg['aim_path']).read_text())
        if cfg.get('combined_engage'):
            arm=p.t.Arm(cfg['arm']);up=p.t.grip_cap._up(arm)
            delta=np.array(aim['step_m'])-up*cfg['hover_m']
            return p.execute(dict(cfg,delta_m=delta.tolist()),'correct',out,dry_run)
        correction=p.execute(dict(cfg,delta_m=aim['step_m']),'correct',out,dry_run)
        lower=p.execute(cfg,'rack_lower',out,dry_run)
        return {'correction':correction,'lower':lower}
    if phase == 'plan_edge':
        g=json.loads(Path(cfg['grid_path']).read_text())
        sites=lambda r,c:np.array(next(s['centre_m'] for s in g['sites'] if (s['row'],s['col'])==(r,c)))
        edge=cfg['edge_row']; col=cfg['edge_col']
        across=sites(4,col)-sites(0,col); across/=np.linalg.norm(across)
        outward=across if edge==4 else -across
        point=sites(edge,col)+outward*cfg['edge_offset_m']-np.array(g['up'])*cfg['below_deck_m']
        cfg.update(rack_contact_m=point.tolist(),rim_m=point.tolist(),push_direction=(-outward).tolist())
        p.t.save(Path(cfg['run'])/'config.json',cfg)
        radii=[p.t.reach.where('arm3',s['centre_m'])['radius_m'] for s in g['sites']]
        return {'contact_m':point,'push_direction':-outward,'range_m':[min(radii),max(radii)],'reach':p.t.reach.where(cfg['arm'],point,cfg['lean_deg'])}
    result=p.execute(cfg,phase,out,dry_run)
    if 'grid' in result:
        radii=[p.t.reach.where('arm3',s['centre_m'])['radius_m'] for s in result['grid'].get('sites',[])]
        result['range_m']=[min(radii),max(radii)] if radii else None
    return result

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--config',type=Path,required=True);a.add_argument('--phase',required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--dry-run',action='store_true');a=a.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    result=execute(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
    p.t.save(a.output/'report.json',result)
    p.t.print_phase_receipt({k:v for k,v in result.items() if k not in ('reach','reach_by_site')},a.output)
    print(json.dumps({k:result[k] for k in ('range_m','contact_m','push_direction','reach') if k in result},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
