"""Export runnable source layout and compact evidence without camera archives.

Created 2026-10-13. Keeps dependencies at their workspace-relative paths for the
hub method importer. Raw evidence remains at its recorded source paths/URLs.
"""
import argparse,hashlib,json,shutil
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--evidence',type=Path,nargs='*',default=[],
                   help='Explicit compact JSON artifacts within this workspace, e.g. live summary and video manifest')
    a=p.parse_args()
    root=Path(__file__).resolve().parents[2];a.output.mkdir(parents=True,exist_ok=False)
    paths=[]
    for folder in ('experiments/flask_cycles','experiments/molmo_er_grasp','experiments/molmo_er_grasp/roll_api','experiments/molmo2_er_offline','experiments/contact_seek'):
        paths.extend((root/folder).glob('*.py'))
    paths.extend((root/'skills/flask-cycles').glob('*.md'))
    paths.extend((root/'experiments/flask_cycles').glob('*README*.md'))
    paths.extend((root/'experiments/flask_cycles/visual_lift').glob('*.py'))
    paths.extend((root/'experiments/flask_cycles/visual_lift').glob('*.md'))
    paths.extend((root/'experiments/flask_cycles/visual_lift').glob('*.json'))
    paths.extend((root/'experiments/flask_cycles/intervention_review_cases').glob('*.json'))
    paths.extend((root/'experiments/flask_cycles/workflow_examples').glob('*.json'))
    demo_summary = root/'experiments/flask_cycles/workflow_demo_run/summary.json'
    if demo_summary.exists():
        paths.append(demo_summary)
    paths.extend((root/'experiments/flask_cycles').glob('run*/review.json'))
    for supplied in a.evidence:
        path=supplied.resolve()
        if not path.is_relative_to(root) or path.suffix!='.json' or not path.is_file():
            raise ValueError('Explicit evidence must be an existing JSON file inside this workspace')
        if path.stat().st_size>5*1024*1024:
            raise ValueError('Export compact summaries, not large raw JSON archives')
        json.loads(path.read_text())
        paths.append(path)
    paths=sorted(set(paths))
    for path in paths:
        dest=a.output/path.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
    manifest={'source_workspace':str(root),'files':[str(p.relative_to(root)) for p in paths],
       'file_sha256':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
       'requirements':'Existing accepted hub calibration, public contact and gripper adapters, native robot-test environment; read skills/flask-cycles/SKILL.md.',
       'media':'Raw data remain in source_workspace run directories and referenced phone URLs.'}
    (a.output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({'files':len(paths),'directory':str(a.output)}))


if __name__=='__main__':main()
