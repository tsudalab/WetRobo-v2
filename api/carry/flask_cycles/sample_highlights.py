"""Extract six review samples from the actual encoded highlights MP4.

Created 2026-10-13. Uses exact chapter timestamps and verifies the movie hash;
does not regenerate overlays or substitute the source stills for video frames.
No camera, arm, lease or recorder lifecycle operations.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    data=json.loads(args.manifest.read_text())
    movie=args.manifest.parent/'highlights.mp4'
    if hashlib.sha256(movie.read_bytes()).hexdigest()!=data['movie_sha256']:
        raise ValueError('Encoded movie hash differs from manifest')
    chapters=data['chapters']
    def first(predicate):
        return next(chapter for chapter in chapters if predicate(chapter))
    carry=[c for c in chapters if c.get('phase')=='carry' and c.get('status')=='primitive_completed']
    selected=[
        ('localization',first(lambda c:c['title']=='Find and localize the flask')),
        ('outward_lift',first(lambda c:c.get('phase')=='lift' and c['kind']=='clip' and c.get('status')=='primitive_completed')),
        ('return_lift',first(lambda c:'return_reviewed_final_lift/execute/report.json' in c.get('direct_report',''))),
        ('recording_gap',first(lambda c:c['kind']=='gap_card')),
        ('return_carry',carry[-1]),
        ('final_released',chapters[-1])]
    args.output.mkdir(parents=True,exist_ok=False)
    samples=[]
    for label,chapter in selected:
        start,end=chapter['movie_start_s'],chapter['movie_end_s']
        stamp=max(start,(end-.6)) if chapter['kind']=='clip' else (start+end)/2
        path=args.output/f'{label}.jpg'
        subprocess.run(['ffmpeg','-v','error','-nostdin','-ss',str(stamp),'-i',str(movie),
                        '-frames:v','1','-q:v','2',str(path)],check=True)
        samples.append({'label':label,'movie_timestamp_s':stamp,'chapter_title':chapter['title'],
                        'path':str(path.resolve()),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    result={'movie':str(movie.resolve()),'movie_sha256':data['movie_sha256'],'samples':samples}
    (args.output/'samples.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
