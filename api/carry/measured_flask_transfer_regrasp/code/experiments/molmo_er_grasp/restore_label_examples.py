"""Undo only this trial's unsuccessful label additions, checked 2026-10-12.

Preserves other authors and older examples, saves exact before/after records.
No robot access. Separate gripper_finger label is unaffected.
"""
import argparse
import json
from pathlib import Path
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--label', type=Path, required=True)
    p.add_argument('--author', required=True)
    p.add_argument('--since', type=float, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    original = a.label.read_text()
    record = json.loads(original)
    removed = []
    for camera, examples in record['examples'].items():
        keep = []
        for example in examples:
            if example['author'] == a.author and example['unix_s'] >= a.since:
                removed.append({'camera': camera, 'unix_s': example['unix_s'], 'author': example['author']})
            else:
                keep.append(example)
        if not keep:
            raise ValueError('Refuse to remove all examples for a camera')
        record['examples'][camera] = keep
    a.output.mkdir(parents=True, exist_ok=False)
    (a.output/'before.json').write_text(original)
    if a.apply:
        if a.label.read_text() != original:
            raise RuntimeError('Label changed concurrently')
        record['updated_s'] = time.time()
        a.label.write_text(json.dumps(record, indent=1)+'\n')
    result = {'removed': removed, 'applied': a.apply, 'reason': 'Whole-gripper exemplar additions did not fix coverage; retain original examples and use separately labelled finger.'}
    (a.output/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
