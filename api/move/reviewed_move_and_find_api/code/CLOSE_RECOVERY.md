# Reviewed close and empty recovery

`grasp_turn_cycle.close_and_prepare_recovery` imports
`TopGrasp.close_with_evidence` and `recover_empty_close.recover`. It does not
copy closure, camera, or motion implementations. Runtime arm/camera configuration
and the current measured closure determine the branch; no stored grasp pose is
replayed.

```bash
python experiments/cap_rotation/grasp_turn_cycle.py \
  --run NEW_COMBINED_RUN --empty-recovery-config CONFIG \
  --grasp-run CURRENT_GRASP --contact-review ACTUAL_CONTACT_REVIEW
```

The single report retains both stage receipts, measured aperture/reference,
decisions and image links. A measured empty close returns
`needs_recovery_review`; inspect its new images before continuing:

```bash
python experiments/cap_rotation/grasp_turn_cycle.py \
  --run SAME_COMBINED_RUN --empty-recovery-config SAME_CONFIG \
  --recovery-review ACTUAL_EMPTY_REVIEW --retreat-m .04
```

The retreat amount is a reviewed trial argument, not a portable recommendation.
Alternatively supply a reviewed bounded depth/lateral correction. Neither branch
closes again or rotates automatically. A nonempty closure still needs visual
attachment review. Interrupted/unknown dispatches retain intent and cannot be
replayed. A changed configuration path is rejected even for observation refresh.

Physical evidence: `experiments/bottle_inward/resume32-combined/report.json`
on2026-10-23 measured empty0.0014, captured all three cameras, and after an actual
review opened to0.9714 and completed the40mm empty retreat through the lower API.
Earlier `fast-combined20` and `fast-combined22` exercised the same composition.
This verifies the failure/recovery branch, not a successful new grasp or full
rotation. The current rotation attempt remains incomplete.

`resume44-combined` subsequently took the nonempty branch at0.6357.
Fresh images confirmed opposing cap contact; `resume45-loop` measured29.494deg
with visible bottle following. Later the cap slipped out while stationary and
opening became0.0014. The loop rejected changed aperture before release.
This is evidence for both composition branches, not stable repeated rotation.

Offline checks: `test_grasp_turn_cycle.py`,
`skills/grasp-from-above/scripts/test_grasp_from_above.py`, and
`skills/supported-cap-loop/scripts/test_recover_empty_close.py`. Keep native
torque, tracking, workspace and lease guards active.
