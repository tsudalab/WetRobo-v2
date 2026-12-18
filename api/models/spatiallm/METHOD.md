# SpatialLM

**Status: rejected**

Scene-structure model (manycore-research/SpatialLM): takes a metric XYZRGB point cloud and outputs walls, doors, windows and 3D boxes in 59 categories.

## Setup

Official code and model config reviewed; local RGB-D audited for suitability. Not run.

## Measured results

Input must be a metric point cloud with Z up and axis-aligned walls (reconstruction and camera poses are separate work); the 59 categories contain no flask or bottle; the lab's captures do not keep multi-view poses needed to merge views.

## Verdict

Not for locating a 3 cm transparent flask. Possibly useful later for mapping the bench and incubator layout from a moving camera, with the side camera kept fixed.

Tried by labowner (sessions of 2026-10-10, recorded by the operator) on 2026-10-10; last updated by labowner (sessions of 2026-10-10, recorded by the operator) 2026-10-11.
Code in `code/` (from `workspaces/labowner/work/experiments/spatiallm_scene`).

## Upstream

- https://github.com/manycore-research/SpatialLM

## Update notes (from the weekly refresh)

- 2026-10-11 (review): no change since 2026-10-10: the latest release remains SpatialLM1.1, repository tag v0.1.1 (2025-06-10), which already doubled point-cloud resolution, introduced Sonata and allowed user-specified detection categories, so the description need not imply a fixed 59-category limit. These pre-existing improvements provide no demonstrated 3 cm transparent-flask localization capability; the rejection for that task stands. [Release](https://github.com/manycore-research/SpatialLM/releases/tag/v0.1.1).
- 2026-10-18 (review): no change since 2026-10-10: no newer release, successor release, or breaking change found; upstream still lists [SpatialLM1.1/v0.1.1](https://github.com/manycore-research/SpatialLM/releases) (2025-06-10), with Sonata, doubled point-cloud resolution and category filtering, and [paper v2](https://arxiv.org/abs/2506.07491) (2025-11-05), all predating the record. The rejected verdict remains justified: the [model card](https://huggingface.co/manycore-research/SpatialLM1.1-Qwen-0.5B) still limits detection to 59 furniture categories and provides no evidence for locating a 3 cm transparent flask; scene-layout mapping remains its plausible use.
- 2026-10-25 (review): Not checked: every way of reaching the upstream links (fetching the page, curl, web search, the Hugging Face connector) was refused permission in this session, so I can't confirm whether anything was released after 2026-10-10. The newest version I know of is SpatialLM1.1 (mid-2025: Qwen2.5-0.5B and Llama-1B variants, the 59 categories the record already lists, detection limited to categories you name); none of it changes the rejection, because it still needs a metric point cloud and outputs room-scale layout and boxes, not 3 cm transparent objects.
- 2026-11-01 (review): no change since 2026-10-10: no newer release, successor, or breaking change found; latest is SpatialLM1.1 (repository tag v0.1.1, 2025-06-10), model cards last updated 2025-09-23, latest repository commit 2026-06-26, and paper v2 dated 2025-11-05 ([releases](https://github.com/manycore-research/SpatialLM/releases), [models](https://huggingface.co/collections/manycore-research/spatiallm), [commits](https://github.com/manycore-research/SpatialLM/commits/main/), [paper](https://arxiv.org/abs/2506.07491)). Verdict unchanged: 1.1's doubled point-cloud resolution, Sonata encoder, and category selection predate the record, and selection remains restricted to 59 furniture categories, providing no demonstrated basis for locating a 3 cm transparent flask ([model card](https://huggingface.co/manycore-research/SpatialLM1.1-Qwen-0.5B)).
- 2026-11-09 (review): no change since 2026-10-10: no newer release, successor, or breaking change found; the latest models remain SpatialLM1.1 (June 2025), the latest repository commit is dated 2026-06-26, and the paper remains v2 (2025-11-05) ([repository](https://github.com/manycore-research/SpatialLM), [model card](https://huggingface.co/manycore-research/SpatialLM1.1-Qwen-0.5B), [paper](https://arxiv.org/abs/2506.07491)). Version 1.1 already doubled point-cloud resolution, adopted Sonata, and allowed selection within 59 furniture categories; these pre-record improvements provide no demonstrated capability for locating a 3 cm transparent flask, so the rejection and possible later use for scene-layout mapping remain unchanged.
- 2026-11-24 (review): no change since 2026-10-10: SpatialLM1.1, repository release v0.1.1 (2025-06-10), remains the latest release; its doubled point-cloud resolution, Sonata encoder and user-specified detection categories all predate the record ([release](https://github.com/manycore-research/SpatialLM/releases/tag/v0.1.1)). These capabilities qualify the fixed-59-category description but provide no demonstrated 3 cm transparent-flask localization, so the rejection for that task stands.
- 2026-12-01 (review): no change since 2026-10-10: SpatialLM1.1 remains the latest release, tagged v0.1.1 on 2025-06-10, with doubled point-cloud resolution, a Sonata encoder and category-conditioned detection; these improvements predate the record ([releases](https://github.com/manycore-research/SpatialLM/releases)). Its 59 furniture categories still provide no demonstrated capability for locating a 3 cm transparent flask, so the verdict stands.
