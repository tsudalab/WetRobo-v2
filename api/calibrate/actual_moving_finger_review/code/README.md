# Flask grasp attempt, 2026-10-10

Status: **not grasped, not lifted, not submitted as successful**.

## Current operator policy and live continuation

The latest operator instruction permits contact with the table during tabletop
retrieval, as well as with this light stable target. `--table-contact` now opts
the approach/retreat/grip runner into support-plane exclusion plus measured
arm-load monitoring. Other objects retain their geometry checks. Current API
feedback is arm torque and jaw opening, not finger pressure. See
`../../skills/tabletop_contact/SKILL.md` for the implemented distinction.

Verified in this continuation: the previously blocked retreat achieved 48.88 mm
up without a load stop. Opening reached 0.9914, with estimated target movement
0.37 mm. A 20 mm pad-height descent passed geometry but stopped on a 0.672 Nm
wrist-load rise while fingers were open. Contact with the table versus flask
was not conclusively identified. The last second of that segment showed a
0.509 Nm wrist-load increase. A subsequent checked retreat achieved 47.26 mm
up with no load stop and 2.93 mm endpoint residual. The arm is now raised, open
and empty; this supersedes the paused near-table end state below.

The current localization limitation is object height: both body and cap return
tabletop depth. A body-height question is pending to correct the table-ray
position proxy. Do not replay the old uncorrected target or call the torque
stop a successful grasp.

Earlier diagnosis (2026-10-10): see `../gripper_geometry/README.md`. The common
hub's measured-opening geometry inconsistency is fixed and regression-tested.
The present retreat refusal is table depth behind the transparent flask, not
the self-depth implicated in an earlier descent: 19.14 mm initial clearance
versus 20 mm required, increasing to 68.07 mm at the candidate endpoint. No
motion was dispatched, no calibration was altered, and no table points were
erased to pass the check. The arm remains closed empty at the paused pose.

## Target contact and displacement policy (2026-10-10)

The operator permits contact with the intended light, stable flask. Existing
target-only `final_ignore=['culture_flask']` permits the final approach contact;
table, other objects, default clearance margin and torque guards remain active.
This permission does not resolve the outstanding gripper/self-depth refusal.

`target_motion.py` measures two fresh accepted detections before and after
descent, open and close; raised alignment also refreshes the target state. Reports
include the table-plane displacement vector and estimated distance. A provisional
10 mm threshold (including observed repeatability) invalidates the old target
and stores a candidate support position from the new observation. Missing,
ambiguous, repeated or inconsistent measurements hold the workflow. Close now
requires a successful descent with a stable target and a new matching observation.
Interrupted/failed descent and alignment invalidate readiness before dispatch.
An invalidated horizontal target cannot be reused by `--vertical-only` descent.

Retargeting produces a candidate object position, not an executable trajectory:
the next procedure is a checked 50 mm vertical retreat, fresh raised alignment,
fresh path check and descent. These steps are not automatically dispatched by the
tracker. Candidate positions must not be replayed later. Exact masked observation
images are saved locally and on the member analysis page.

Limitations: observations are at action checkpoints, not during motion. A
transparent flask's mask-centre table-ray intersection is a position proxy;
parallax, rotation and segmentation changes can mimic translation. Repeated
observations measure repeatability only, not absolute accuracy. The 10 mm tolerance
is provisional and should be replaced by a measured grasp tolerance. Physical
tracking has not been validated; no motion was made to test this policy change.

Offline validation: `python -m unittest discover -s experiments/flask_grasp -p
'test_target_motion.py' -v` covers small/noisy motion, large motion, threshold
uncertainty, missing/repeated observations, tilted vertical, stale closure,
invalidated descent, and successful readiness. Hardware integration remains
blocked by the previously recorded geometry refusal.

## Operator-directed continuation

The operator proposed lifting 50 mm before moving left toward the flask and
descending again, to avoid pushing it along the table. Continued from the measured
paused pose (no reset). The first hub-approved vertical retreat achieved 46.12 mm
up with 0.43 mm lateral displacement. Fresh camera-based alignment requested
44.01 mm horizontally and reached within 1.36 mm, with only -0.12 mm vertical
change. This used the measured table intersection; the operator's approximate
100 mm left estimate was not executed as a fixed distance.

A separate pure vertical descent reached within 2.48 mm. Images were reviewed,
then the gripper closed to 0.0071 again: **empty**. No object lift occurred.
The subsequent 50 mm vertical retreat was refused before dispatch: 19.1 mm
clearance against the unchanged 20 mm hub margin. The refusal includes the
starting pose, so a route intended to withdraw can still be rejected. No margin
was reduced and no joint-level bypass was used.

Current end state supersedes the earlier attempt below: arm stopped at this
second pre-grasp pose, fingers closed empty, flask on the table; lease released.
The latest tool overlay still shows silhouette/model disagreement. Admin
inspection of geometry and permitted retreat handling is needed before motion.

`recover.py` contains the vertical and raised-horizontal procedures and their
timestamped measured reports. Its optional contact-height ray correction is an
unexecuted hypothesis: translating a table-ray intersection upward is not the
same as intersecting the ray with an elevated object surface. The read-only
attempt to evaluate this stopped because no catalogue match was accepted
(visible flask match 0.866). The hypothesis has not established the failed
grasp's cause or a corrected target and must not be treated as verified.

## Earlier attempt

Setup checks passed. Side calibration was registered. A fresh labelled
`culture_flask` detection found the transparent object, using its table support
estimate rather than its depth centroid. The arm completed public `go_zero()`
(zero then home), opened, and reached a downward hover using public
`move_to(tool_axis=-vertical)`: 3.19 mm position error and 0.8 degree axis error.
Both the hub path check and an additional existing rotating open-tool envelope
audit passed before that motion; the latter's minimum clearance was 51.1 mm.

The empty closure baseline was 0.0014. A first descent, with pad centre 30 mm
above freshly measured support, passed the hub's unchanged path check with
target-only final exclusion and reached within 2.31 mm. The side and overhead
images were reviewed before closing. Closing returned 0.0071, essentially empty;
the flask was still on the table. No lift was attempted. The 30 mm height was a
contact hypothesis, not a measured object dimension, and did not work.

The fingers were reopened. The flask's image position changed across the attempt;
the next plan re-localized it. A revised 18 mm pad-height diagnostic was NOT
executed: check_path returned 15.6 mm clearance against its 20 mm requirement.
The refusal point `[0.3247, -0.0714, 0.7441]` (historical evidence only) projects
through the current accepted calibration to raw side pixel `[443.9, 395.2]`.
Hub `locate(point=[444,395], part=true)` selected the gripper finger itself
(box `[410,375,474,410]`), visually confirming self-depth in the obstacle cloud.
The hub's gripper overlay also showed model/silhouette disagreement.

Per workspace instructions, do not creep around a model-related refusal, alter
the collision margin, erase extra obstacles, or use joint commands. An admin
must inspect mount/camera alignment and open-finger self-exclusion in the hub.
`hub/calibrate.py --mount --record` is the documented mount check; the precise
cause has not been established, so a new mounting angle is not asserted here.

The arm was stopped with fingers open at the last pre-grasp pose and its lease
released. The flask remains on the table. Images and the selected refusal point
are on http://100.64.0.1:8090/analysis/labowner.

## Reusable evidence and scripts

- `zero.json`, `hover.json`, `baseline.json`, `close.json`, `descend.json`:
  measured first attempt and public API results.
- `descent-*.json`: subsequent read-only diagnostic and refusal evidence.
- `refusal_projection.json`: rejected obstacle reprojected into the image.
- `run.py`, `descend.py`, `contact_check.py`, `diagnose_refusal.py`: saved
  procedures, including contact hypotheses that are not a proven grasp policy.

Before resuming, fix and validate the hub geometry, re-read current robot facts,
localize the moved flask again, and measure its contact geometry. Never replay
the historical positions or assume the 18/30 mm hypotheses are valid elsewhere.
