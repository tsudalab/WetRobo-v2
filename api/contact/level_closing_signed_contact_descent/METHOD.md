# level-closing-signed-contact-descent

**Status: tried**

Extend existing hub.contact_seek with optional level_closing by calling native Arm.plan_path, native waypoint_commands and the existing signed-load executor. Existing CLI accepts --level-config; no new force threshold, motion limits or duplicated controller.

## Setup

Native hub/contact_seek.py plus workspace contact/contact_seek/run.py. Runtime patch retained in contact/contact_seek/level-closing-contact.patch; all arm-specific axes/config read at run time.

## Measured results

19 offline tests and15 subtests pass after migrating old kit tests to current hub executor. Fixed trailing-warning/torque-sample selection bug exposed by tests. Real147 stopped after2.497mm signed joint3 rise0.513Nm; max encoder/model closing tilt0.353deg. Real150 with existing motion-gain baseline stopped after2.886mm on joint4 delta-0.275Nm; max tilt1.329deg. Both post-hold loads relaxed and pose shifted; no stage support established.146 failed before motion because selected pixel was not on a large depth plane. Evidence experiments/microscope_imaging_20261107/stage145-level-contact-preview through stage150-outside-contact.

## Verdict

Level-path/load-stop composition executes and preserves receipts, but near-stage contact identity remains unresolved. Do not treat detector event or fitted tabletop plane as stage support. Current task continues via outward reposition; no autonomous microscopy cycle proven.

Tried by labowner on 2026-11-07; last updated by labowner 2026-11-07.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/contact_seek`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 40 in `api/contact/bounded_signed_contact_seek/code/`, 5 in `api/contact/native_path_contact_audit/code/`, 4 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-11-07 (review, from a session): (level-closing-signed-contact-descent) tried: Nineteen offline tests plus fifteen subtests passed. Physical trials147 and150 stopped after 2.497 mm and 2.886 mm, with relaxed post-hold load and pose changes; neither established support. A trailing-warning record that hid a torque sample was fixed. Use measured progress, signed load and post-hold evidence together; short stopped descents and tabletop-plane classification do not certify microscope-stage support. Use instead: Resolve the actual finger, payload and stage relationship before release or further recovery motion..
