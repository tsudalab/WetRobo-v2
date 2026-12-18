"""Close once from a fresh per-finger review, then publish actual settled imagery.

Created 2026-10-19. Uses the shared contact criterion and public guarded close.
An aperture above empty is only a candidate; lifting must verify attachment.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','interpretation','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
root=Path(__file__).parents[2]
sys.path.insert(0,str(root/'skills/review-grasp-contact/scripts'))
sys.path.insert(0,str(root/'experiments/position_calibration'))
from contact_review import evaluate_contact_review
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture
obs=json.loads((a.observation/'report.json').read_text())
review=json.loads(a.interpretation.read_text());im=a.observation/'raw.png'
review.update(image_path=str(im),image_sha256=hashlib.sha256(im.read_bytes()).hexdigest(),frame_s=obs['frame_s'])
decision=evaluate_contact_review(review,now_s=time.time())
if not decision.get('closure_candidate'):raise RuntimeError(str(decision))
arm=Arm(obs['after']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
if np.max(abs(arm.q()-np.array(obs['after']['q_rad'])))>.0015:raise RuntimeError('Pose changed')
if arm.gripper()<.9:raise RuntimeError('Expected open gripper')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=arm.state(),review=review,decision=decision,motion_commanded=False,grasp_confirmed=False)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    with arm.tabletop_contact('close') as guard:
        try:r['motion_commanded']=True;save();r['result']=arm.grip(0,duration_s=1.)
        finally:r['contact_load']=guard.report()
except Exception as exc:r['error']=str(exc)
finally:
    arm.hold();r['hold_completed_s']=time.time();save()
    pre=arm.state();f,gate=wait_capture(arm,obs['camera'],after_s=r['hold_completed_s']);r['after']=arm.state()
    r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,f,gate,pre,r['after'])
    r['empty_closed_ratio']=arm.profile['gripper']['empty_closed_ratio'];save()
print(json.dumps(r,indent=2))
