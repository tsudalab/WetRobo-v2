# Current multiview object envelope

`current_view_hull.py` captures the current arm/cameras and intersects reviewed
convex silhouette cones in robot coordinates. It imports `capture_views`,
`captured_frames`, `silhouette_halfspaces`, and `intersect_payload`; it does not
reuse a former grasp transform or assume no pivot since a former observation.

```sh
python experiments/stage_support_review/current_view_hull.py \
  --hub-root HUB --arm ARM --selections CURRENT_OUTLINES.json --output NEW_RUN
```

Selections contain `cameras`, mapping each registered camera to `polygon`
(normalized raw image points), `complete_object_enclosed: true`, and a nonempty
`review`. Include occluded portions conservatively. The outlines are hypotheses
from the current scene, not defaults for another run. Inspect the new overlays:
`hull.json` returns `needs_outline_review`, vertices, runtime-vertical height
interval, original capture path, numerical padding, and image links.

`--padding-px`, `--max-frame-age-s`, and `--max-frame-span-s` are named parameters.
Pixel padding is an engineering hypothesis, not a calibration uncertainty bound.
Unbounded or inconsistent cones fail. A geometrically bounded intersection alone
does not prove complete enclosure, support, contact identity, or safe release.
The command never moves the arm and always reports `release_authorized: false`.

Optional `support` in the same selection JSON adds a current gravity-footprint
audit. Supply `camera`, a normalized raw-image outer `polygon`, measured
`height_alternatives_m`, `review` and the `evidence` paths for those heights.
The existing `audit_support_envelope.planar_margins` measures every current hull
vertex against each support alternative. `support_projection` returns plane-gap
intervals, signed whole-volume boundary margins and an overlay (yellow support,
cyan/orange projected volumes). Negative margin means projected overhang.
No former rigid attachment transform is used. Outer boundaries can contain
holes or occupied fixture regions; this is not a base-contact or stability test.

To propose the smallest horizontal translation that contains the entire current
volume within every supplied support alternative, reuse the measured result:

```sh
python experiments/stage_support_review/current_view_hull.py center \
  --hull CURRENT/hull.json --output NEW_PROPOSAL.json \
  --margin-m 0.005 --max-translation-m 0.12
```

`propose_centering` uses runtime vertical, imports the existing footprint audit,
and returns the proposed displacement and before/after margins. Infeasible fits
and excessive translations are reported without motion. The named boundary
margin is a planning hypothesis, not calibrated uncertainty. The rigid
translation prediction must be checked after any actual movement; it does not
approve an arm path, stability, support contact, release, holes or fixtures.
Nine robot-free tests cover rotated frames, simultaneous support alternatives,
translation bounds, and objects too large to fit.

Actual `hull259` on 2026-10-24 used fresh current head/side outlines after
`contact258`. The lower envelope was 0.535796 m. With the two unresolved measured
stage heights 0.542882 and 0.559745 m, whole-volume margins were -92.835 and
-95.183 mm. The overlay placed much of the flask's gravity footprint outside
the stage's left boundary. This motivates lifting and repositioning before
another support search, rather than interpreting continued descent as support.
These values are observation evidence, never defaults.

[Current support projection](http://100.64.0.1:8090/analysis/labowner/current-support-hull259-head.png)

Six robot-free tests include known overhang in rotated runtime frames, projection
onto the plane, and rejection of inconsistent support heights. Successful
placement remains unverified; no new promotion is requested.

First actual measurement: `microscope_to_table_20261024/hull245`, 2026-10-24.
The head/side overlays enclose the visible whole cap-held flask and the occluded
cap region. Their 2 px padded cones produced 32 vertices and a robot-vertical
height interval 0.554204–0.710198 m. Those values belong only to that observation.
Existing stage estimates differ by about 17 mm, so this is not support proof.
Three robot-free tests verify known-volume bounds and refusal of unbounded and
inconsistent constraints. No successful placement or promotion is claimed.
