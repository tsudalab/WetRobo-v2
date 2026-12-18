# conservative_cloud_gap

**Status: in_use**

Use conservative bounding-box clearance to restrict expensive face-distance calculations while retaining every cloud point in the decision.

## Measured results

Archived benchmarks were 11.5× faster for passing geometry and 5.3× faster for refusal geometry; all ten acceptance/refusal decisions matched exhaustive calculations. Integration into translate.py passed six geometry tests and five existing cycle tests, including sampling-allowance coverage.

## Verdict

Use to accelerate payload clearance decisions with the actual sampling allowance included; reported distances are conservative lower bounds rather than exact nearest distances.

Tried by review, from a session on 2026-10-13; last updated by review, from a session 2026-10-13.
