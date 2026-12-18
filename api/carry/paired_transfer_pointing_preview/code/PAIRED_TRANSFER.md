# Preview a grasp through the intended transfer

`paired_reach.py::preview_transfer` extends the existing paired grasp/destination
checker. It starts with a source candidate, then imports the existing public-API
pose predictor for each jaw waypoint. Each next plan starts from the preceding
predicted endpoint. A frozen read-only adapter exposes kinematics, bounds and
measured setup; it has no actuator methods. The shared kinematic model is restored
to measured feedback even when prediction raises an exception.

```sh
python experiments/microscope_stack/paired_reach.py \
  --hub-root HUB --arm ARM --grasp-candidates SOURCE_PLANNING_REPORT \
  --waypoints JAW_WAYPOINT_HYPOTHESES.json --max-plane-tilt-deg 10 \
  --output NEW_REPORT.json
```

The waypoint file is a list of robot-frame jaw points in metres. Select these
from current source and destination measurements and label offsets as hypotheses.
The CLI compares the source report's zero-lift candidates, preserving their
indices. It keeps the existing source/destination ray-based CLI available too.

`reachable` means every endpoint passed the existing strict numerical predictor.
`plane_tilt_candidate` additionally compares the nominally sampled object-plane
tilt with the named criterion. That calculation assumes an initially level plane
rigidly attached at the hypothetical source grasp. In particular, a flask that
leans against another object after falling does not establish that assumption.
Neither flag authorizes motion, verifies grip/contact, or checks collisions,
unseen objects, stage footprint containment, actual feedback or execution time.
Fresh grasp, motion and support reviews remain necessary.

On 2026-10-24, `transfer100_preview.json` in the microscope-to-table experiment
evaluated `grasp98preview` against explicit stage waypoint hypotheses. Vertical
grasp candidates could make a 35 mm lift but failed the next endpoint's position
and axis criteria. Candidate14 (45-degree tilt, zero yaw) passed all endpoints
but predicted up to18.32 degrees of plane tilt; candidate19 predicted31.74.
Neither passed the 10-degree diagnostic criterion. No arm moved, no physical
transfer was certified and no promotion was requested for this addition.

Seven robot-free tests cover hypothetical state chaining, refusal propagation,
tilt relative to the source, named thresholds, actuator exclusion and model
restoration on planner errors. The first actual read-only run exposed missing
kinematic methods on the frozen adapter; those were added before the recorded
completed preview. This is a planning aid, not a demonstrated faster transfer.

The optional `--optimize-pointing` imports `level_destination.plan_level_destination`
at each waypoint instead of keeping one pointing direction. The existing optimizer
was extracted into a callable function; its legacy body-centre CLI remains.
`jaw_offset_from_body` is the source robot-frame vector from the selected body
reference to the jaw. Actual FK tool direction, rather than requested direction,
determines the predicted jaw position. The fit reports both position and normal
errors even if its numerical solver terminates successfully.

`--candidate-indices`, `--max-jaw-error-m`, `--max-nfev` and `--source-normal`
control the comparison. A supplied source normal is preserved, not automatically
made vertical. Without one, the source is hypothesized level. Nominal samples
through every segment still determine the plane criterion; a level endpoint does
not excuse a tilted intermediate path. Excess jaw error stops the chain even if
the lower planner accepts the optimizer's shifted flange goal.

Read-only trial102 found that the former small-flask candidate14 reached a final
normal error of0.418deg, but its transfer reached20.595deg intermediate tilt.
Vertical candidate4's optimized stage hover missed the requested jaw point by
13.231mm, so the chain stopped despite the lower pose being valid. Fresh enlarged
images103 showed that the fallen small flask was resting on its narrow side;
the default level-source assumption is unsuitable for that current object.

An alternative broad-face-supported larger flask was measured in trial104/107:
two-view cap rays differed by0.710mm (not absolute position accuracy). Source
candidate1 in105, tilt60/yaw90 with3.414deg modeled closing-line elevation, passed
the hypothetical transfer106 with7.222deg maximum sampled tilt,3.653mm maximum
jaw error and2.855deg final normal error. Candidate2 failed at7.541mm jaw error.
The stage points remain explicit hypotheses; full body footprint and supported
release are unverified. No10-second cycle is established by this preview.

Sixteen robot-free tests cover the sequential planner and extracted optimizer,
including actual-versus-requested axis, numerical success with invalid pose,
intermediate tilt despite zero endpoint fit error, jaw mismatch, and model restore.
