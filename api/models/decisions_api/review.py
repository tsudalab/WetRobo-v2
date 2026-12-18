"""Build upright/crop review sheets or apply explicit, image-hash-bound labels.

This tool never infers a negative label from a missing hub detection. Reviewers
supply review_labels.json after inspecting the images and before live API calls.
"""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageDraw
from conditions import prepare


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--apply',type=Path)
    a=p.parse_args()
    manifest=a.data/'manifest.jsonl'
    frames=[json.loads(x) for x in manifest.read_text().splitlines()]
    if a.apply:
        review=json.loads(a.apply.read_text())
        if set(review['frames'])!={f['id'] for f in frames}: raise ValueError('Review must cover precisely this collection')
        for f in frames:
            record=review['frames'][f['id']]
            if record['image_sha256']!=f['image_sha256']: raise ValueError('Review image hash mismatch')
            if hashlib.sha256((a.data/f['image']).read_bytes()).hexdigest()!=f['image_sha256']: raise ValueError('Image changed after review')
            f.setdefault('hub_ground_truth',f['ground_truth'].copy())
            f['ground_truth'].update(record['ground_truth'])
            f['crop_ground_truth']=record['crop_ground_truth']
            f['review_provenance']={k:v for k,v in review.items() if k!='frames'}
        backup=a.data/'manifest_before_review.jsonl'
        if not backup.exists(): backup.write_bytes(manifest.read_bytes())
        manifest.write_text('\n'.join(json.dumps(f) for f in frames)+'\n')
        return
    out=a.data/'review'; out.mkdir(exist_ok=True)
    for camera in sorted({f['camera'] for f in frames}):
        fs=[f for f in frames if f['camera']==camera]
        for start in range(0,len(fs),5):
            sheet=Image.new('RGB',(1400,5*350),'#333333'); draw=ImageDraw.Draw(sheet)
            for row,f in enumerate(fs[start:start+5]):
                variants=prepare(f,a.data,out)
                for column,mode in enumerate(('upright','crop')):
                    if variants[mode]['path'] is None: continue
                    im=Image.open(variants[mode]['path']); im.thumbnail((700,320))
                    sheet.paste(im,(column*700,row*350+25))
                    draw.text((column*700+5,row*350+5),f['id']+' '+mode,fill='white')
            sheet.save(out/f'{camera}_{start:03d}_sheet.jpg',quality=95)

if __name__=='__main__': main()
