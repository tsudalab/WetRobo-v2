"""Quarantine one caller-owned, visually rejected appearance example (2026-10-21).

Preserves a byte-for-byte backup and all other examples. This edits recognition
data only; it does not alter motion limits or any robot controller.
"""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--record', type=Path, required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--author', required=True)
    p.add_argument('--unix-s', type=float, required=True)
    p.add_argument('--backup', type=Path, required=True)
    a = p.parse_args()
    original = a.record.read_bytes()
    data = json.loads(original)
    examples = data['examples'][a.camera]
    targets = [x for x in examples if x['unix_s'] == a.unix_s]
    if len(targets) != 1 or targets[0]['author'] != a.author:
        raise RuntimeError('Exactly one matching caller-owned example is required')
    with a.backup.open('xb') as f:
        f.write(original)
    data['examples'][a.camera] = [x for x in examples if x is not targets[0]]
    if a.record.read_bytes() != original:
        raise RuntimeError('Concurrent change: refusing overwrite')
    temporary = a.record.with_suffix('.review.tmp')
    temporary.write_text(json.dumps(data, indent=1) + '\n')
    temporary.replace(a.record)
    print(json.dumps({'retired_unix_s': a.unix_s, 'camera': a.camera,
                      'remaining': len(data['examples'][a.camera]), 'backup': str(a.backup)}))


if __name__ == '__main__':
    main()
