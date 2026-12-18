"""Publish measured wrist trial and two actual still checkpoints, 2026-10-12.

Offline report only. The GIF alternates saved photos, never interpolates movement.
Encoder changes are independent of whether the visual change is resolvable.
"""
import argparse
import json
from pathlib import Path
import shutil
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--member', default='labowner')
    a=p.parse_args();run=a.run_dir
    trial=json.loads((run/'trial/report.json').read_text())
    refusal=trial.get('refusal_report', {})
    motion=trial.get('result') or trial.get('motion') or refusal
    logs=[Path(segment['stream']['log']) for segment in motion['segments']]
    rows=[json.loads(line) for log in logs for line in log.read_text().splitlines()]
    later=json.loads((run/'after/report.json').read_text())
    retained=np.array(later['after']['q_rad'])-np.array(trial['before']['q_rad'])
    retained_deg=float(np.degrees(retained[5]))
    samples=[r for r in rows if 'q' in r and 'command' in r and 'torque_Nm' in r]
    elapsed=np.array([r['unix_s'] for r in samples]);elapsed-=elapsed[0]
    q=np.array([r['q'] for r in samples]);commands=np.array([r['command'] for r in samples])
    torque=np.array([r['torque_Nm'] for r in samples])
    peak=np.max(abs(torque),axis=0)
    gaps=np.r_[False,np.diff(elapsed)>.2]
    plotted_q=np.degrees(q[:,5]-q[0,5]);plotted_command=np.degrees(commands[:,5]-q[0,5])
    plotted_torque=torque[:,5].copy()
    for values in (plotted_q,plotted_command,plotted_torque):values[gaps]=np.nan
    fig, axes=plt.subplots(2,1,figsize=(10,6),sharex=True)
    axes[0].plot(elapsed,plotted_command,label='command')
    axes[0].plot(elapsed,plotted_q,label='measured joint 6')
    axes[0].set_ylabel('Wrist rotation (degrees)');axes[0].legend();axes[0].grid()
    axes[1].plot(elapsed,plotted_torque);axes[1].set_ylabel('Joint 6 torque (Nm)')
    axes[1].set_xlabel('Seconds since first monitored sample');axes[1].grid()
    fig.suptitle('Actual robot feedback: one bounded wrist-roll trial')
    fig.tight_layout();plot=run/'measured_response.png';fig.savefig(plot,dpi=150);plt.close(fig)
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22)
    frames=[]
    for directory,label in [('pretrial','試行前'),('after','試行後')]:
        report=json.loads((run/directory/'report.json').read_text())
        photo=Image.open(next(f['image'] for f in report['frames'] if f['camera']=='side')).convert('RGB')
        canvas=Image.new('RGB',(photo.width,photo.height+80),'white');canvas.paste(photo,(0,80))
        draw=ImageDraw.Draw(canvas)
        draw.text((15,5),'実写2枚の比較：連続動画ではありません',font=font,fill='black')
        draw.text((15,40),f'{label} / 保持された回転 {retained_deg:+.2f}°・フラスコは机上',font=font,fill='black')
        frames.append(canvas)
    gif=run/'before_after.gif'
    frames[0].save(gif,save_all=True,append_images=frames[1:],duration=1800,loop=0)
    dest=a.hub_root/'state/analysis'/a.member;dest.mkdir(parents=True,exist_ok=True)
    monitor=json.loads((a.hub_root/'registry/site.json').read_text())['monitor_url']
    urls={}
    for path in (plot,gif):
        name=f'roll-trial-{time.time_ns()}-{path.name}';shutil.copy2(path,dest/name)
        urls[path.stem]=f'{monitor}/analysis/{a.member}/{name}'
    result={'trial':str(run/'trial/report.json'),'motion_logs':[str(log) for log in logs],'urls':urls,
            'peak_abs_torque_Nm':peak.tolist(),'max_torque_strikes':max(r.get('torque_strikes',0) for r in rows),
            'native_faults':[r for r in rows if r.get('phase')=='fault'],
            'retained_joint_delta_rad':retained.tolist(), 'retained_angle_deg':retained_deg,
            'requested_angle_deg':trial['selected_angle_deg'] if 'selected_angle_deg' in trial else float(np.degrees(trial['angle_rad'])),
            'correction_count':len(motion.get('corrections',[])),
            'failed_criteria':motion.get('failed_criteria',[]),
            'profile_restored':trial['profile_restored'],
            'api_endpoint_precision_passed':trial.get('response_validated',motion.get('ok',False)),
            'note':'Actual encoder response, unchanged native guards. Includes every recorded internal correction. Two stills do not independently measure rotation or establish a mechanical limit.'}
    (run/'published.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
