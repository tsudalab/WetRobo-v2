# system/ — running and diagnosing the hub: connections, stop, recording

Come here when the trouble is the hub or the connection rather than the task: the arm cannot be reached, stop
needs checking, a move was refused and you want to see why, a move stalled, or a session should be recorded on
video. Most units are the record (`METHOD.md`: what was tried and how it ended) of one repair or one diagnosis.
The repairs themselves already live in `hub/` (for example `hub/coned.py` and `hub/armproxy.py`) and need no
call. Nothing in the table below asks the arm to move; the stop check sends a stop, which holds the arm where it
is. A "lease" is your turn on the arm.

## Start here

| you want to | use | how |
|---|---|---|
| find out why you cannot connect to the arm (connection refused, times out): check the connection without moving anything | [`inspect_connection`](inspect_connection) | `python api/system/rpc_diagnostics/inspect_connection.py --hub-root HUB --arm ARM --output OUT` (the script is kept in `rpc_diagnostics`) |
| check that stop really stops: that it cuts off programs already connected to the arm | [`verify-public-stop`](verify-public-stop) | read `SKILL.md`; `python api/system/hub_controller_recovery/verify_stop_cancellation.py --hub-root HUB --arm ARM --output NEW_DIRECTORY` |
| see why a move was refused as too close to something: get the video and pictures of the refused path | [`path_refusal_video`](path_refusal_video) | read `SKILL.md`; `hub.clearance.check_path(...)` returns `refusal_evidence` with the links |
| record a video of a session from a camera, and finish the video even after an interruption | [`recoverable_session_recorder`](recoverable_session_recorder) | `record_session.py --hub-root HUB --camera CAMERA --output OUT` (kept at `api/carry/deterministic_object_transfer_workflow/code/`); add `--finalize-only` to finish a broken recording |
| find out why the arm did not move or stalled after a command, before trying again | [`motion_response_diagnostic`](motion_response_diagnostic) | read `METHOD.md`; entry `diagnose_motion_response.py` (not in the unit; a copy is at `api/see/molmo_er_grasp/roll_api/`) |
| give the arm back (release it) and search the existing APIs in the same step | [`release_arm_then_search_apis`](release_arm_then_search_apis) | hub tool `release_arm` with `find_api_query` (`hub/mcp_server.py` → `tool_release_arm`) |
| get remote control of a Claude session back without losing its history | [`claude_remote_control`](claude_remote_control) | read `METHOD.md` |

## All units

| unit | in plain words | state |
|---|---|---|
| [`adopt_existing_arm_backend`](adopt_existing_arm_backend) | repair so the hub takes over an arm backend program that is already running instead of starting a second one | in use; adoption works live, does not explain every earlier controller failure |
| [`claude_remote_control`](claude_remote_control) | get remote access to a Claude session back, with its history, by forking the original session; no code | in use; check the remote side separately before calling it recovered |
| [`hub_controller_recovery`](hub_controller_recovery) | code, tests and notes for two hub repairs: taking over a running arm backend, and making stop cut off connected programs; holds `verify_stop_cancellation.py` | in use (tests present); stop checked with the arm standing still only |
| [`inspect_connection`](inspect_connection) | check whether this process can reach the arm service, first the network connection and then a read of the joints, without moving anything | in use; no verdict recorded |
| [`motion_response_diagnostic`](motion_response_diagnostic) | when a move stalls, compare what was commanded with how the joints and torque actually changed before trying again; no code in the folder | in use; no verdict recorded |
| [`path_refusal_video`](path_refusal_video) | skill: after a move is refused for being too close to something, get the video and pictures of the refused path to look at and share | in use (has `SKILL.md` and a test); reporting only, never moves the arm |
| [`public_arm_client_transport_diagnosis`](public_arm_client_transport_diagnosis) | trial that told "this shell is not allowed to open the connection" apart from "the arm service timed out"; holds a snapshot of `inspect_connection.py` | record of a trial (2026-10-27); the shell's network restriction was the cause, no robot fault found |
| [`public_stop_cancels_existing_clients`](public_stop_cancels_existing_clients) | repair so that stop cuts off commands from every connected program before holding the arm | in use; verified with the arm standing still only |
| [`recoverable_session_recorder`](recoverable_session_recorder) | record camera frames with time stamps during a session and make a captioned MP4; can finish the video after an interruption (`record_session.py`) | in use; no verdict recorded |
| [`release_arm_then_search_apis`](release_arm_then_search_apis) | give the arm back and, if asked, search the API list right after, keeping the release result even if the search fails; no code | in use; no verdict recorded |
| [`rpc_diagnostics`](rpc_diagnostics) | the connection check script (`inspect_connection.py`), its test and the written diagnosis | in use (test present); record: `inspect_connection` |
| [`systemd_microscope_viewer_service`](systemd_microscope_viewer_service) | keep the microscope model viewer web page running as a user service, apart from the agent session; no code | in use; the viewer refused connections at the last check (2026-12-01) |
| [`verify-public-stop`](verify-public-stop) | skill: check that stop cuts off programs already connected, without asking the robot to move | in use (has `SKILL.md`); arm standing still only |
