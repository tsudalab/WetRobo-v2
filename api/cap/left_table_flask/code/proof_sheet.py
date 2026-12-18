"""Make a chronological evidence strip from the actual separation and lift views.
Read fresh or archived files from the same run. No image synthesis or scoring.
"""
from pathlib import Path
import sys
from PIL import Image,ImageDraw


def sheet(d):
    boxes = [('draw','d405',(220,170,480,430),'Wrist, open mouth'),
             ('draw','orbbec',(205,190,350,335),'Cap separated'),
             ('proof','orbbec',(205,190,350,335),'Lift by cap'),
             ('back','orbbec',(205,190,350,335),'Returned')]
    out=Image.new('RGB',(960,266),'white')
    draw=ImageDraw.Draw(out)
    for index,(phase,camera,box,label) in enumerate(boxes):
        if phase=='draw' and (d/'draw2/step.json').exists():
            phase='draw2'
        if phase=='proof' and (d/'proof2/step.json').exists():
            phase='proof2'
            label='Lift after recovery'
        with Image.open(d/phase/(camera+'0.png')) as im:
            out.paste(im.crop(box).resize((240,240)),(240*index,26))
        draw.text((240*index+8,5),d.name+'  '+label,fill='black')
    out.save(d/'evidence.jpg',quality=94)


if __name__ == '__main__':
    for item in sys.argv[1:]:
        sheet(Path(item))
