"""Capture -> explicit image review -> public rotation -> capture, 2026-10-23.

One persistent result contains all phases. The caller reviews each image and
supplies a callback; CLI uses a bound review file while the process waits.
Images are never silently treated as reviewed merely because capture succeeded.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from verify_rotation import save


def run_trial(config,angle_deg,output,reviewer):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,config['hub_root'])
    from hub.multiview import snapshot_all
    report=dict(kind='reviewed_continuous_wrist_trial',angle_deg=angle_deg,stages=[],started_s=time.time())
    def persist():save(output/'report.json',report)
    try:
        views=snapshot_all(arm=config['arm'],cameras=config['cameras'],output=output/'before')
        report['stages'].append(dict(stage='capture',status='complete',views=views))
        report['status']='awaiting_image_review';persist()
        review=reviewer(views,output)
        expected=views['snapshot']['source']
        cameras={f['camera'] for f in views['frames']}
        if (review.get('observation')!=expected or set(review.get('cameras',[]))!=cameras
                or not review.get('empty_gripper') or not review.get('free_rotation_region')
                or not str(review.get('reviewer','')).strip() or not str(review.get('notes','')).strip()):
            raise RuntimeError('Explicit bound all-camera empty-hand review required')
        report['stages'].append(dict(stage='image_review',status='accepted',review=review));persist()
        command=[sys.executable,str(Path(__file__).with_name('verify_rotation.py')),'roll',
                 '--hub-root',config['hub_root'],'--arm',config['arm'],'--camera',config['camera'],
                 '--duration-s',str(config['duration_s']),'--continuous','--angle-deg',str(angle_deg),
                 '--reviewed-views',expected,'--output',str(output/'motion')]
        if 'tolerance_deg' in config:
            command+=['--tolerance-deg',str(config['tolerance_deg']),'--endpoint-review',config.get('endpoint_review','')]
        report['status']='executing';persist()
        result=subprocess.run(command,text=True,capture_output=True)
        (output/'motion.stdout.log').write_text(result.stdout)
        (output/'motion.stderr.log').write_text(result.stderr)
        if not (output/'motion/report.json').is_file():
            raise RuntimeError(f'Rotation adapter exited {result.returncode} before receipt: {result.stderr[-2000:]}')
        motion=json.loads((output/'motion/report.json').read_text())
        measured=motion.get('result') or motion.get('refusal',{})
        report['stages'].append(dict(stage='rotation',status='reached' if measured.get('reached') else 'incomplete',
                                    returncode=result.returncode,result=motion))
        report.update(status='reached' if measured.get('reached') else 'incomplete',
                      achieved_angle_deg=measured.get('achieved_angle_deg'),
                      remaining_angle_deg=measured.get('remaining_angle_deg'),
                      snapshot=motion.get('views',{}).get('snapshot'),
                      error=motion.get('error'),trajectory=measured.get('trajectory'),timings_s=measured.get('timings_s'))
    except BaseException as exc:
        report.update(status='failed',error=str(exc))
    finally:
        report['finished_s']=time.time();persist()
    return report


def file_reviewer(views,output):
    print(json.dumps(dict(status='awaiting_image_review',snapshot=views['snapshot'],
                          observation=views['snapshot']['source'],review_file=str(output/'review.json'))),flush=True)
    end=time.monotonic()+240
    while time.monotonic()<end:
        path=output/'review.json'
        if path.is_file():return json.loads(path.read_text())
        time.sleep(.5)
    raise TimeoutError('No bound image review; no motion dispatched')


def main(default_config=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,default=default_config,required=default_config is None)
    p.add_argument('--angle-deg',required=True,type=float);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();r=run_trial(json.loads(a.config.read_text()),a.angle_deg,a.output,file_reviewer)
    print(json.dumps({k:v for k,v in r.items() if k!='stages'}),flush=True)
    if r['status']!='reached':raise SystemExit(1)


if __name__=='__main__':main()
