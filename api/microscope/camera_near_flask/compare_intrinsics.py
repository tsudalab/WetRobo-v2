"""Report camera intrinsics and image shapes without motion, 2026-10-18."""
import argparse,json
import numpy as np
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('observations',nargs='+',type=Path);a=p.parse_args()
for path in a.observations:
 f=np.load(path/'frame.npz')
 print(json.dumps(dict(observation=str(path),shape=list(f['rgb'].shape),intrinsics=f['intrinsics'].tolist())))
