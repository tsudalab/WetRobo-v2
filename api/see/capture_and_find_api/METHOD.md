# capture-and-find-api

**Status: in_use**

Entry see/molmo_er_grasp/capture_views.py::capture_and_find_api; CLI --find-api-query. Composes current capture_views or capture_and_triangulate with imported hub.apis.search (MCP find_api implementation). One durable capture_search.json retains every stage verdict, current state, images, measurement numbers, search hits/errors and elapsed time. No motion or result dispatch.

## Setup

see/molmo_er_grasp/capture_views.py; test_capture_and_find_api.py; see/multiview_snapshot/SKILL.md

## Measured results

Commit2abeffc8;20 robot-free composition/triangulation tests. Actual search_capture419 completed catalog first0.677s then snapshot stage2.307s, total2.985s; three current cameras, stationary arm, image links reviewed. Promotion20261024-labowner-00a159 requested only after live composition success.

## Verdict

Use search_first=True or CLI --search-first for recurring find_api -> snapshot sequence. Read-only composition does not certify object support or10second transfers.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): 18 relevant robot-free tests pass. Live capture_search126 completed stationary three-camera capture plus catalog search in3.189s; actual images reviewed, empty closed hand raised clear and flasks table-supported. Returned open_empty_recovery was used as open127. Live optional measured branch capture_search128 completed in3.472s with2.716mm ray residual per view and search results. Marked head/side images inspected. Capture status remains needs_image_review; not automatic identity/grasp or transf
- 2026-10-24 (labowner, verdict): Use this entry for the next capture followed by catalog lookup. Search failure never erases camera evidence or repeats capture. Existing output refused. No ten-second transfer claim.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp`; left behind: run12_reverse_range/hover_alignment_actual.json).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 235 in `api/see/capture_and_triangulate_reviewed_point/code/`, 418 in `api/models/molmo2_er/code/`, 111 in `api/carry/deterministic_object_transfer_workflow/code/`, 1 in `api/see/reviewed_robot_self_depth/code/`, 16 in `api/move/guarded_tool_roll/code/`, 10 in `api/grasp/timed_gripper_close/code/`, 1 in `api/contact/bounded_signed_contact_seek/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (capture-and-find-api) in_use: Eighteen tests passed. Live camera/catalog trials126 and128 completed in 3.189 s and 3.472 s, with actual images reviewed. Commits 6411f6651 and 14769e5fa; promotion 20261024-labowner-eea848 pending. Use for current observation plus discovery; successful camera/catalog execution does not validate a grasp or transfer.
- 2026-10-24 (labowner): what (as this caller put it): Existing capture_views.py::capture_and_find_api extended with search_first=True; imports hub catalog and existing capture API, preserves both stage results/timings and fresh arm/images. Default capture-first remains compatible.
- 2026-10-24 (review, from a session): (capture-and-find-api) in_use: Search-first capture427 completed in 2.880 s. Existing capture/search implementations were reused rather than duplicated; discovery results were not executed automatically. Use when current observation and relevant API discovery are both needed, retaining separate search and physical-state judgments.
- 2026-10-25 (review, from a session): (capture-and-find-api) in_use: 2.88–2.98 s for search plus three views; 20 no-arm tests pass. Use instead of calling find_api and then snapshot_all by hand.
