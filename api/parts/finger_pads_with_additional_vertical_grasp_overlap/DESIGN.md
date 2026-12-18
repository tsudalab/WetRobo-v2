# Finger pads with additional vertical grasp overlap

**Status: proposed** · target: tool

## Problem

At tilted approach poses, stock-finger closure raised the lowest contact region and left the cap below the closed tips. Additional vertical contact-face overlap could preserve engagement when a sufficiently level wrist pose is unavailable; the observed software solution already succeeded once.

## Part

Print a matched pair of replacement contact pads using the stock Piper pad interface from its CAD. Extend the opposing gripping faces vertically at the tested approach orientation so the target retains contact as the fingers close, using the measured closure-related rise as the design envelope. Keep the faces opposed across the approximately 30 mm flask body and check the complete opening sweep against the table; derive interface details from the stock CAD rather than inventing mounting dimensions.

## Dimensions (mm)

- observed_free_air_lowest_tip_rise: 6.162
- observed_near_flask_lowest_tip_rise: 7.452
- flask_body_width_approx: 30
- stock_finger_travel_each: 35

Where the numbers come from:

- observed_free_air_lowest_tip_rise: Session 00000000-0000-7000-8000-000000000031: free-air closure audit.
- observed_near_flask_lowest_tip_rise: Session 00000000-0000-7000-8000-000000000031: second near-flask closure audit.
- flask_body_width_approx: Provided culture_flask catalogue: body_width_approx.
- stock_finger_travel_each: Provided gripper catalogue: finger_travel_each.

## How it mounts

Replace the stock Piper finger pads using their existing mounting interface.

## How to test it

Compare stock and printed pads at the same previously unsuccessful tilted pose: verify table clearance throughout closure, measure arm drift and retained cap overlap, and confirm a grasp by lifting the flask with visual evidence.

## Evidence

空中で同じ閉じ方をした場合、腕のずれは出ませんでした。

## History

- 2026-10-12 20:45 review, from a session: proposed
