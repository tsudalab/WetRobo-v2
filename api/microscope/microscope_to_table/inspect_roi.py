"""Publish an enlarged native-image ROI with pixel grid, checked 2026-10-17.

Read-only image evidence; normalized boxes belong to one saved observation.
No synthesis, geometric fitting, calibration changes or motion commands.
"""
import argparse,json
from pathlib import Path
from PIL import Image,ImageDraw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--box',type=float,nargs=4,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=json.loads((a.observation/'report.json').read_text())
    im=Image.open(a.observation/'raw.png').rotate(-r['rotation_cw_deg'],expand=True)
    w,h=im.size;box=tuple(round(v*s) for v,s in zip(a.box,[w,h,w,h]))
    crop=im.crop(box).resize(((box[2]-box[0])*4,(box[3]-box[1])*4))
    draw=ImageDraw.Draw(crop)
    for u in range((box[0]//20+1)*20,box[2],20):
        x=(u-box[0])*4;draw.line((x,0,x,crop.height),fill=(120,120,0),width=1);draw.text((x+2,2),str(u),fill='yellow')
    for v in range((box[1]//20+1)*20,box[3],20):
        y=(v-box[1])*4;draw.line((0,y,crop.width,y),fill=(120,120,0),width=1);draw.text((2,y+2),str(v),fill='yellow')
    crop.save(a.output)

if __name__=='__main__':main()
