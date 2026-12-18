---
name: rack-holes
description: Find which holes of a tube rack an object fits into and which are free, from calibrated camera pictures (top-down view of the deck), and check before letting go that a held tube is really down in a hole and not resting on its rim.
---

# rack-holes — free holes of a rack, and "is it in?" before letting go

Two questions came up when a 50 mL tube had to go into the blue rack on the left table (firstbench, 2026-12-02):
which holes fit the tube (the rack has two hole sizes and nothing said so; a tube was pushed at a small hole for
half an hour), and whether the tube is really down in the hole before the gripper opens (a tube resting on a rim
a few millimetres deep was let go twice and fell twice).

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/see/rack-holes")      # or your workspace's see/rack-holes
import rack_holes
out = rack_holes.free_holes(29.5, "arm4")            # object diameter in mm, the arm whose frame you work in
out["free"][0]["centre_m"], out["free"][0]["up"]     # centre on the top deck, the hole's axis (the arm's true up)
out["pictures"]                                      # top-down views of the deck: look before choosing
verdict = rack_holes.insertion(hole, top_m, body_m, length_mm=115, object_dia_mm=29)
verdict["verdict"]                                   # in / shallow / above / outside (on the rim)
```

The hub tool `rack_holes(arm, diameter_mm, rack)` calls `free_holes`. From a shell:
`python3 rack_holes.py free --diameter-mm 29.5 --arm arm4`, `... holes --camera front --arm arm4`.
`carry/right-bottle-from-reviewed-cap` uses both as its phases `free_holes` and `check_insertion`.

- `free_holes` groups the round holes it sees into kinds by size and returns the free holes of the smallest kind
  that fits, plus the too small, the occupied and those whose rim was mostly unseen. A kind fits when its nominal
  size (recorded with the rack) is at least the object's diameter, or with none recorded, when its measured size
  is at least 88 % of it.
- `insertion` needs two points on the held object's axis in the arm's frame (the top, and a point on the body
  just above the deck, picked in two current pictures and triangulated, e.g. with
  `cap/cap_rotation/triangulate_reviewed_point.py`) and the length from the top point to the bottom. The bottom is
  hidden once it is in the hole, so it is placed on the axis. It refuses nothing: on anything but `in`, lift,
  re-centre and lower again before opening. `offset_at_deck_m` says where the axis met the deck relative to the
  hole's centre: aim that much the other way.
- `follow(before_rgb, before_uv, after_rgb, near_uv)` finds, in a later picture, the spot picked in an earlier one
  (a held tube's cap top), searching around where the arm's motion says it went (`project(camera, arm, point_m,
  frame)`); `triangulate({camera: (frame, uv)}, arm)` makes the point from two or more cameras. The tube unit's
  `seat` phase uses these to check a tube after lowering it without anyone picking points again (2026-12-03).

## A rack of many alike holes (microtube racks): `grid`

```python
g = rack_holes.grid(5, 16, "arm3", "green_microtube_rack")   # rows across the short side, columns along the long
g["map"]                   # one string per row: "o" seen open, "." not seen open (a tube stands in it, something
                           # lies across it, or no camera saw it); row 0 / column 0 are nearest the arm's base
site = next(s for s in g["sites"] if (s["row"], s["col"]) == (3, 4))
site["centre_m"], g["up"]  # the hole's centre on the top deck, and its axis
g["complete"]              # False: the open holes span fewer rows or columns than asked - numbers may be shifted
g["pictures"]              # each camera's picture with every site drawn (green open, orange not): look first
```

Why: holes all look alike, and eyes count them wrong. On 2026-12-10, asked for "the empty hole next to the tube",
a local model's two cameras picked the same hole 3 times in 96, and asked for a rack's four corner holes Qwen3.8
and Gemma-4 31B each came out one or two holes off in one camera and far off in the other. `grid` puts the holes
`holes()` finds in every camera on the deck together and fits a rectangular lattice through them; every site is
then a hole by row and column, also where nothing open was seen. On the green rack (left table): side alone found
all 5 x 16 (pitch 13.1 x 13.0 mm, fit 0.6 mm rms); front saw 11 columns; both together 1.9 mm rms - the two
cameras disagree by about 2 mm.

- A microtube rack's holes (11 mm) are smaller than `holes()`'s default smallest radius (6 mm) and were not found
  at all: record `hole_dia_mm` with the rack; `grid` then looks for radii around it (`hole_radii`).
- A "." is not proof of a standing tube: tell it from a lying one in the picture, or point at the tube by eye
  (tip-in-cameras `point_by_eye`) and take the nearest "." site for its place across the deck - the eye's
  height, the grid's place.
- The deck height decides where the sites fall (see Accuracy above). Two cameras' lattices cannot settle it on
  their own: paired one hole over they meet as well at another height (22.4, 27.9 or 33.2 mm for the green rack,
  rays 0.6-1.5 mm apart). Something that is not periodic settles it - the orbbec's side view of the rack's wall.

## A rack's facts

Kept with the object registry (hub tool `describe_object`, field `rack`): `colour` (blue, green, yellow, red, or
`hue` ranges), `deck_height_mm` (the top deck above the table) and, if a person or the product sheet knows them,
`hole_dia_mm`. `blue_rack`: blue, deck 54.8 mm (a hole centre picked in front and side and triangulated for arm4,
rays 0.08 mm apart; 2026-12-02).

## How it measures

First, the default colour mask selects the connected region with the most
enclosed gaps, then the most colour pixels. This prevents unrelated same-colour
caps or camera housings from expanding the rack's projected bounds. The returned
`image_selection` describes the choice; a reviewed `image_regions[camera]`
normalized raw-image box overrides it. Multiple racks or disconnected rims can
still require that explicit selection. Component selection is a visual proposal,
not proof of rack identity.

The camera's picture is turned into a top-down view of the deck's plane: the arm's own table (where the closed
fingertips touch it, along the arm's true vertical) raised by the deck height, through the accepted camera
transform. Circles are found there, kept only when a ring just outside them is the rack's colour, and refitted to
the edge points along their rim. Depth is used only to see whether something stands up out of a hole.

## What was tried (2026-12-02, front camera, blue rack)

- **The deck from depth**: no. On a lattice of holes the iPhone's depth mixes the deck with the table seen through
  the holes and puts the whole rack within 2 cm of the table. The deck height comes from the rack's record.
- **Gaps in the colour mask, fitted on the deck plane**: small holes came out as clean 17 mm circles, but most large
  holes show the lower deck (blue) through them and were never a gap; the ones found were cut by straight edges.
- **Top-down view and circle finding**: two kinds, about 15 mm (6 holes) and 27 mm (6 holes), the large ones the
  kind a 50 mL tube went into. Sizes read 1-3 mm small: past the hole the strong edge is the deck's underside seen
  beyond its inner wall. Fitting only the camera's side of the rim scattered more (24-29 mm). Hence the 88 % rule.
- The two tubes standing in the rack hide their holes; those holes are simply not listed, never guessed.

## What depends on this bench

The deck height and colour of each rack (recorded once per rack); the table height along the arm's vertical
(`frame.table_up_m` in the arm's profile, 0.3895 m on firstbench's tables); a calibrated camera that sees the rack.
A centre is only as good as the deck height: at the front camera's 22-degree slant, 2 mm off moves it about 5 mm
along the view.

## Fast start in a new place

1. Record the rack: `describe_object(name, rack={"colour": ..., "deck_height_mm": ...})`; measure the deck height
   from one triangulated point on the deck (`deck_height_from_point(arm, point_m)`).
2. `holes(camera, arm, rack)` once per calibrated camera that sees it; open the picture and check that the green
   circles sit on the holes. If the mask misses the rack, record its `hue`.
3. Then `free_holes` before each placement and `insertion` before each release.

Tests: `python -m pytest test_rack_holes.py` (a synthetic slanted picture of a rack; no robot).

## Hindsight

### 2026-12-03 — right table

The initial `free_holes` call returned no holes: same-colour objects outside the
rack enlarged the deck projection until it produced no top view. Restricting the
image to the actual rack recovered usable large-hole candidates. The default now
selects the connected colour region by enclosed gaps before projecting; tests
include distant blue distractors and a solid blue object larger than the rack.
The manual region is optional recovery, not a required per-run setup step.

The placement attempts also moved the rack and confused rim contact with seating.
Remeasure the moved rack, match the selected hole in both views, and use the
existing insertion measurement with the tube's actual axis before release.
The detector change has offline validation; this episode did not achieve a
successful physical tube placement and does not certify automatic rack selection.
