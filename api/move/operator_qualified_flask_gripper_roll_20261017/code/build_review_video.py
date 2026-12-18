"""Render actual side-camera checkpoints with English captions, 2026-10-17.

This is a labelled still-frame review, explicitly not continuous motion footage.
No generated scene imagery or interpolated robot motion. Preserves manifest.
"""
import argparse,json,subprocess
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True)
a=p.parse_args();out=a.run/'video';out.mkdir(exist_ok=True)
steps=[('grasp_base','After wrist roll: empty hand'),('corrected_hover/observation','Image correction toward the cap'),
 ('corrected_grasp/observation','Pre-grasp alignment'),('held_candidate','Closed on cap: holding candidate'),
 ('lifted','Flask lifted from table'),('payload_raise/observation','Further upward carry'),
 ('return_lower1/observation','Stack route blocked: return to table'),('return_lower2/observation','Controlled descent'),
 ('return_lower3/observation','Original support reached'),('table_release/observation','Gripper opened over table'),
 ('final_empty_retreat/observation','Empty hand clear; flask remains on table')]
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',22);manifest=[]
for i,(folder,label) in enumerate(steps):
    source=a.run/folder;record=json.loads((source/'report.json').read_text())
    im=Image.open(source/'upright.png').convert('RGB');canvas=Image.new('RGB',(960,800),'white');canvas.paste(im,(0,80))
    draw=ImageDraw.Draw(canvas);draw.text((12,8),label,font=font,fill='black')
    draw.text((12,42),'Actual checkpoints | Side camera only | Not continuous video',font=font,fill='black')
    canvas.save(out/f'{i:03}.png');manifest.append(dict(index=i,image=str(source/'upright.png'),caption=label,frame_s=record['frame_s']))
(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
subprocess.run(['ffmpeg','-y','-loglevel','error','-framerate','1/2','-i',str(out/'%03d.png'),'-c:v','libx264','-pix_fmt','yuv420p','-r','24','-movflags','+faststart',str(out/'grasp-and-return.mp4')],check=True)
print(out/'grasp-and-return.mp4')
