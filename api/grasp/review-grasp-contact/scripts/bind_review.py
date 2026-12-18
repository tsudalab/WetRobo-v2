"""Bind a manually inspected per-finger review to its exact capture; 2026-10-17."""
import argparse,hashlib,json
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--capture',type=Path,required=True)
p.add_argument('--interpretation',type=Path,required=True)
p.add_argument('--camera',required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
capture=json.loads(a.capture.read_text())
frame=next(f for f in capture['frames'] if f['camera']==a.camera)
image=Path(frame['image'])
review=json.loads(a.interpretation.read_text())
review.update(image_path=str(image),image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
              frame_s=frame['frame_unix_s'])
a.output.write_text(json.dumps(review,indent=2)+'\n')
