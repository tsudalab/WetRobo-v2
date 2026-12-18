"""Re-render an immutable saved geometric observation without robot I/O, 2026-10-10."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import refusal_video, registry

parser = argparse.ArgumentParser()
parser.add_argument('json_path', type=Path)
args = parser.parse_args()
bundle = json.loads(args.json_path.read_text())
with np.load(args.json_path.with_suffix('.npz')) as arrays:
    bundle.update({k: arrays[k] for k in arrays.files})
print(json.dumps(refusal_video.save(bundle, args.json_path.parent.parent, args.json_path.parent.name,
                                   registry.MONITOR_URL, args.json_path.stem), indent=2))
