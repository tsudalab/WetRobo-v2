"""Close once from a fresh per-finger review, then publish actual settled imagery.

Created 2026-10-19. Uses the shared contact criterion and public guarded close.
An aperture above empty is only a candidate; lifting must verify attachment.

Reuse audit 2026-10-25: find_api returned flask-grasp-and-lift,
carry-reviewed-payload and supported-turn-cycle. Existing grasp-from-above.close
already calls this adapter. Expose the public grip timing arguments here so
those callers retain the same per-finger criterion and controller implementation.
Defaults preserve previous timing; shorter timing requires physical validation.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
import numpy as np


def close_reviewed(*, hub_root, observation, interpretation, output,
                   duration_s=1., settle_s=1.2, stationary_trial_reason=None):
    """Run the existing guarded close from paths or an interpretation mapping.

    Importable for TopGrasp orchestration; CLI behavior and native guards remain
    unchanged. The observation identifies the arm; current feedback is read.
    An explicitly justified stationary trial retains a negative visual verdict
    without inventing visible contact. This is a guidance exception under the
    workspace protocol, not grasp proof; native lease/load guards still run.
    Reuse audit 2026-10-28: close_verified_pose and close_occluded implement
    older cap-only trials. Extend this public grip/capture adapter instead of
    copying their motion or imposing their historical cap dimensions.
    Reuse audit 2026-10-29: find_api and TopGrasp point back to this adapter.
    An explicitly reviewed stationary trial may accept settling since its image;
    retain the measured pose change rather than the legacy 0.0015-rad refusal.
    The current-image trial reason and native lease/load guards remain required.
    """
    hub_root, observation, output = map(Path, (hub_root, observation, output))
    sys.path.insert(0,str(hub_root))
    root=Path(__file__).parents[2]
    sys.path.insert(0,str(root/'skills/review-grasp-contact/scripts'))
    sys.path.insert(0,str(root/'experiments/position_calibration'))
    from contact_review import evaluate_contact_review
    from hub.motion import Arm
    from hub import identity,leases
    from empirical_motion import save_observation
    from settling import wait_capture
    obs=json.loads((observation/'report.json').read_text())
    review=(dict(interpretation) if isinstance(interpretation,dict)
            else json.loads(Path(interpretation).read_text()))
    im=observation/'raw.png'
    review.update(image_path=str(im),image_sha256=hashlib.sha256(im.read_bytes()).hexdigest(),frame_s=obs['frame_s'])
    decision=evaluate_contact_review(review,now_s=time.time())
    if not decision.get('closure_candidate') and not stationary_trial_reason:
        raise RuntimeError(str(decision))
    arm=Arm(obs['after']['arm']);leases.renew(arm.name,identity.load_token(arm.name))
    pose_change=float(np.max(abs(arm.q()-np.array(obs['after']['q_rad']))))
    if pose_change>.0015 and not stationary_trial_reason:raise RuntimeError('Pose changed')
    # A stationary trial may deliberately start with a narrower reviewed gap
    # around a small shoulder. Preserve measured aperture and the negative
    # contact verdict; do not force a full reopening beside nearby fixtures.
    if arm.gripper()<.9 and not stationary_trial_reason:raise RuntimeError('Expected open gripper')
    output.mkdir(parents=True,exist_ok=False)
    r=dict(before=arm.state(),review=review,decision=decision,motion_commanded=False,grasp_confirmed=False,
           stationary_trial_reason=stationary_trial_reason,
           observation_joint_change_rad=pose_change,observation_age_s=time.time()-obs['frame_s'],
           started_s=time.time(),requested_duration_s=duration_s,requested_settle_s=settle_s)
    def save():(output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    save()
    try:
        with arm.tabletop_contact('close') as guard:
            try:r['motion_commanded']=True;save();r['result']=arm.grip(0,duration_s=duration_s,settle_s=settle_s)
            finally:r['contact_load']=guard.report()
    except Exception as exc:r['error']=str(exc)
    finally:
        arm.hold();r['hold_completed_s']=time.time();save()
        pre=arm.state();f,gate=wait_capture(arm,obs['camera'],after_s=r['hold_completed_s']);r['after']=arm.state()
        r['observation']=save_observation(arm,obs['camera'],output/'observation',hub_root,f,gate,pre,r['after'])
        r['empty_closed_ratio']=arm.profile['gripper']['empty_closed_ratio']
        r['elapsed_s']=time.time()-r['started_s'];save()
    return r


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root','observation','interpretation','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--duration-s',type=float,default=1.,help='Public grip command ramp duration')
    p.add_argument('--settle-s',type=float,default=1.2,help='Public grip feedback observation duration')
    p.add_argument('--stationary-trial-reason', help='Explicit guidance exception; preserves the actual visual verdict and authorizes no lift')
    print(json.dumps(close_reviewed(**vars(p.parse_args())),indent=2))


if __name__ == '__main__':
    main()
