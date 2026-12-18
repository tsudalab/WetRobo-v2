"""Public entry for the existing reviewed object pipeline; no copied geometry.

The sibling shared experiment contains the reusable adapter and tests. This
skill entry only exposes its Python functions and CLI at a discoverable path.

Reuse audit 2026-10-28: find_api returned object_pipeline/model_scene and the
reconstruct-3d-scene skill; these are imported below. The additional suggested
hub.export_package packs skills, hub.apis discovers APIs, and
reach-reviewed-fixture-pose/verify-public-stop concern robot motion. None is an
object reconstruction implementation. This entry does not replace those APIs.
"""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'microscope/microscope_free_space'))
from object_pipeline import benchmark_objects,collect_benchmark,main,reconstruct_object

__all__=['reconstruct_object','benchmark_objects','collect_benchmark']

if __name__=='__main__':raise SystemExit(main())
