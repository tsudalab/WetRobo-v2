"""Collect independent stationary frames for transparent-face depth stability, 2026-10-18. No motion."""
import argparse,json,subprocess,sys,time
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','selection','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--frames',type=int,default=5);a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from settling import wait_capture
from empirical_motion import save_observation
arm=Arm('arm1');a.output.mkdir(parents=True,exist_ok=False);reports=[]
for i in range(a.frames):
 before=arm.state();frame,gate=wait_capture(arm,'side',after_s=time.time());obs=a.output/f'frame{i}';save_observation(arm,'side',obs,a.hub_root,frame,gate,before,arm.state())
 result=a.output/f'plane{i}';r=subprocess.run([sys.executable,str(Path(__file__).with_name('measure_body_plane.py')),'--hub-root',str(a.hub_root),'--observation',str(obs),'--selection',str(a.selection),'--output',str(result)],capture_output=True,text=True)
 if r.returncode:reports.append(dict(frame=i,error=r.stderr))
 else:
  row=json.loads((result/'report.json').read_text());reports.append(dict(frame=i,report=str(result/'report.json'),rms_m=row['rms_m'],inliers=row['inliers'],center=row['base_front_mid_robot_m'],axis=row['body_axis_robot'],depth_range=row['depth_range_m']))
 print(json.dumps(reports[-1]),flush=True)
(a.output/'summary.json').write_text(json.dumps(reports,indent=2)+'\n')
