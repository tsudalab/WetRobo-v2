"""Publish an existing diagnostic image with immutable evidence references.

Last checked 2026-10-12. Copies the image bytes without processing and attaches
the source numeric report plus a separate saved visual review. No new capture,
robot/model operations, result extrapolation, or source-report modification.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import uuid
from lift_route import sha
import render_routes as common


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    p.add_argument('--review',type=Path,required=True)
    p.add_argument('--member',required=True)
    args=p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+',args.member):raise ValueError('Invalid member')
    if args.image.suffix not in ('.png','.jpg'):raise ValueError('Expected saved PNG or JPEG')
    hub=common.shared.discover_hub();folder=hub/'state/analysis'/args.member
    if not folder.is_dir():raise ValueError('Analysis member folder missing')
    base=json.loads((hub/'registry/site.json').read_text())['monitor_url'].rstrip('/')
    name=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-saved-diagnostic-'+uuid.uuid4().hex[:8]
    report={'kind':'published_saved_diagnostic','hardware_actions':False,'image_unchanged':True,
            'source_image':str(args.image.resolve()),'source_image_sha256':sha(args.image),
            'source_report_sha256':sha(args.report),'source_visual_review_sha256':sha(args.review),
            'numeric_evidence':json.loads(args.report.read_text()),'visual_review':json.loads(args.review.read_text()),
            'publication':{'image_url':f'{base}/analysis/{args.member}/{name}{args.image.suffix}',
                           'summary_url':f'{base}/analysis/{args.member}/{name}.json'}}
    common.shared.atomic_write(folder/(name+args.image.suffix),args.image.read_bytes())
    common.shared.atomic_write(folder/(name+'.json'),(json.dumps(report,indent=2)+'\n').encode())
    (args.image.parent/'publication.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report['publication']))


if __name__=='__main__':main()
