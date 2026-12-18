---
name: verify-public-stop
description: Diagnose and verify cancellation of existing clients after public stop without requesting robot movement.
---

Use the destination's existing hub proxy and armclient APIs. Read
`system/hub_controller_recovery/STOP_CANCELLATION.md` for the measured
failure and repair. `find_api` identified the shared `hub/armproxy.py`; the fix
belongs there, not in a caller-specific replacement or new movement constraint.

For an already intentionally stopped arm on the caller's existing lease:

```bash
python system/hub_controller_recovery/verify_stop_cancellation.py \
  --hub-root HUB --arm ARM --output NEW_DIRECTORY
```

The only actuation is public stop holding the measured current position. The
probe tests cancelled-client authentication, a nonexistent command, and read
access. It does not exercise a moving stop or prove transfer capability.
Interpret transport exceptions by type; a timeout is not proof of cancellation.

The successful live stationary probe stop324 took0.1115s with measured joint
change0rad. See the method document's fast-start steps and bench dependencies.
After a physical collision, resolving command cancellation alone does not
establish that the fixture and fingers are clear to move.
