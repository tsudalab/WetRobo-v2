"""Audit actual multi-segment roll correction and retained feedback, 2026-10-12.

Only reads saved robot logs and photos. Publishes actual feedback plots and a
two-still GIF explicitly labelled as such; never synthesizes robot movement.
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
    p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--hub-root',type=Path,required=True)
    a=p.parse_args();run=a.run_dir
    record=json.loads((run/'alignment_execute/report.json').read_text())
    result=record.get('motion') or record['refusal_report']
    end=json.loads((run/'alignment_after/report.json').read_text())
    qstart=np.array(record['before']['q_rad']);final=np.array(end['after']['q_rad'])
    first_time=None;segments=[];all_tau=[];faults=[];strikes=[]
    fig,axes=plt.subplots(2,1,figsize=(11,7),sharex=True)
    for i,segment in enumerate(result['segments']):
        path=Path(segment['stream']['log']);rows=[json.loads(x) for x in path.read_text().splitlines()]
        samples=[r for r in rows if 'q' in r and 'command' in r and 'torque_Nm' in r]
        timestamps=np.array([r['unix_s'] for r in samples])
        if first_time is None:first_time=timestamps[0]
        elapsed=timestamps-first_time
        q=np.array([r['q'] for r in samples]);command=np.array([r['command'] for r in samples])
        tau=np.array([r['torque_Nm'] for r in samples]);all_tau.extend(tau)
        axes[0].plot(elapsed,np.degrees(command[:,5]-qstart[5]),'--',label=f'Command {i+1}')
        axes[0].plot(elapsed,np.degrees(q[:,5]-qstart[5]),label=f'Measured {i+1}')
        axes[1].plot(elapsed,tau[:,5],label=f'Segment {i+1}')
        faults.extend(r for r in rows if r.get('phase')=='fault')
        strikes.extend(r.get('torque_strikes',0) for r in rows)
        segments.append({'log':str(path),'response_deg':float(np.degrees(segment['joint6_response_rad'])),
                         'residual_deg':float(np.degrees(segment['joint6_residual_rad'])),
                         'failed_criteria':segment['failed_criteria'],
                         'peak_abs_torque_Nm':np.max(abs(tau),axis=0).tolist()})
    after_time=max(f['frame_unix_s'] for f in end['frames'])-first_time
    retained=float(np.degrees(final[5]-qstart[5]))
    axes[0].scatter([after_time],[retained],color='black',label='Later retained angle',zorder=5)
    axes[0].set_ylabel('Joint 6 change (degrees)');axes[0].legend();axes[0].grid()
    axes[1].set_ylabel('Joint 6 torque (Nm)');axes[1].set_xlabel('Seconds since first segment baseline');axes[1].grid()
    fig.suptitle('Actual internal correction: underreach followed by insufficient progress')
    fig.tight_layout();plot=run/'feedback_actual.png';fig.savefig(plot,dpi=150);plt.close(fig)
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22);frames=[]
    for folder,label in [('selfcorrect_views','補正APIの呼び出し前'),('alignment_after','進展不足で停止後')]:
        views=json.loads((run/folder/'report.json').read_text())
        image=Image.open(next(x['image'] for x in views['frames'] if x['camera']=='side')).convert('RGB')
        canvas=Image.new('RGB',(image.width,image.height+80),'white');canvas.paste(image,(0,80))
        draw=ImageDraw.Draw(canvas);draw.text((15,5),'実写2枚の比較：連続動画ではありません',font=font,fill='black')
        draw.text((15,40),f'{label} / 保持された回転 {retained:.2f}°、把持未達',font=font,fill='black');frames.append(canvas)
    gif=run/'feedback_before_after.gif';frames[0].save(gif,save_all=True,append_images=frames[1:],duration=1800,loop=0)
    dest=a.hub_root/'state/analysis/labowner';monitor=json.loads((a.hub_root/'registry/site.json').read_text())['monitor_url']
    urls={}
    for path in (plot,gif):
        name=f'roll-feedback-{time.time_ns()}-{path.name}';shutil.copy2(path,dest/name)
        urls[path.stem]=f'{monitor}/analysis/labowner/{name}'
    summary={'selected_angle_deg':record['selected_angle_deg'],'segments':segments,
             'retained_angle_deg':retained,'retained_q_rad':final.tolist(),
             'other_joint_max_change_rad':float(max(abs(final[:5]-qstart[:5]))),
             'max_torque_strikes':max(strikes),'native_faults':faults,
             'peak_abs_torque_Nm':np.max(abs(np.array(all_tau)),axis=0).tolist(),
             'api_failed_criteria':result['failed_criteria'],'profile_restored':record['profile_restored'],
             'selfcorrection_success_scope':'First underreach automatically followed by measured-start recalculation; complete alignment failed on second segment insufficient progress.',
             'urls':urls,'grasp_success':False}
    (run/'feedback_summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))


if __name__=='__main__':main()
