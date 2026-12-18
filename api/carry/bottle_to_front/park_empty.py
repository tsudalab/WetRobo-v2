"""Park a visually verified empty, withdrawn arm using its public recorded pose.

2026-10-19. Requires a reviewed empty, withdrawn hand and own lease.
Calls the public Arm.park; native motion protections remain unchanged.

2026-10-27: retain observation age, aperture and pose change as evidence rather
than extra movement refusals, following the workspace no-added-limits policy.
Actual empty-hand and withdrawal review is supplied by the caller; aperture
alone is not an object classifier. A0.00644rad settling change blocked847 before
dispatch despite confirmed clear empty images. Native park guards are unchanged.

Reuse audit 2026-10-27: find_api("park zero reached false residual static
friction recorded pose") returned this existing adapter. Reviewed shared
move/empty_jaw_relief/SKILL.md: it plans small fixed-jaw pointing changes to
recover joint-range room, not parking at the recorded zero. The suggested
calibrate_camera API visits zero/home and calibration poses, whereas this
adapter leaves the arm at zero and records its actual result and fresh image.
It reuses Arm.park and existing observation helpers without copying motion.
Trial848 folded clear of the microscope but reported reached=false with
0.0544rad residual; do not interpret script exit status as zero-pose success.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','observation','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--review',required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture
obs=json.loads((a.observation/'report.json').read_text());arm=Arm(obs['after']['arm'])
leases.renew(arm.name,identity.load_token(arm.name))
a.output.mkdir(parents=True,exist_ok=False)
before=arm.state()
r=dict(before=before,review=a.review,motion_commanded=False,
       observation_age_s=time.time()-obs['frame_s'],
       observation_joint_change_rad=float(np.max(abs(np.asarray(before['q_rad'])-obs['after']['q_rad']))),
       reviewed_observation=str(a.observation))
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:r['motion_commanded']=True;save();r['result']=arm.park(duration_s=6.)
except Exception as exc:r['error']=str(exc);arm.hold()
finally:
    boundary=time.time();pre=arm.state();f,gate=wait_capture(arm,obs['camera'],after_s=boundary)
    r['after']=arm.state();r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,f,gate,pre,r['after']);save()
print(json.dumps(r,indent=2))
