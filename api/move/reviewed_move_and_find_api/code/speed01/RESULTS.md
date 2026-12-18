# Locked-cap maximum-stroke and speed trial, 2026-10-22

Partial. Maximum-goal API and exact geometry acceleration implemented; rapid
continuous loaded rotation remains unachieved. Never count requested angles as
measured progress or call the command range a physical limit.

- Empty maximum: requested-60degrees, measured-59.568006, reachedtrue,
  100.608seconds before the exact geometry acceleration.
- Loaded maximum `loaded_max_cycle4/turn`: requested+60, measured+28.208005,
  44.636123seconds; stopped on gripper aperture change.
- Reviewed continuation `remaining_cycle2/turn`: requested+31.791995,
  measured+31.267001,51.809905seconds. Endpoint residual0.524994degree, but
  orientation2.278degrees, jaw8.416mm and held joint2.148degrees exceeded task
  bounds; reachedfalse. No further turn commanded.
- Total loaded encoder angle59.475006degrees across two calls;96.446028seconds
  angle-API time, excluding review and recovery. Images support body co-rotation,
  not independent numeric bottle-angle measurement.
- No actual cap opening: operator confirms it remains locked. Actual downward
  error15.18degrees required explicit16degree supported-body trial acceptance;
  this is not the requested true-vertical screwing result.
- Release and retreat verified in three-camera sheets. All views crop the base;
  pre-release support used standing-start/no-lift/retained-height continuity,
  recorded as an explicit exception to direct base visibility guidance.
  After opening, both pads are clear and bottle remains standing independently.
- Fixed-axis40mm empty retreat refused before motion at4.03degree axis residual.
  `reviewed_vertical_move.py` with40mm upward jaw motion and5degree pointing
  change away from down passed normal native/articulated checks and retreated.

Relevant receipts: `remaining_cycle2/cycle.json`, `remaining-latency.json`,
`empty_retreat2/report.json`. Selection/speed details and software tests are in
`experiments/fast_tool_roll/README.md`. Promotion20261022-labowner-1bb52c requested
for the initial maximum-goal and exact-geometry implementation.

Final state: bottle still standing with cap intact after empty retreat and park,
verified in `park/after.png`. Native park returned `reached=false` with0.0546rad
worst driven-joint residual; arm is stationary folded, not exact zero. Own lease
released successfully (`lease-release.json`). Additional bounded-closure code
and results committed as e27377dd7;69tests+4subtests passed. Follow-up promotion
20261022-labowner-8b8574 requested and awaits the normal human review.
