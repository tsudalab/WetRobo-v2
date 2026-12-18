"""Record an attributed review of all pixels in an opened diagnostic, 2026-10-13.

Caller must actually inspect the diagnostic first; this does not classify images.
No motion or permission is inferred from writing this evidence file.
"""
import argparse, hashlib, json, time
from pathlib import Path
from workflow import atomic_json
from reviewed_lift import review_source

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--blockers',type=Path,required=True)
    p.add_argument('--reason',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--observer-profile',type=Path)
    p.add_argument('--classification',default='reviewed_background_depth_and_permitted_target_contact',
        choices=['reviewed_background_depth_and_permitted_target_contact',
                 'visually_reviewed_phantom_or_robot_self_depth','attached_target_permitted_contact'])
    a=p.parse_args(); b=json.loads(a.blockers.read_text())
    source=json.loads(Path(b['source_report']).read_text())
    selected=review_source(source)
    arrays=Path(selected['arrays_path'])
    pixels=b.get('raw_uv')
    if pixels is None:
        pixels=[row['raw_uv'] for row in b['points']]
    if a.output.exists(): raise ValueError('Do not overwrite a review')
    result={'arrays_sha256':hashlib.sha256(arrays.read_bytes()).hexdigest(),
        'source_report_sha256':hashlib.sha256(Path(b['source_report']).read_bytes()).hexdigest(),
        'source_report':str(Path(b['source_report']).resolve()),
        'raw_pixels':pixels,'classification':a.classification,
        'reason':a.reason,'reviewed_by':'Codex live image review','reviewed_at_s':time.time(),
        'diagnostic':str(a.blockers.resolve())}
    if a.observer_profile:
        result['observer_profile']=str(a.observer_profile.resolve())
    if selected['kind']=='native_path':
        result['metadata_sha256']=hashlib.sha256(Path(selected['metadata_path']).read_bytes()).hexdigest()
    atomic_json(a.output, result)

if __name__=='__main__': main()
