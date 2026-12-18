"""Exact SVG overlay on the operator photo, first checked 2026-10-17.

Preserves the embedded original raster. Four manually selected projected corners
describe the rectangular end face opposite the cap. Their midpoint line is only
an image-space direction cue, not a physical angle or reconstructed geometry.
"""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',type=Path,required=True)
    p.add_argument('--corners',nargs=8,type=float,required=True,help='A top-left, B top-right, C bottom-right, D bottom-left')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    from PIL import Image
    width,height=Image.open(a.image).size
    points=list(zip(a.corners[::2],a.corners[1::2]))
    if not all(math.isfinite(x) and math.isfinite(y) and 0<=x<width and 0<=y<height for x,y in points):
        raise ValueError('Finite corners inside original image required')
    a.output.mkdir(parents=True,exist_ok=False)
    raw=a.image.read_bytes();encoded=base64.b64encode(raw).decode()
    left=[(points[0][i]+points[3][i])/2 for i in (0,1)]
    right=[(points[1][i]+points[2][i])/2 for i in (0,1)]
    angle=math.degrees(math.atan2(right[1]-left[1],right[0]-left[0]))
    shape=' '.join(f'{x},{y}' for x,y in points)
    for name,view,size,show_line in [('overview',f'0 0 {width} {height}',(width,height),False),
                                 ('detail','575 420 135 95',(1080,760),False),
                                 ('direction','575 420 135 95',(1080,760),True)]:
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{size[0]}" height="{size[1]}" viewBox="{view}">'
        svg+=f'<image width="{width}" height="{height}" xlink:href="data:image/jpeg;base64,{encoded}"/>'
        svg+=f'<polygon points="{shape}" fill="none" stroke="#ff3028" stroke-width="0.65"/>'
        for label,(x,y) in zip('ABCD',points):
            svg+=f'<circle cx="{x}" cy="{y}" r="0.8" fill="#ff3028"/>'
            svg+=f'<text x="{x-1}" y="{y-2}" font-family="DejaVu Sans" font-size="3.5" fill="#ff3028">{label}</text>'
        if show_line:
            dx=right[0]-left[0];dy=right[1]-left[1]
            svg+=f'<line x1="{left[0]-dx*.3}" y1="{left[1]-dy*.3}" x2="{right[0]+dx*.3}" y2="{right[1]+dy*.3}" stroke="#00dfff" stroke-width="0.6"/>'
        svg+='</svg>'
        (a.output/f'{name}.svg').write_text(svg)
    report=dict(source=str(a.image),source_sha256=hashlib.sha256(raw).hexdigest(),
        original_size_px=[width,height],corners_upright_px=dict(zip('ABCD',points)),
        edge_midpoint_line_px=[left,right],projected_direction_deg=angle,
        annotation='Manual projected rectangular end face, opposite pink cap; operator review pending',
        original_raster_modified=False,hardware_motion=False)
    (a.output/'annotation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))


if __name__=='__main__':main()
