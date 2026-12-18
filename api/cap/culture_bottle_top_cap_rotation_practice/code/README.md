# Top-down cap rotation trial — interrupted, 2026-10-20

Requested outcome: grasp the culture-medium bottle cap from above and rotate it
360 degrees in place. **Not achieved:** no closure on the cap and no cap rotation
were executed. Empty-wrist rotation is separate evidence, not task completion.

## Configuration, observations, hypotheses, unknowns

- Current normal control excludes joint 6. That is a configuration fact, not a
  mechanical lock. The existing temporary commissioning procedure restored the
  original profile after every isolated wrist trial; native guards remained on.
- `run01/qualify_positive/report.json` measured +0.04684 rad isolated wrist
  response. `run01/qualify_negative/report.json` measured -0.04399 rad. The other
  five joints were unchanged in those qualification measurements.
- `run01/empty_roll60/report.json` requested +60 degrees with an empty hand and
  measured approximately +44.7 degrees before insufficient-progress refusal.
  This establishes neither a mechanical end stop nor a verified 360-degree range.
- `run01/vertical_contact/report.json` stopped at the public joint-segment limit.
  `run01/vertical_contact02/report.json` stopped on the additional approach-load
  monitor (joint 2 rise about 1.3844 Nm). Both trials kept the hand open.
- Local image-motion calibration had a 1.074-pixel offline holdout error, but its
  actual movement validation in `run01/local_map/validation04` failed the
  unchanged 2-pixel criterion: 2.632-pixel goal error, 2.492-pixel prediction
  error. Do not treat that map as validated. The accepted global camera transform
  was not changed.
- `fit_cap_axis.py` estimates a cylindrical axis from reviewed opaque depth cells
  and a manually reviewed silhouette width. Its 23.30-mm fitted radius and
  2.064-mm fit residual are model outputs, **not independently verified cap
  dimensions or grasp-centre accuracy**. `target_from_cap_top.py` likewise records
  seating depth explicitly as a hypothesis.
- The revised approach in `run01/axis_fit_contact/report.json` completed without
  load fault, with 5.17-mm reported position residual and 4.5-degree axis error.
  Actual imagery showed the bottle displaced sideways and the cap outside the
  fingers. This is a failed pre-grasp, not a successful top grasp. The hand stayed
  open. The first retreat plan was refused before motion. The revised
  `run01/retreat3/report.json` passed the existing increasing-clearance review
  and completed without a load fault (3.21-mm endpoint residual). Its image
  shows the empty fingers clear of the cap and the bottle still upright.
- Public `park` folded the empty arm and stopped without an exception. Its
  zero-pose tolerance was not reached: maximum driven-joint error 0.0537 rad
  (`run01/park/report.json`). Do not record exact zero as achieved. The final
  image shows the bottle upright and separate from the gripper.

The unresolved issue is alignment of the actual opposing finger surfaces and
the cap axis during approach. A model/camera mismatch is a hypothesis; these
images do not establish its cause. Before another cap approach, verify the
actual jaw centre and closing direction against imagery, update the displaced
target, and obtain a passing independent movement validation. Retrieve successful
and failed wrist trials separately before planning any bounded loaded rotation.

## Reusable diagnostic code

All four Python entry points have `--help` and perform no motion merely when
listed or inspected. `target_from_cap_top.py` and `fit_cap_axis.py` are read-only
hypothesis builders. `finish_local_map.py` invokes the existing guarded physical
validation workflow and therefore requires an owned lease and fresh reviewed
inputs; it is not an offline analysis command. See its validation report before
using any fitted map. `select_retreat.py` only adapts a reviewed search result
to the existing fresh-preflight input schema. No workflow here certifies the
requested cap rotation.

Full observations remain under `run01/`; images and arrays are local artifacts
excluded by the repository's existing ignore rules. Do not replay recorded
coordinates. Re-measure the current scene and use runtime arm geometry.
