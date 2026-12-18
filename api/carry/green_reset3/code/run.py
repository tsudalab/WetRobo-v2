"""Green reset3: reuse the measured green_reset2 phases with current hub APIs.

Reuse audit 2026-12-11: green_reset2 supplies near-rim grasp and placement;
its workspace dependency supplies the missing upstream placement adapter.
All motion remains in the current hub right_capped_tube, with public receipts.
Run inputs and image selections are measurements or labelled hypotheses.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import numpy as np

unit = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('green_reset2', unit/'green_reset2/run.py')
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)

def predict_held(cfg, out):
    """Display a rigid attachment hypothesis from measured source and arm poses."""
    from PIL import Image, ImageDraw
    from hub.clearance import jaw_point
    arm=previous.purple.Arm(cfg['arm'],token=cfg['token'])
    source=json.loads(Path(cfg['source_report']).read_text())
    grasp=json.loads(Path(cfg['grasp_report']).read_text())
    before=arm._fk_pose(np.array(grasp['after']['q_rad'])).rotation().as_matrix()
    now=arm._fk_pose(arm.q()).rotation().as_matrix()
    jaw=np.array(jaw_point(arm)['jaw_point_m'])
    points={k:jaw+now@before.T@(np.array(v['point_m'])-grasp['geometry']['jaw_point_m']) for k,v in source['points'].items()}
    out.mkdir(parents=True,exist_ok=True)
    frames=previous.tic.scene(cfg['cameras'])
    for camera,frame in frames.items():
        im=Image.fromarray(frame.rgb).rotate(-previous.tic._rotation(camera),expand=True);draw=ImageDraw.Draw(im)
        for name,point in points.items():
            uv=previous.tic.project(previous.tic.transform(camera,arm.name),frame,point)
            xy=np.array(previous.tic.to_upright(camera,frame,*uv,scale=1.))*im.size
            x,y=xy;draw.ellipse((x-5,y-5,x+5,y+5),outline='red',width=2);draw.text((x+6,y),name,fill='red')
        im.save(out/f'{camera}.png')
    rep={'predicted':points,'height_m':{k:float(v@(-arm.down_axis())-arm.profile['frame']['table_up_m']) for k,v in points.items()},'note':'Rigid attachment hypothesis; inspect actual tube, not a fresh endpoint measurement.'}
    previous.purple.save(out/'report.json',rep)
    print(json.dumps(rep,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))

def roll_and_record(cfg, out, dry=False):
    """Call the public mounted-axis roll API; reviewedPhase captures the result.

    Reuse audit 2026-12-11: find_api for roll_tool_by plus snapshot_all found
    no combined entry. This adds no controller or motion checks.
    """
    arm=previous.purple.Arm(cfg['arm'],token=cfg['token'])
    out.mkdir(parents=True,exist_ok=True)
    report={'before':arm.state()}
    previous.purple.save(out/'report.json',report)
    try:
        if dry:
            report['roll']=arm.plan_tool_roll(cfg['roll_deg'],camera=cfg['source_camera'])
        elif cfg.get('continuous_roll'):
            report['roll']=arm.roll_tool_continuous(cfg['roll_deg'],camera=cfg['source_camera'],duration_s=cfg.get('duration_s',5))
        else:
            report['roll']=arm.roll_tool_by(cfg['roll_deg'],camera=cfg['source_camera'])
    except Exception as exc:
        report['error']=str(exc)
        report['receipt']=getattr(exc,'report',None)
    report['after']=arm.state()
    previous.purple.save(out/'report.json',report)
    print(json.dumps(report,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)),flush=True)

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--phase',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    cfg=json.loads(a.config.read_text())
    if a.phase=='predict_held': predict_held(cfg,a.output)
    elif a.phase=='roll': roll_and_record(cfg,a.output,a.dry_run)
    else: previous.run(cfg,a.phase,a.output,a.dry_run)
