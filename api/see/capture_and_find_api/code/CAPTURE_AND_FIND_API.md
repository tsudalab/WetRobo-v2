# Capture current views and search the API catalog

`capture_views.py::capture_and_find_api` reuses `capture_views` or the existing
`capture_and_triangulate`, then imports `hub.apis.search`, the implementation
behind MCP `find_api`. Lower APIs remain separately callable.

```sh
python experiments/molmo_er_grasp/capture_views.py \
  --hub-root HUB_ROOT --output NEW_CAPTURE \
  --find-api-query 'current task or next capability' --find-api-limit 4
```

Add `--selections CURRENT_POINTS.json` for exact-frame reviewed triangulation.
For capture only, `--regions REGION_BOXES.json` supplies detail crops. Arm defaults
to `arm1`; `--arm` and runtime camera discovery allow other setups. No run paths,
poses, pixel selections, object identity or grasp state are baked into the code.
The query is required rather than inferred from a past run. Measurement limits
retain their existing named arguments (`--ray-tolerance-m`, frame age/span and
condition-number limits).

`NEW_CAPTURE/capture_search.json` contains both stage results, times, current arm
and opening measurements, original image references, and any triangulation
numbers. Catalog hits are suggestions; none is executed. The capture status is
preserved even when search fails. Inspect `stages.find_api.status` separately;
the CLI exits nonzero for a stage error. Failed capture still permits a read-only
diagnostic search. Existing output directories are refused and nothing retries.

Validation on 2026-10-24: 18 related hardware-free tests pass, covering normal
and measured capture, rejected measurement, capture/search failure, evidence
preservation, invalid inputs, and repeated-output refusal. The first integrated
live use was `experiments/microscope_to_table_20261024/capture_search126`:
stationary three-camera capture and catalog search completed in 3.189 s. All
three image panels were inspected; they showed the empty closed tool raised
clear after retreat125, with the flasks on the table. The search returned the
existing `open_empty_recovery` API, subsequently used for reopening127.

The optional measured branch was also used live as `capture_search128` after
reopening: 3.472 s, exact-frame triangulation returned a usable candidate with
2.716 mm per-view ray residual, and the catalog returned existing approach APIs.
Both marked camera images were inspected. The result remains
`needs_image_review`; ray consistency is not physical accuracy certification.

This validates live capture plus search. It does not validate a grasp, the
observed-tool correction, or a ten-second microscope transfer.
