"""Offline sparse flow on explicitly reviewed image ROIs, 2026-10-12.

Uses saved upright pixels only. Transparent-body regions can track background;
reported flow is diagnostic, never object identity or a motion command. Manifest
binds image paths, pairs and region coordinates to this archived scene.
"""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from probe_saved_cap_flow import probe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();config=json.loads(args.manifest.read_text());cv2.setNumThreads(1)
    images={name:np.asarray(Image.open(path).convert('RGB')) for name,path in config['images'].items()}
    result={'source_manifest':str(args.manifest.resolve()),'source_manifest_sha256':hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
            'no_capture_or_motion':True,'sources':{name:{'path':path,'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()} for name,path in config['images'].items()},'pairs':[]}
    args.output.mkdir(parents=True,exist_ok=True)
    for first,second in config['pairs']:
        entry={'before':first,'after':second,'regions':{}}
        im=Image.fromarray(images[second]);draw=ImageDraw.Draw(im)
        for name,box in config.get('per_source_rois',{}).get(first,config['upright_rois']).items():
            mask=np.zeros(images[first].shape[:2],bool);x0,y0,x1,y1=box;mask[y0:y1,x0:x1]=True
            row=probe(images[first],mask,images[second])
            if 'median_flow_raw_pixels_xy' in row:
                row['median_flow_upright_pixels_xy']=row.pop('median_flow_raw_pixels_xy')
            row['coordinate_space']='saved upright image pixels'
            entry['regions'][name]=row
            draw.rectangle(box,outline='orange',width=1)
            for a,b in zip(row.get('seed_points',[]),row.get('tracked_points',[])):
                draw.line((*a,*b),fill='cyan',width=1);x,y=b;draw.ellipse((x-2,y-2,x+2,y+2),outline='lime')
        im.save(args.output/f'{first}_to_{second}_flow.png');result['pairs'].append(entry)
    (args.output/'flow.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps([{**{k:v for k,v in pair.items() if k!='regions'},'regions':{name:{k:v for k,v in row.items() if k not in ('seed_points','tracked_points')} for name,row in pair['regions'].items()}} for pair in result['pairs']],indent=2))


if __name__=='__main__':main()
