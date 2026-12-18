# label_depth_plane_orientation

**Status: tried** — use instead: Use fresh visual comparison and report orientation uncertainty when the label plane cannot be reliably identified.

Estimate a printed bottle label's facing direction from a selected flat depth region and compare it with the target camera and saved starting direction.

## Measured results

RealSense trials reported an approximately 11° initial offset reduced to 2°, with a 0.7° return difference; another reported a 10.5° initial offset, 10.8° observed rotation, 0.4° remaining offset and a final same-region return difference of 0.3°. Fresh images supported the qualitative facing and return judgments; independent angular accuracy was not established.

## Verdict

Use for label-facing estimates when the selected depth surface corresponds to the label, retaining a consistent physical patch and independent image review.

Tried by review, from a session on 2026-10-29; last updated by review, from a session 2026-10-29.

## Update notes (from the weekly refresh)

- 2026-10-30 (review, from a session): (label_depth_plane_orientation) tried: The three sessions reported starting offsets of about 0.9°, within about 1°, and about 0.6° respectively; all described the label as already nearly camera-facing. Use to identify an already-facing starting condition; these sessions do not establish independent sub-degree measurement accuracy.
