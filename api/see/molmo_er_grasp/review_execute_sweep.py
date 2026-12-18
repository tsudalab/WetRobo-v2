"""Offline independent replay of reviewed-sweep binding; checked 2026-10-12.

Never calls main(), Arm, RPC, or any hardware operation.
"""
import argparse
import copy
import json
from pathlib import Path
from execute_reviewed_sweep import corrected_sweep


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--review', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    source = json.loads(args.source.read_text())
    review = json.loads(args.review.read_text())
    result = {'hardware_calls': False, 'valid_review': corrected_sweep(source, review)}
    for name, changes in [('bad_hash', {'arrays_sha256': '0' * 64}),
                           ('unmatched_pixel', {'raw_pixels': [[-1000., -1000.]]}),
                           ('duplicate_pixel', {'raw_pixels': [review['raw_pixels'][0]] * 2})]:
        invalid = copy.deepcopy(review)
        invalid.update(changes)
        try:
            corrected_sweep(source, invalid)
        except ValueError as exc:
            result[name] = {'rejected': True, 'error': str(exc)}
        else:
            result[name] = {'rejected': False}
            raise AssertionError(f'{name} not rejected')
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
