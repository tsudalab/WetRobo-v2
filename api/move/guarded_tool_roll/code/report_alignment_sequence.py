"""Publish actual reverse-roll and pointing checkpoints, checked 2026-10-12.

Offline only. The animation contains captured photographs, not simulated movement.
Orientation errors combine measured joint FK with the manually annotated flask
axis, so they are estimates rather than independent image metrology.
"""
import argparse
import json
from pathlib import Path
import shutil
import time
import numpy as np
from PIL import Image,ImageDraw,ImageFont


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--after-descent-views',type=Path)
    a=p.parse_args();root=a.run_dir
    read=lambda rel:json.loads((root/rel).read_text())
    first=read('trial/report.json');extra=read('additional_roll/report.json')
    tilt=read('tilt_execute/report.json');final=read('after_tilt/report.json')
    cumulative=float(np.degrees(final['after']['q_rad'][5]-first['before']['q_rad'][5]))
    motion=extra.get('motion') or extra['refusal_report']
    rows=[json.loads(line) for segment in motion['segments'] for line in Path(segment['stream']['log']).read_text().splitlines()]
    peak=max(abs(row['torque_Nm'][5]) for row in rows if 'torque_Nm' in row)
    result={'cumulative_retained_roll_deg':cumulative,'first':read('published.json'),
            'additional_roll':{'requested_deg':extra['selected_angle_deg'],
              'retained_deg':float(np.degrees(read('after_additional/report.json')['after']['q_rad'][5]-extra['before']['q_rad'][5])),
              'failed_criteria':motion.get('failed_criteria',[]),'peak_q6_torque_Nm':peak,
              'native_faults':[r for r in rows if r.get('phase')=='fault'],
              'profile_restored':extra['profile_restored']},
            'pointing_motion':tilt.get('motion'),'alignment':tilt['after_alignment'],
            'jaw_drift_m':tilt['jaw_drift_m'],'final_state':final['after'],'grasp_completed':False,
            'interpretation':'FK plus manually annotated planar flask direction; not independent visual orientation measurement. Flask remains on table.'}
    frames=[];font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22)
    checkpoints=[(read(folder+'/report.json'),label) for folder,label in [('pretrial','開始前'),('after','逆回転 約44.50°'),('after_additional','逆回転 合計約58.53°'),('after_tilt','手首の傾きも調整後')]]
    if a.after_descent_views:
        descent=json.loads(a.after_descent_views.read_text())
        checkpoints.append((descent,'下降途中で追従停止・指は開いたまま'))
        result['post_descent_state']=descent['after']
        result['alignment_estimate_phase']='hover before descent, not post-contact target orientation'
    for view,label in checkpoints:
        src=next(f['image'] for f in view['frames'] if f['camera']=='side')
        photo=Image.open(src).convert('RGB');canvas=Image.new('RGB',(photo.width,photo.height+80),'white')
        canvas.paste(photo,(0,80));draw=ImageDraw.Draw(canvas)
        draw.text((12,5),f'実写{len(checkpoints)}枚の比較（連続動画ではありません）',fill='black',font=font)
        draw.text((12,40),label+' / フラスコは机上',fill='black',font=font);frames.append(canvas)
    gif=root/'alignment_checkpoints.gif';frames[0].save(gif,save_all=True,append_images=frames[1:],duration=1600,loop=0)
    dest=a.hub_root/'state/analysis/labowner';name=f'alignment-checkpoints-{time.time_ns()}.gif';shutil.copy2(gif,dest/name)
    monitor=json.loads((a.hub_root/'registry/site.json').read_text())['monitor_url']
    result['animation_url']=f'{monitor}/analysis/labowner/{name}'
    (root/'alignment_sequence.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
