# Bounded contact-search trial

Run12 on 2026-10-18 tested the operator's proposal to search small candidate positions with an empty open gripper. The physical trial remains **interrupted; contact and grasp are not confirmed**. Do not promote this as a proven grasp skill.

Use the site's own lease, current registration, runtime vertical, tool geometry and public motion adapters. Inspect RGB and target identity before reaching. Camera depth provides an uncertain candidate, not a certified transparent-object centre. `plan_contact_offset.py` projects the accepted camera-forward direction onto the current support plane and proposes a 10–30 mm horizontal search step. It performs no motion. A positive distance means farther from the camera.

```sh
python plan_contact_offset.py --hub-root HUB --arm ARM --camera CAMERA --distance-m 0.02 --output candidate.json
```

Execute a candidate only through the workspace's `experiments/position_calibration/move_capture.py`, after a clear retreat if contact was possible. `body_contact.py` calls the native bounded contact-search API, preserves native load/torque/tracking/workspace/lease guards and captures the resulting state and image. Before closing, use the per-finger review skill and require lift imagery before calling anything a grasp.

Run12 observations:

- Side camera registration passed independent table/base checks (4.04 degrees, 86.64 degrees). No overhead camera was used.
- A 20 mm bounded descent stopped after 16.228 mm with `load_event_unclassified`; joint 3 signed load change was about +0.502 Nm. The load relaxed after hold. Neither contact localization nor bilateral grasp geometry was established.
- After a measured approximately 49 mm vertical retreat, the tool moved approximately 19 mm farther from the camera for a requested 20 mm candidate.
- The next 30 mm descent was refused before dispatch. The two blocking pixels visibly belonged to the white microscope support, so they were not excluded. A proposed 12 mm return toward the camera was also refused at the occupied starting margin.
- The empty arm was sent through the normal public park adapter. Use the final outcome and lease-release receipt for its actual result; a park request alone does not prove exact zero.

The helper files require the existing WetRobo workspace modules (`position_calibration`, `molmo_er_grasp`) and runtime hub; they are not a standalone hardware driver. Run12 image selections and crop coordinates are evidence only, not reusable coordinates. The accepted camera transform and hardware profiles were unchanged. The earlier wrist self-depth review was tied to its own pose and is invalid after movement.

The next trial needs a fresh approach that leaves clearance for the entire tool beside the microscope, plus a way to distinguish actual finger contact from a transient arm-load event. No submission or successful replay is claimed.
