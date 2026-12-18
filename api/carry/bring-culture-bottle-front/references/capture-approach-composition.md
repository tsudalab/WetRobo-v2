# Capture, measure, and approach

`scripts/move_and_plan_grasp.py::capture_plan_and_approach` imports the existing
`capture_views.capture_and_triangulate`, then calls `plan_landmark_and_move`.
Both lower APIs remain independently callable. The capture stage uses the same
saved frames for triangulation; its measurement path is handed over internally.

```sh
python carry/bring-culture-bottle-front/scripts/move_and_plan_grasp.py \
  --session SETUP.json --selections CURRENT_POINTS.json --output NEW_TRIAL \
  --lifts .04 --authorization 'Actual current target and scene reviewed'
```

This previews. Add `--execute` for an authorized approach, after current visual
landmark selection and scene review. No gripper closure or payload transfer is
implicit. The approach phase is fixed; session setup supplies arm, camera, hub
root, solver and keep-axis policy. No run path, pose, angle, target or scene review
is stored in code. `--tilts`, `--yaws`, `--candidate-index` retain their existing
meaning; tilts/yaws only apply when session `keep_axis` is false.

By default capture data goes to `NEW_TRIAL/capture` and approach data to
`NEW_TRIAL/approach`. `--capture-output` optionally preserves separate capture
and combined output locations. Do not provide `--measurement`; the composition
creates it. Every output must be new. `result.json` includes full lower reports,
stage verdicts, numerical measurements, timing and original image references.

`--ray-tolerance-m`, `--max-frame-age-s`, `--max-frame-span-s`,
`--max-condition-number` and `--max-measurement-age-s` are named evidence
thresholds. The existing capture stage requires stationary arm feedback and the
planner checks measurement age again before dispatch. Rejected measurement never
reaches planning. Search, image or numerical consistency never certifies object
identity, pad contact, attachment or support; these remain actual image reviews.
Caller selections must describe the present object, not an earlier displaced one.

Underreach, native interruption and unknown motion outcomes stay distinct and are
never upgraded to success. Partial receipts survive exceptions. The function does
not retry: after an unknown dispatch inspect the saved lower receipt and hardware;
changing the output name is not a recovery procedure.

Validation on2026-10-24:15 new hardware-free tests cover handoff, different arm
configuration, image evidence, rejected capture/triangulation, preview, underreach,
interruption, lost response with/without a lower receipt, reuse and overlapping
outputs.38 related tests pass. Live camera/planner trial
`microscope/microscope_to_table_20261024/composed113_preview` completed in3.011s,
with2.716mm ray residual per view and `preview_only`. Both marked images were
inspected and identify the newly displaced larger flask's red cap. No arm moved.

There is **no successful physical approach through this new composition yet**.
The preceding separate approach111 displaced the flask; clear112 left the open
hand away from it. Local image-to-gap correction is needed before another reach.
The3.011s preview is not a grasp/transfer time. No promotion was requested:
an integrated actual approach success with reviewed imagery is still required
under#255/#259.

The next capture/plan trial used this same entry, without manually handing off a
measurement: `microscope/microscope_to_table_20261024/composed117_preview`.
It completed in 2.988 s with `preview_only` and `motion_commanded=false`.
The actual head and side frames were reviewed: the larger target flask remained
on the table and the open fingers were clear. This is another integrated camera
and planner observation, not physical approach qualification. The independently
running local image-motion validation and its subsequent probe do not qualify
this capture/approach API for promotion either.

## Optional observed-tool correction

When the actual open tool does not align with its model, pass
`--tool-selections CURRENT_TOOL_POINTS.json --tool-landmark jaw_tip` (distal
fingertip midpoint) or `jaw_point` (pad midpoint). The composition imports the
existing triangulator a second time on the **same captured frames**, then passes
the measured tool landmark to `plan_from_landmark`. The lower planner compares
that point with the current runtime tool geometry and applies the resulting
local translation to the target. Camera transforms and stored tool geometry are
unchanged. Both original measurements and the correction remain in the result.

This option requires an open hand, reviewed landmark correspondence, unchanged
pointing, fresh measurements, a stationary same-pose capture, and correction
within `--max-tool-correction-m` (default 0.06 m). The lower helper separately
names its pose-change and frame-span limits. Non-axial tool landmark geometry is
refused, rather than silently discarding the transverse offset. Re-measure after
each move; the correction is not reusable calibration. Ray agreement cannot
resolve hidden fingers or prove contact. Existing native motion and receipt
classification are preserved.

48 relevant hardware-free tests pass, including changed pose/arm, stale or
rejected measurements, mismatched frames, excessive correction, landmark
semantics, shared-frame handoff, and refusal before dispatch. Physical trial121
used this entry for a corrected 50 mm hover: 17.796 s total, 2.14 mm controller
residual and `goal_unconfirmed`. Actual images showed the open hand clear and
the flask unchanged. This is progress toward alignment, not promotion evidence
or a completed grasp/transfer.

Trial123 re-measured tool/target in the same frames and approached pad height
zero: 17.926 s total, 2.48 mm residual, `goal_unconfirmed`. A subsequent bounded
closure124 returned the empty ratio 0.0014; the visual closure hypothesis was
wrong. The flask remained on the table. Retreat125 raised the closed empty hand
about 58 mm, and reopening127 returned 0.9914 at that clear pose. This correction
has **not** established a successful grasp and is not submitted for promotion.
Do not repeat the failed closure geometry based only on ray agreement.
