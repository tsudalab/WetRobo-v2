# Decisions API

**Status: tried** — use instead: Use measured target localization, empty-closure comparison, and visible object motion during lift for grasp verification.

Evaluate visual predicates on original, upright, cropped, and image-free conditions with independently reviewed labels.

## Measured results

Collected 40 frames and completed 39 real calls at approximately $0.0033 before quota interruption. On one frame, table-presence probability changed from 0.00 sideways to 0.86 upright and 0.92 cropped; cap attachment failed and an absent dish produced a false positive. A later two-condition bright-frame test missed the flask in both conditions.

## Verdict

Use for measured advisory comparisons with negative controls and separately reviewed crops; the observed predicates do not establish grasp state.

Tried by review, from a session on 2026-10-13; last updated by review, from a session 2026-10-13.
