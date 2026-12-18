# Flask grasp evaluation v1

Created 2026-10-09. This document defines operator-labelled grasp episodes,
not a trained or automatic success detector. Freeze this file for a comparison;
the record command stores a copy and its hash.

## Unit of evaluation

An episode starts from an observed initial object placement and a verified robot
start. Reattempts within that placement belong to the same episode. Record the
number of closure attempts, total elapsed seconds, and human interventions.
Changing the object placement starts another episode. Record the actual policy
file used, the condition label and post-action evidence.

## Labels

- **success**: Before closure, the intended culture flask is visibly between the
  intended finger contact regions. After closure, current imagery confirms the
  same object remains between the jaws, and measured opening is distinguishable
  from the same session's empty-close measurements. Evidence must not show the
  flask knocked away or a different object gripped. This is grasp contact while
  the flask may still be table-supported; it does not certify load bearing.
- **failure**: The observation establishes an empty grasp, wrong object,
  displaced target, or a refused/failed motion that prevents reaching the grasp
  stage. Preserve the phase and error. A blocked attempt is not a success.
- **unknown**: Available observations cannot establish the above, including
  occlusion or missing post-close opening/image. Do not convert unknown to success
  because a command completed or `holding_something` is true.

For the first trial, inspect the empty-close range and sensor repeatability to
choose and record the quantitative separation required for opening evidence.
Until that criterion is resolved and preserved in the trial evidence, label an
otherwise plausible grasp unknown. A task-specific numerical specification can
be a new version of this file; do not pool different verifier hashes.

## Accounting

The summary groups identical policy hash, verifier hash and condition. All
recorded episodes including unknown remain in n. First-attempt success requires
success with exactly one closure attempt. Eventual success permits more attempts.
Intervention count is reported separately; assisted trials are not evidence of
fully autonomous operation. Diagnosis-only quickchecks are not grasp episodes.

## Scope

No lifting is required for this grasp-contact evaluation. Lifted-load stability,
transfer and placement require separate specifications and trials. No source
image, model probability or opened gripper alone proves the grasp outcome.
