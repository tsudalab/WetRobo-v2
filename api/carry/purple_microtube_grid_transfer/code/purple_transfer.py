"""Purple-run adapter composing existing grid-transfer preparation and grip.

Reuse: microtube_grid_transfer.execute owns all motion, grip_cap owns closing,
reviewed_phase.js owns camera handoffs. This adapter only sequences preparation
and grip and prints compact receipts. No thresholds or motion policy are added.
"""
import argparse
import json
import sys
import importlib.util
import pickle
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
ROOT = next(p for p in Path(__file__).resolve().parents if (p/'hub/motion.py').exists())
sys.path.insert(0,str(ROOT))
# The operator requested the hub units; the simultaneous green run selects
# workspace units, whose rack_holes currently predates grid(). Bind our imports
# explicitly without changing that run's files or module selection.
for name, unit in [('tip_in_cameras','see/tip-in-cameras'),('rack_holes','see/rack-holes'),
                   ('top_down_reach','move/top-down-reach'),('grip_cap','cap/grip-cap-from-above')]:
    spec=importlib.util.spec_from_file_location(name,ROOT/'api'/unit/(name+'.py'))
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
import microtube_grid_transfer as transfer

def run(config, phase, output, dry_run=False):
    output.mkdir(parents=True,exist_ok=True)
    phases={'prepare_grip':['orient_source','grip'],'park_measure':['park','measure'],
            'observed_approach':['capture_background','orient_source'],
            'empty_finish':['retreat','park']}.get(phase,[phase])
    results={}
    for step in phases:
        folder=output/step;folder.mkdir(exist_ok=True)
        if step=='capture_background':
            frames=transfer.tic.scene(config['cameras'])
            with (Path(config['run'])/'background.pkl').open('wb') as f: pickle.dump(frames,f)
            result={'cameras':list(frames),'motion_commanded':False}
        elif step=='finish_grip_at_goal':
            arm=transfer.Arm(config['arm'])
            approach=json.loads(Path(config['grip_review_receipt']).read_text())['approach']
            goal=approach['plan']['waypoints_m'][-1]
            result={'goal_m':goal,'reach':transfer.reach.where(arm.name,config['rim_m'])}
            if not dry_run:
                result['move']=transfer.grip_cap._to(arm,goal,pointing=arm.tool_axis())
                transfer.save(folder/'before_close.json',result)
                print('REVIEW before_close',flush=True)
                if input().strip()=='continue':
                    result['grip']=transfer.grip_cap.close_reviewed(arm)
                    transfer.save(Path(config['run'])/'grasp_pose.json',
                        {'ee_m':arm.ee(),'axis':arm.tool_axis(),'width_mm':result['grip']['closed_mm']})
                result['after']=arm.state()
        else:
            result=transfer.execute(config,step,folder,dry_run)
        transfer.save(folder/'report.json',result)
        results[step]=result
    transfer.save(output/'report.json',results)
    print(json.dumps({'report':str(output/'report.json'), 'phases':phases,
        'measurements':{step:{k:v for k,v in result.items() if k in
            ('grip','reach','jaw_width_mm','displacement_m','park','release','after')}
            for step,result in results.items()}},default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--phase',required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args();run(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
