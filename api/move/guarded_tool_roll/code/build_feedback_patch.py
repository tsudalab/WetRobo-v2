"""Build incremental measured-feedback and exact-distance patch; no application.

Created 2026-10-12. Retains original and precision patches. Refuses an unexpected
shared baseline, writes only workspace artifacts. No robot/camera imports.
"""
import argparse
import difflib
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parent;old=(a.hub_root/'hub/tool_roll.py').read_text();new=(root/'tool_roll.py').read_text()
    if 'JOINT6_ENDPOINT_TOLERANCE_RAD' not in old or 'max_corrections' in old:
        raise ValueError('Shared API is not the reviewed precision baseline')
    (root/'feedback_baseline.py').write_text(old)
    diff=''.join(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),fromfile='a/hub/tool_roll.py',tofile='b/hub/tool_roll.py'))
    (root/'feedback.patch').write_text(diff);(root/'proposed/hub/tool_roll.py').write_text(new)
    print(root/'feedback.patch')


if __name__=='__main__':main()
