# Supported-cap loop validation, 2026-10-23

The software and native integration were checked and corrected. A loaded
physical loop was not run, and no start/end-only qualification was issued.

## Findings corrected

- The public calibration transform requires an Nx3 array. The former single
  3-vector failed with a matrix-dimension error (`runtime02/report.json`).
  `runtime03/report.json` records acceptance after the correction.
- Roll requires a driven axial wrist, but the position-axis solver and pose
  predictor rejected that layout. They now support the two existing Piper
  layouts while preserving measured q6 throughout Cartesian planning. No
  profile, actuator-enable flag, gains or motion guards changed.
- Native object detection returns rejected as well as accepted candidates.
  A nonempty candidate list no longer means a self-part mask was accepted.
- Review cameras are explicit and bound to the same configuration used for
  captures; omitted/mismatched camera lists are rejected before motion.
- `observe()` refreshes an aged pending review without repeating an action or
  adopting a moved pose as the original anchor.
- Qualification requires distinct run IDs and revalidates retained image
  observation, camera, contact and timing evidence. Copied runs, false contact,
  missing views, expired review evidence and nonfinite angle values fail.
- An initial capture failure returns a durable fault receipt. Retrying the run
  does not repeat a dispatch.

## Verification

```sh
WETROBO_HUB_ROOT=/home/user/src/google/wetrobo-hub \
  /home/user/miniforge3/envs/robot-test/bin/python -m pytest -q \
  cap/supported-cap-loop/scripts \
  cap/cap_rotation/test_pointing_solver.py \
  see/molmo_er_grasp/test_validate_pose.py
```

Result: 73 passed in 2.50 s. This includes native transform contract tests using
temporary calibration records, without hardware commands. Skill validation and
whitespace checks also passed. The test command's paths are this site's tooling,
not robot motion constants.

## Live evidence and limits

The normal own-lease handover completed zero/home; reported worst home error was
0.011 rad. Native independent calibration checks passed for side (0.29 degrees)
and head (0.91 degrees). RealSense remains refused for motion coordinates.

`runtime03/report.json` is a motion-free audit on the leased arm. It uses the
current measured state and real FK model for a 40 mm upward planning probe.
Both modeled five- and six-joint layouts produced valid Cartesian predictions
and preserved q6. The six-joint layout was a frozen model test only: it changed
neither the live arm object nor a registry file and exposed no actuator methods.
Measured joint readings before and after the audit were unchanged.

The normal public roll API refused because runtime `driven_joints` excludes
joint 6. Prior temporary commissioning trials are not permanent registration;
this verification did not enable it or claim loaded repeatability. The supported
rotation/regrasp loop, full angular interval, bottle slip and physical speedup
therefore remain unverified.

Actual three-view audit image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792683960689641380.png

The shared hub fix is preserved in
`cap/supported-cap-loop/references/hub-pointing.patch` and must accompany the
updated `see/molmo_er_grasp/validate_pose.py`. Other existing hub edits
were not included in this patch.

## End state

`park01/report.json` records a public park attempt and settled final capture.
It stopped near zero with `reached=false`, worst driven-joint residual 0.0534 rad;
this is not an exact-zero success. The measured opening was 0.9771, native loads
remained within limits, and a final three-view snapshot showed an empty,
stationary gripper separated from the bottle. No cap manipulation occurred.
The own lease was released after that review.

Final image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792684289346512501.png
