"""Check carried-part identity isolation and stale-pose refusal without hardware."""
import hashlib,json,tempfile,time,types,sys,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
from reviewed_payload_parts import reviewed_payload_parts

class PartTests(unittest.TestCase):
 def test_bounds_isolation_pose_and_restore(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);rgb=np.zeros((20,20,3),np.uint8);Image.fromarray(rgb).save(root/'raw.png')
   (root/'report.json').write_text(json.dumps(dict(camera='side',after=dict(arm='test',q_rad=[0]*6),frame_s=time.time(),rotation_cw_deg=90)))
   spec=dict(classification='visually_confirmed_attached_payload_parts',observation=str(root),raw_sha256=hashlib.sha256((root/'raw.png').read_bytes()).hexdigest(),parts={'payload':dict(box_norm=[.2,.2,.5,.5],point_norm=[.3,.3])})
   (root/'review.json').write_text(json.dumps(spec));q=np.zeros(6)
   arm=types.SimpleNamespace(name='test',q=lambda:q.copy())
   original=lambda *args,**kw:{'original':True}
   objects=types.SimpleNamespace(find=original)
   segment=types.SimpleNamespace(segment=lambda *args,**kw:{'masks':[np.ones((20,20),bool)]})
   frame=types.SimpleNamespace(camera='side',age_s=.1,rgb=rgb,unix_s=time.time())
   with patch.dict(sys.modules,{'hub':types.SimpleNamespace(objects=objects,segment=segment),'verify_lift':types.SimpleNamespace(background_check=lambda *args:{'ok':True})}):
    with reviewed_payload_parts(arm,'side',root/'review.json',root/'out'):
     self.assertEqual(objects.find('fixture',frame),{'original':True})
     mask=objects.find('payload',frame)['found'][0]['_mask'];self.assertEqual(mask.sum(),49);self.assertFalse(mask[0,0])
     q[0]=.01
     with self.assertRaises(RuntimeError):objects.find('payload',frame)
    self.assertIs(objects.find,original)

if __name__=='__main__':unittest.main()
