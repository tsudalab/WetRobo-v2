"""Release an upright bottle after independently reviewed support.

Verified 2026-10-19 for a supported translation and placement after suspension.
For placement after suspension, --contact-report additionally requires measured
support arrival and independent supported-object height agreement.
A fresh explicit base/support review is required;
load or jaw height alone never certifies support. Publish post-release evidence.
"""
import argparse, hashlib, json, sys, time
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','observation','review','output'):
    p.add_argument('--'+key,type=Path,required=True)
p.add_argument('--contact-report',type=Path,help='Required for independently reviewed support after an airborne placement')
p.add_argument('--supported-landmark',type=Path,help='Alternative independent support evidence: same reviewed landmark measured while supported')
p.add_argument('--current-landmark',type=Path,help='Fresh measurement of the same upright object landmark')
p.add_argument('--capture-all',action='store_true',help='Return all runtime camera views after supported release')
p.add_argument('--resting-face',choices=['base','broad_face'],default='base',
    help='Broad-face mode needs direct visible face support plus matching bounded contact receipt')
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[1]/'position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from empirical_motion import save_observation
from settling import wait_capture

obs=json.loads((a.observation/'report.json').read_text())
review=json.loads(a.review.read_text())
required=('upright','base_on_table','stable','opening_sweep_clear') if a.resting_face=='base' else ('resting_face_on_table','stable','opening_sweep_clear')
for key in required:
    if review.get(key) is not True:raise RuntimeError('Explicit support review required: '+key)
if not review.get('evidence'):raise RuntimeError('Support evidence required')
if not 0<=time.time()-obs['frame_s']<120:raise RuntimeError('Fresh review required')
arm=Arm(obs['after']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
before=arm.state()
if a.resting_face=='broad_face':
    if not a.contact_report or a.supported_landmark or a.current_landmark:
        raise RuntimeError('Broad-face mode requires its own contact receipt, not upright landmark equivalence')
    from support_landmark import verify_broad_face_support
    review['broad_face_support']=verify_broad_face_support(
        json.loads(a.contact_report.read_text()),obs,review)
if a.supported_landmark or a.current_landmark:
    from support_landmark import verify_landmark_support
    if not (a.supported_landmark and a.current_landmark) or a.contact_report:
        raise RuntimeError('Choose a complete landmark comparison or contact-report evidence')
    baseline=json.loads(a.supported_landmark.read_text())
    current=json.loads(a.current_landmark.read_text())
    verdict=verify_landmark_support(baseline,current,review.get('landmark_support',{}),
                                   arm.profile['frame']['vertical_m'],time.time())
    review['landmark_support'].update(**verdict,reference=str(a.supported_landmark),current=str(a.current_landmark))
if a.contact_report and a.resting_face=='base':
    contact=json.loads(a.contact_report.read_text())
    result=contact.get('result',{})
    if not result.get('dispatch_attempted') or not result.get('detector',{}).get('event'):
        raise RuntimeError('Actual measured load onset required')
    if contact.get('observation',{}).get('frame_s')!=obs['frame_s']:
        raise RuntimeError('Placement observation must match contact receipt')
    arrival=review['placement_support_evidence']
    lo,hi=arrival['expected_descent_interval_m']
    descent=result['measured_at_stop']['descent_m']
    if not 0<=lo<=descent<=hi<=.04:raise RuntimeError('Load onset does not match expected support arrival')
    up=np.asarray(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    height_delta=float((np.asarray(arrival['current_tag_robot_m'])-arrival['supported_tag_robot_m'])@up)
    if abs(height_delta)>arrival['height_tolerance_m'] or not 0<arrival['height_tolerance_m']<=.01:
        raise RuntimeError('Independent tag height does not match supported reference')
    if not arrival.get('support_footprint_clear') or not arrival.get('tool_clear_of_other_objects'):
        raise RuntimeError('Independent footprint and contact identity review required')
    review['placement_support_evidence'].update(measured_descent_m=descent,computed_tag_height_delta_m=height_delta,contact_report=str(a.contact_report))
if np.max(abs(np.array(before['q_rad'])-obs['after']['q_rad']))>.0015:raise RuntimeError('Pose changed since review')
if abs(before['gripper_ratio']-obs['after']['gripper_ratio'])>.002:raise RuntimeError('Aperture changed')
a.output.mkdir(parents=True,exist_ok=False)
r=dict(before=before,review=review,source_observation=str(a.observation),
       source_sha256=hashlib.sha256((a.observation/'raw.png').read_bytes()).hexdigest(),
       motion_commanded=False,guards_unchanged=True)
def save():(a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    r['motion_commanded']=True;save()
    r['result']=arm.grip(.99,duration_s=1.)
except Exception as exc:r['error']=str(exc)
finally:
    arm.hold();boundary=time.time();save()
    pre=arm.state();frame,gate=wait_capture(arm,obs['camera'],after_s=boundary)
    r['after']=arm.state()
    r['observation']=save_observation(arm,obs['camera'],a.output/'observation',a.hub_root,frame,gate,pre,r['after'])
    save()
    if a.capture_all:
        from hub.multiview import snapshot_all
        r['multiview']=snapshot_all(arm=arm.name,output=a.output/'views')
        save()
print(json.dumps(r,indent=2))
