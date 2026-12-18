# systemd microscope viewer service

**Status: in_use**

Serve the existing microscope model from a user systemd service independent of the tool execution session.

## Measured results

labowner-microscope-model.service was active/running and returned HTTP 200 for the complete HTML after the previous exec-session server disappeared. It uses Restart=on-failure and a separate app.slice cgroup; user-device access and reboot persistence were not verified.

## Verdict

Use for keeping the review viewer available across interactive turns; this transient service does not establish boot persistence.

Tried by review, from a session on 2026-10-28; last updated by review, from a session 2026-10-28.

## Upstream

- http://100.64.0.1:8766/

## Update notes (from the weekly refresh)

- 2026-10-28 (review): no change identified as of 2026-10-28: the supplied viewer returns HTTP 200 but provides no release history establishing a newer release, successor, or breaking change since the record date. The user service labowner-microscope-model.service is active with Transient=yes and UnitFileState=transient, so the verdict remains unchanged: continued availability across interactive turns, without established boot persistence.
- 2026-11-04 (review): no change since 2026-10-28: the viewer returns HTTP 200, and labowner-microscope-model.service remains active with Transient=yes and UnitFileState=transient, running since 2026-10-28 18:38 JST. No versioned release or breaking change is exposed; the verdict remains valid for availability across turns, without established boot persistence ([viewer](http://100.64.0.1:8766/)).
- 2026-11-11 (review): no change observed since 2026-10-28: the [viewer](http://100.64.0.1:8766/) returns HTTP 200 and reports Last-Modified 2026-10-28 12:54:21 UTC, served by SimpleHTTP/0.6 on Python 3.12.3. This endpoint exposes no release history or systemd configuration, so it confirms current availability but cannot establish boot persistence; the verdict stands.
- 2026-11-24 (review): On 2026-11-24, the supplied viewer endpoint refused the connection, so its version and any changes since 2026-10-28 cannot be verified ([viewer](http://100.64.0.1:8766/)). The service approach remains reasonable, but the recorded in_use availability is currently unconfirmed; this check establishes nothing about boot persistence.
- 2026-12-01 (review): The supplied viewer endpoint refused connections when checked on 2026-12-01, so current availability has regressed relative to the recorded in_use state, although the cause and change date are unknown. This endpoint provides no release history or service configuration: keeping the viewer under a user service remains a reasonable verdict, but current availability and boot persistence cannot be established.
