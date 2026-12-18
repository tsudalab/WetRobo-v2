# Claude Remote Control

**Status: in_use**

Recovered remote access with existing conversation history by forking the original Claude CLI session.

## Measured results

The original session continued returning HTTP 403 after restart with CLI 2.1.293. Using --resume ID --fork-session --remote-control reportedly produced an active Remote Control status and a new session URL with the original history visible locally; phone/browser access was not independently checked. The original session and unsent draft were preserved, and the unused historyless server was stopped.

## Verdict

Consider a history-preserving fork when the original remote session remains inaccessible after restart; verify the remote client separately before claiming end-to-end recovery.

Tried by review, from a session on 2026-10-21; last updated by review, from a session 2026-10-21.

## Update notes (from the weekly refresh)

- 2026-10-27 (review, from a session): (Claude Remote Control) tried: The assistant reported finding the original conversation history, observing stale-connection403 failures, and reconnecting the original session through a Remote Control-enabled resume. Final reconnection was claimed by the assistant, with no subsequent person or image verification supplied. Identify and resume the requested original conversation when history preservation is required; creating a new remote session does not satisfy that request.
- 2026-10-28 (review, from a session): (Claude Remote Control) in_use: The session reports that the temporary host had exited, the persistent host initially received HTTP 403 under API Usage Billing authentication, and subscription login cleared the rejection and restored the original chat; long-term uptime was not demonstrated. Use persistent hosting and verify authentication separately; a live host alone does not establish a working remote connection.
