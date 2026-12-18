"""Adapt the proven near-rim microtube method to runtime arm, camera and rack.

Reuse audit 2026-12-11: imports purple_reset_codex_0400's grasp target and
offset phases, green_reset_codex_0415's measured placement phases, and hub
right_capped_tube. No duplicated motion implementation or additional guards.
Physical validation is recorded per phase in this folder.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import numpy as np

UNIT=Path(__file__).resolve().parents[1]
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result
purple=module('purple_near_rim',UNIT/'purple_reset_codex_0400/run.py')
green=module('green_phase',UNIT/'green_reset_codex_0415/run.py')
right=purple.right;tic=purple.tic;racks=purple.rack_holes

def run(cfg,phase,out,dry=False):
    out.mkdir(parents=True,exist_ok=True)
    if phase=='measure':
        from PIL import Image,ImageDraw
        frames=tic.scene([cfg['source_camera']]);frame=frames[cfg['source_camera']]
        pts={k:tic.point_on_table(cfg['arm'],cfg['source_camera'],v['pixel'],v['height_m'],frame=frame,scale=1.) for k,v in cfg['picks'].items()}
        arm=purple.Arm(cfg['arm'],token=cfg['token']);up=-arm.down_axis()
        a=np.array(pts['rim']['point_m']);b=np.array(pts['bottom']['point_m'])
        jaw=purple.lying_grasp_goal(a,b,up,arm.profile['frame']['table_up_m'],cfg['jaw_height_m'],cfg.get('grasp_fraction',purple.NEAR_RIM_GRASP_FRACTION))
        cfg.update(cap_m=jaw.tolist(),body_direction=(b-a).tolist())
        purple.save(Path(cfg['run'])/'config.json',cfg)
        im=Image.fromarray(frame.rgb).rotate(-tic._rotation(cfg['source_camera']),expand=True);d=ImageDraw.Draw(im)
        for k,v in cfg['picks'].items():
            x,y=np.array(v['pixel'])*im.size;d.ellipse((x-4,y-4,x+4,y+4),outline='red',width=2);d.text((x+6,y),k,fill='red')
        im.save(out/'selected.png')
        rep={'points':pts,'jaw_goal_m':jaw,'length_m':np.linalg.norm(b-a),'height_note':'Endpoint and jaw heights are hypotheses from this image.'}
    elif phase in ('grid','reviewed_held','place_landmark','place_from_tip','table_transfer','align_jaw','aim'):
        rep=green.run(cfg,phase,out/'phase',dry)
    elif phase=='preview_yaws':
        rep={'candidates':right.preview_yaws(cfg,out/'candidates')}
    elif phase in ('offset','grid_offset','state'):
        purple.run(cfg,phase,out,dry);return
    else:
        rep=right.run(cfg,phase,out/'phase',dry)
    purple.save(out/'report.json',rep)
    print(json.dumps(purple.compact_result(rep,out/'report.json'),default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--phase',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    run(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
