# Camera-near flask to microscope, 2026-10-18

## Latest continuation: run02

The operator permits any grip/orientation provided the cap never points down.
That constraint remains active. No target closure, lift or placement occurred.
The empty hand approached the cap, but the actual image showed only the left
finger overlapping it and the gap displaced to the right. Closing was withheld.

Necessary local image calibration was attempted through the existing Python
workflow, but its first translation was refused before dispatch. Pose-bound
SAM reviews identified attached rails, housing and finger roots misclassified
as obstacles. The first-stage resume also exposed a missing timing file after
an initial preflight refusal; the collector now initializes it before motion
and permits recovery only when no saved receipt indicates motion.

`escape_up_left3` records a reviewed empty upward retreat. Clearance stayed
above its initial value, crossed the ordinary margin and remained beyond it.
The measured displacement was approximately [29.9,34.6,32.9] mm in this robot
frame, with 2.52 mm endpoint residual. The fresh image shows the empty fingers
clear of the unchanged upright flask. See the reusable
`skills/review-empty-upward-retreat/SKILL.md` and its predicate tests.

Native `calibrate_mount(record=false, wrist_turns_rad=[0])` measured 165 degrees,
but comparison overlays did not align the modeled tool with the real fingers.
This unvalidated estimate was not installed; no camera transform, registered
mount or actuator guard was changed. The unresolved physical tool/model
correspondence prevents reliable near-target and loaded-route certification.
`mount_diagnostic.json` records this concrete blocker. Do not treat a local
image fit, pose prediction or permissive grasp orientation as transfer proof.

The native park finished at 1792288037.792 s. The empty gripper was open and
the arm stationary; exact zero was not reached (largest driven-joint residual
0.0546 rad). The lease was released. Fresh capture at 1792288073.450 s still
shows the source flask in its original position with its cap upward. The
continuous recording preserves the actual approach, empty recovery and park;
it is not evidence of a successful transfer.

Resume by resolving that correspondence with supported measured procedures,
then review fresh finger contact, real lift, whole payload/cap orientation and
supported release. Existing small-flask geometry and archived endpoints are
not authority. The original microscope placement objective remains incomplete.

## Initial preflight: run01

User requested moving the flask near the camera onto the microscope. The current
source was interpreted as the large foreground pink-cap flask carrying tag 11,
not the small flask beside the microscope. No source contact, grip, lift or
placement was dispatched. Do not report this task as successful.

`run01/baseline` and `clear_observation` preserve actual images and depth. The
source lower body/base is outside the side-camera frame. Overhead capture
returned no fresh stream. Existing small-flask dimensions and saved grasp poses
do not identify this foreground object's geometry.

Native calibration status passed table/base physical checks (3.61 degrees and
86.64 degrees). Fresh tag agreement was 1.3 mm/0.1 degrees. No calibration,
mount, capability, workspace, torque or tracking guard was modified.

Native acquisition performed zero/home. One guarded 100 mm upward empty-tool
translation cleared the microscope-stage view. `view_clear/report.json`
contains native path, articulated sweep and measured final state. The stage
appeared empty in the resulting actual image. Parking is separately recorded.
Native parking completed at 1792286152.682 s with the empty gripper open
(0.9914) and stationary folded arm. Driven joint residual to exact zero was
0.05341 rad; this is a settled parked state, not exact zero. The lease was
released. Fresh final imagery still showed the flask at its original location.

The final whole-source SAM segmentation reached raw image x=719 in a
720-pixel-wide frame (`source_full_segmentation.json`), corroborating the
visually clipped body/base. Its mixed-depth centroid is not a complete payload
measurement and was not used to authorize movement.

Explicit source-cap pixels gave a median registered point
[0.03737, 0.21231, 0.53752] m and depth 10th–90th percentile
0.43289–0.43733 m. These are run measurements, not replay coordinates. Local
table/support regions implied cap height 145.64 mm; the inference assumes an
upright flask and correct surface correspondence. Stage plane offset MAD was
2.81 mm. A pose search found 17 numerical source cap hypotheses. Upright
placement optimization did not preserve upright attitude (best numerical
orientation deviations remained 16–47 degrees, with some invalid plans).

An alternative flat-placement endpoint search evaluated 438 workspace-admissible
hypotheses and found 22 numerically valid candidates with long-axis tilt below
15 degrees. Cap-to-body-center 80 mm and flat cap height 25 mm are explicitly
unmeasured engineering hypotheses. These results do not certify a grasp, full
body footprint, support contact or a connecting loaded route. Full object
orientation, including rotation about its long axis, remains unverified.

This first run stopped with a clipped source body. In the later authorized
continuation, conservative geometry hypotheses were considered alongside the
operator's cap-direction constraint. Fresh full-envelope review is still needed
after any real lift; never execute the archived endpoint search as a motion plan.

## Reusable read-only commands

`measure_regions.py --help` measures explicit normalized raw-image regions and
publishes an unchanged-image annotation. `pair_targets.py --help` derives an
upright cap/support hypothesis from current measurements. `search_flat_placement.py
--help` searches native pose predictions with explicit geometry hypotheses and
no actuator calls. All observations/selections belong to this run only.

No success submission or replay was requested. Other preexisting workspace
changes were left untouched.
