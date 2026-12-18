"""Create only the reviewed endpoint-precision follow-up diff; never apply it.

Created 2026-10-12. Keeps the original hub patch/baseline untouched. Refuses an
already updated source; no API, camera or motion calls.
"""
import argparse
import difflib
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parent;old=(a.hub_root/'hub/tool_roll.py').read_text();new=(root/'tool_roll.py').read_text()
    if 'JOINT6_ENDPOINT_TOLERANCE_RAD' in old or 'or abs(record[\'joint6_residual_rad\']) > .005' not in old:
        raise ValueError('Shared API is not the reviewed original precision baseline')
    (root/'precision_baseline.py').write_text(old)
    diff=''.join(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),fromfile='a/hub/tool_roll.py',tofile='b/hub/tool_roll.py'))
    (root/'precision.patch').write_text(diff)
    (root/'proposed/hub/tool_roll.py').write_text(new)
    print(root/'precision.patch')


if __name__=='__main__':main()
