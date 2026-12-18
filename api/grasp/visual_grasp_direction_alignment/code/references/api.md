# Direction alignment API

Import `scripts/direction_alignment.py` using ordinary Python import mechanisms.
It uses only the Python standard library and issues no hardware commands.

`predicted_image_error(reference_line, observed_finger_line, modeled_start_line,
modeled_candidate_line)` takes four pairs of x,y points in the same display-image
convention. It adds the modeled angular change to the observed finger direction,
then returns its signed difference from the reference, modulo 180 degrees.
The model lines must come from current geometry and the accepted camera projection.

`choose_pointing_candidate(candidates, *, down_axis, max_tilt_deg,
max_jaw_drift_m, tolerance_deg)` accepts runtime predictions. Each item contains:

```json
{
  "id": "candidate-identifier",
  "tool_axis": [0, 0, -1],
  "predicted_image_error_deg": 2.5,
  "jaw_drift_m": 0.001,
  "pose_prediction_ok": true,
  "joint_limits_ok": true
}
```

These values only illustrate the schema. In particular, robot down is read from
the runtime frame; it is not necessarily negative z. Geometry flags must come from
the real public predictor and verified runtime joint bounds. The result selects
an id, not a joint target. The caller retains the corresponding checked flange
goal and axis, refreshes evidence and runs native path checks before dispatch.

The CLI accepts a JSON object containing the five keyword arguments and candidates:

```bash
python scripts/direction_alignment.py --input current_candidates.json --output new_selection.json
```

The output reports `motion_authorized=false` and `alignment_verified=false`.
An image-angle tolerance is a ranking preference, not an automatic physical
success criterion. Output files are not overwritten. If no candidates meet the
pose/bounds/tilt/drift constraints, `selected` is null; do not relax those inputs
just to manufacture a selected candidate.
