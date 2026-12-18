# imaging_request_wait_handoff

**Status: tried**

Extend shared hub.imaging with request_and_wait, composing existing request/wait_done and returning both receipts; explicit request_id resumes without re-requesting. Fix wrong-sample done marking and ignore legacy done+sample_mismatch states.

## Measured results

Reproduced previous real-module bug in temporary files: done(sample-B) while sample-A waiting changed state to done. Shared fix and 7 isolated tests now pass: wrong sample, unnamed compatible PC completion, stale completion, timeout/resume without another request, replacement request, wrong resumed sample, legacy malformed completion. No live imaging request, service restart, lease or motion. Native changes saved as microscope/microscope_imaging_cycle/imaging.patch; tests and skill committed4d65ca08.

## Verdict

Software-only progress toward actual imaging cycle. Do not promote until a real placed sample completes imaging through this combined API. No complete cycle or deterministic physical pose recipe is validated.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_imaging_cycle`; left behind: approach_plan01/measurement/raw.png, approach_plan01/measurement/review.png, approach_plan01/views/head/frame.npz, approach_plan01/views/head/raw.png, approach_plan01/views/head-raw.png, approach_plan01/views/realsense/frame.npz, approach_plan01/views/realsense/raw.png, approach_plan01/views/realsense-raw.png, approach_plan01/views/side/frame.npz, approach_plan01/views/side/raw.png, approach_plan01/views/side-raw.png, approach_plan01/views/snapshot-1793114450061386258-head.png, approach_plan01/views/snapshot-1793114450061386258-realsense.png, approach_plan01/views/snapshot-1793114450061386258-side.png, approach_plan01/views/snapshot.png, level01/views/head/frame.npz, level01/views/head/raw.png, level01/views/head-raw.png, level01/views/realsense/frame.npz, level01/views/realsense/raw.png).

## Update notes (from the weekly refresh)

- 2026-10-28 (review, from a session): (imaging_request_wait_handoff) tried: Reproduced and fixed wrong-sample completion against temporary state files; seven isolated tests passed. Legacy done-plus-sample_mismatch is rejected, and retries resume the same request ID. No live PC handshake or service restart was performed; commit 4d65ca08 records the patch. Use the request-bound API after deployment and live handshake qualification; isolated tests establish software behavior only.
- 2026-10-28 (review, from labowner): (request-bound imaging handoff) Issue an imaging request and wait on that same request ID, resuming after timeout without issuing another request.
