"""Bind an actual per-camera interpretation to its saved RGB snapshot, 2026-10-22.

This adds image hashes only; it never infers contact or marks a view accepted.
The caller must inspect every image and supply the judgement and evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path


def bind(views, interpretation, *, key='views'):
    reviewed = interpretation[key]
    expected = {frame['camera'] for frame in views['frames']}
    if set(reviewed) != expected:
        raise ValueError('An explicit interpretation for every captured camera is required')
    result = dict(interpretation)
    result[key] = {}
    for frame in views['frames']:
        entry = dict(reviewed[frame['camera']])
        if not entry.get('evidence', '').strip():
            raise ValueError('Actual image evidence is required')
        entry['image_sha256'] = hashlib.sha256(Path(frame['raw']).read_bytes()).hexdigest()
        result[key][frame['camera']] = entry
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('views', 'interpretation', 'output'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--key', default='views', choices=['views', 'camera_reviews'])
    args = parser.parse_args()
    result = bind(json.loads(args.views.read_text()),
                  json.loads(args.interpretation.read_text()), key=args.key)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
