"""Record operator-proposed image parallelism cue, first checked 2026-10-17.

Manual finger and camera-facing body-edge endpoints belong to one frozen image.
No motion, depth inference, fitted camera transform or automatic grasp approval.
"""
import argparse
import json
import math
from pathlib import Path
from PIL import Image,ImageDraw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--finger-line',type=float,nargs=4,required=True)
    p.add_argument('--body-line',type=float,nargs=4,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--publish-dir',type=Path,required=True)
    a=p.parse_args();record=json.loads((a.observation/'report.json').read_text())
    im=Image.open(a.observation/'upright.png').convert('RGB');draw=ImageDraw.Draw(im)
    angles=[]
    for points,color,label in [(a.finger_line,'cyan','Finger-to-finger'),(a.body_line,'yellow','Visible body edge')]:
        x0,y0,x1,y1=points
        if not all(math.isfinite(v) for v in points) or math.hypot(x1-x0,y1-y0)<10:
            raise ValueError('Finite endpoints at least ten pixels apart required')
        if not(0<=x0<im.width and 0<=x1<im.width and 0<=y0<im.height and 0<=y1<im.height):
            raise ValueError('Endpoints outside image')
        angles.append(math.degrees(math.atan2(y1-y0,x1-x0)))
        draw.line(points,fill=color,width=2);draw.text((x0-100,y0-18),label,fill=color)
    difference=abs((angles[0]-angles[1]+90)%180-90)
    draw.text((15,15),f'Projected parallelism: {difference:.1f} deg; manual endpoints; no depth proof',fill='yellow')
    a.output.mkdir(parents=True,exist_ok=False);im.save(a.output/'lines.png')
    a.publish_dir.mkdir(parents=True,exist_ok=True)
    im.save(a.publish_dir/f'parallel-review-{int(record["frame_s"]*1000)}.png')
    report=dict(observation=str(a.observation),frame_s=record['frame_s'],finger_line=a.finger_line,
        body_line=a.body_line,projected_line_difference_deg=difference,
        hardware_motion=False,grasp_verified=False,
        limitation='Manual image endpoints; parallel projection is an orientation cue only, not depth or body/jaw enclosure proof.')
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))


if __name__=='__main__':main()
