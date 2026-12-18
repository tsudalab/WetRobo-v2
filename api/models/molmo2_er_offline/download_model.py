"""Cache official pinned Molmo2-ER weights in a CPU-only Slurm preparation job.

Created 2026-10-10. Records the resolved snapshot for later reproducible offline
inference; no robot client or motion command. Reuses the member's HF cache.
"""
import argparse
import json
from pathlib import Path
import time

from huggingface_hub import snapshot_download

REPO = 'allenai/Molmo2-ER'
REVISION = 'dab22564403d2607855bb1fffb0721285b445081'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default=REPO)
    parser.add_argument('--revision', default=REVISION)
    parser.add_argument('--record', default='model_download.json')
    parser.add_argument('--metadata-only', action='store_true')
    args = parser.parse_args()
    started = time.time()
    print(f'Downloading {args.repo}@{args.revision}', flush=True)
    snapshot = snapshot_download(
        args.repo, revision=args.revision,
        allow_patterns=['README.md'] if args.metadata_only else
        ['*.safetensors', '*.json', '*.py', '*.txt', '*.jinja', '*.model', '*.md', 'assets/*.png'],
    )
    result = {'repo': args.repo, 'revision': args.revision, 'snapshot': snapshot,
              'download_seconds': time.time() - started, 'robot_actions_executed': False}
    Path(__file__).with_name(args.record).write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
