"""Export runnable source layout and compact evidence without camera archives.

Created 2026-10-13. Keeps dependencies at their workspace-relative paths for the
hub method importer. Raw evidence remains at its recorded source paths/URLs.
"""
import argparse,json,shutil
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parents[2];a.output.mkdir(parents=True,exist_ok=False)
    paths=[]
    for folder in ('experiments/flask_cycles','experiments/molmo_er_grasp','experiments/molmo_er_grasp/roll_api','experiments/molmo2_er_offline','experiments/contact_seek'):
        paths.extend((root/folder).glob('*.py'))
    paths.extend((root/'skills/flask-cycles').glob('*.md'))
    paths.extend((root/'experiments/flask_cycles').glob('run*/review.json'))
    for path in paths:
        dest=a.output/path.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
    manifest={'source_workspace':str(root),'files':[str(p.relative_to(root)) for p in paths],
       'requirements':'Existing accepted hub calibration, public contact and gripper adapters, native robot-test environment; read skills/flask-cycles/SKILL.md.',
       'media':'Raw data remain in source_workspace run directories and referenced phone URLs.'}
    (a.output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({'files':len(paths),'directory':str(a.output)}))


if __name__=='__main__':main()
