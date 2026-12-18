---
name: reviewed-fixture-contact
description: Execute an explicitly authorized, load-monitored approach near a reviewed rigid fixture using unchanged public actuator guards.
---

Use `experiments/camera_near_flask/execute_reviewed_contact.py` after a recent
pose-bound native check and articulated sweep. The operator must have
authorized fixture contact until load rises. Review the native nearest point
on the actual image; supply a tight box identifying the fixture. A geometric
proximity refusal is retained as evidence, not interpreted as measured contact.
The articulated sweep normally must pass. With explicit contact authorization,
`--review-articulated-contact` additionally verifies every below-margin sample's
nearest obstacle lies in the reviewed fixture region; other refusal types fail.

The adapter requires a valid plan, unchanged pose and aperture, recent camera
evidence, bounded displacement and workspace compliance. It calls public
`Arm.move_by` inside `Arm.tabletop_contact`; torque, tracking and lease guards
are unchanged. It holds and records settled imagery after completion or fault.
There is no automatic retry. Inspect each actual finger and any displaced target
before continuing. Arm torque is a contact proxy, not fingertip pressure.

First observed 2026-10-19, run14/contact_align1: empty pointing change completed
without load fault, axis error 0.7 degrees and flange residual 5.68 mm. Actual
image showed the fingers in a lateral orientation. This is not grasp or placement
certification. In body_approach1 the light flask tipped horizontally before any
closure without crossing the load threshold. Stop using the old target and
reobserve after such displacement. No load fault does not prove no contact.

## Fast start in a new place

Read robot facts, calibration readiness, current lease and the operator's contact
scope. Measure targets and obtain fresh geometry checks. Review the fixture point,
then execute one bounded public move and inspect its new image. Setup time at
another bench has not been measured.

## What depends on this bench

The current evidence projection assumes the side camera's clockwise 90-degree
display convention. Boxes and poses are run inputs and must never be replayed at
another pose or bench. The calibration transform must already be accepted.
