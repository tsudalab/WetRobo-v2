# Combined discovery and body-face review, 2026-10-25

The existing `TopGrasp(find_api_query=...)` / CLI `--find-api-query` already
imports `hub.apis.search` before its current-state action. Use that entrypoint;
do not precede each attempt with another standalone MCP search. Directive123
was acknowledged after actual675 and676 used the combined command.

The grasp CLI now forwards optional `--face-roll-direction {-1,1}` to the
existing `HubAlignmentAdapter(direction=...)`. Omitted means both directions,
unchanged. Runtime prediction still selects the angle. No controller, geometry,
physical threshold or fixed pose was added. This direction choice is based on
an observed stall, not a claim that the joint is disabled.

Validation: 79 robot-free tests passed across test_grasp_from_above.py and
test_grasp_search_continue.py. New CLI cases cover omitted/negative/positive
directions and no implicit repeat after a correction. No promotion requested.

## Actual evidence

- Before675: own labowner lease; empty open arm at674 hover. Current calibration
  independent checks passed for head0.48deg and side0.55deg. RealSense transform
  remains refused; used only as an image, not as robot coordinates.
- `body675_face/receipt.json`: one search/current-pose/face-correction result.
  Search0.687657s. Runtime positive70deg roll achieved2.715deg; native joint6
  torque5.252Nm stopped it. Native6.632s total. Head image barely changed.
  Marked `stalled` at1792871441.857573; external contact was not established.
- `body676_face/receipt.json`: same combined entrypoint with negative direction.
  Search0.724748s. Runtime selected-66.394282deg, achieved-65.782006deg,
  remaining-0.612276deg, native9.658732s. Native endpoint criterion remained
  false; preserve that result. Images show substantial rotation and unchanged
  supported flask, but a diagonal finger line relative to the short body end.
  Final verdict `face_correction_interrupted`; no descent or closure.
- Final overview:
  http://100.64.0.1:8090/analysis/labowner/snapshot-1792871607180136011.png

Both scripts finished; no pending selection or motion. Latest measured wrist
q6=-2.08371377rad is archival evidence, never a next-run target. Hand remains
empty at hover, flask on table, microscope stage empty. Body-face alignment,
actual opposing pad contact and whole-object lift remain to establish before
transfer. Neither a grasp nor a ten-second transfer leg succeeded in these runs.

The earlier671 correction remains important: the bright rectangle near the cap
in RealSense is a flask reflection, not a finger pad. Select actual moving black
fingers. Do not restore the invalid669 contact interpretation.
