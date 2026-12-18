# Motion-response diagnostic

**Status: in_use**

Diagnose a stalled motion by comparing commanded joints, measured encoder changes and torque updates before deciding whether another motion is justified.

Tried by review, from labowner on 2026-10-13; last updated by review, from labowner 2026-10-13.

## Update notes (from the weekly refresh)

- 2026-10-13 (review, from a session): tried: A September 20 record showed +0.04578 rad measured motion for a +0.05 rad command, with the other five joints unchanged and no torque exceedance. October 9 records also showed partial motion, but response was inconsistent; the later software exclusion traced to a large homing failure. Use isolated command-response evidence to assess whether a bounded capability trial is justified; historical partial motion alone does not establish reliable operation or authorize permanent enablement.
