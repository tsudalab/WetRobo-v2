"""Resolve carried parts from pose-bound reviewed points, 2026-10-18.

Native appearance search can match a small transparent neck to another object.
For explicitly named carried parts only, use fresh point/box SAM segmentation
at the reviewed unchanged pose. Native obstacle construction, depth-edge
handling, tool sweeps, payload sweep, margins and actuator guards are unchanged.
"""
from contextlib import contextmanager
import hashlib,json,time
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

@contextmanager
def reviewed_payload_parts(arm,camera,review_path,output):
 from hub import objects,segment
 import sys
 sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/flask_cycles/visual_lift'))
 from verify_lift import background_check
 review=json.loads(review_path.read_text());source=Path(review['observation']);obs=json.loads((source/'report.json').read_text())
 if review.get('classification')!='visually_confirmed_attached_payload_parts':raise ValueError('Explicit payload identity review required')
 if obs['camera']!=camera or obs['after']['arm']!=arm.name:raise ValueError('Wrong arm/camera')
 if hashlib.sha256((source/'raw.png').read_bytes()).hexdigest()!=review['raw_sha256']:raise ValueError('Review image changed')
 if not 0<=time.time()-obs['frame_s']<120:raise ValueError('Fresh review required')
 reference=np.array(Image.open(source/'raw.png'));expected=np.array(obs['after']['q_rad']);parts=review['parts']
 for name,part in parts.items():
  box=np.array(part['box_norm']);point=np.array(part['point_norm'])
  if box.shape!=(4,) or point.shape!=(2,) or not np.isfinite(np.r_[box,point]).all() or np.any(box<0) or np.any(box>1) or np.any(point<box[:2]) or np.any(point>box[2:]) or np.any(box[2:]<=box[:2]):raise ValueError('Invalid part geometry')
 original=objects.find;receipts=[];output.mkdir(parents=True,exist_ok=False)
 def find(name,frame,*args,**kwargs):
  if name not in parts:return original(name,frame,*args,**kwargs)
  if frame.camera!=camera or frame.age_s>5 or np.max(abs(arm.q()-expected))>.0015:raise RuntimeError('Payload review pose/frame changed')
  bg=background_check(cv2.cvtColor(reference,cv2.COLOR_RGB2GRAY),cv2.cvtColor(frame.rgb,cv2.COLOR_RGB2GRAY),np.zeros(frame.rgb.shape[:2],np.uint8))
  if not bg['ok']:raise RuntimeError('Scene changed since payload-part review')
  h,w=frame.rgb.shape[:2];part=parts[name];box=np.rint(np.array(part['box_norm'])*[w-1,h-1,w-1,h-1]).astype(int);point=(np.array(part['point_norm'])*[w-1,h-1]).tolist()
  found=segment.segment(frame.rgb,points=[point],labels=[1],box=box.tolist(),multimask=False)
  mask=np.zeros((h,w),bool);mask[box[1]:box[3]+1,box[0]:box[2]+1]=True;mask &= found['masks'][0].astype(bool)
  if not mask.any():raise RuntimeError('Empty carried-part mask')
  display=frame.rgb.copy();display[mask]=(display[mask]*.6+np.array([0,255,255])*.4).astype('uint8')
  filename=f'{len(receipts)}-{name}.png';Image.fromarray(display).rotate(-obs['rotation_cw_deg'],expand=True).save(output/filename)
  receipts.append(dict(label=name,frame_s=frame.unix_s,pixels=int(mask.sum()),overlay=filename,identity_basis='explicit human/assistant image review at unchanged pose; not appearance search confidence'))
  (output/'receipts.json').write_text(json.dumps(receipts,indent=2)+'\n')
  return {'found':[{'match':1.,'_mask':mask,'identity_basis':'explicit pose-bound visual review'}]}
 objects.find=find
 try:yield receipts
 finally:objects.find=original
