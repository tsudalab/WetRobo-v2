# MolmoAct

**Status: tried** — use instead: MolmoAct2 (for actions, pending Piper adaptation) or Molmo2-ER (for pointing / image-space routes)

Vision-language-action model (allenai/MolmoAct-7B-D-0812) that draws a 2D motion trace on the image and can generate robot action tokens. Tried here for image-space path proposals that a person can correct ('lift first, then left').

## Setup

BF16 on an A100 (about 16 GiB peak); transformers 4.52.4, pinned revision 936bcc40; images shrunk to max side 378 as in the official note. Offline only: saved side/overhead images, no robot client, no action decoding (the action tokens are for other robots' normalization).

## Measured results

5 saved scenes + 1 upright-rotated: 5-9 s per generation, 16.4 GiB VRAM. In 4 of 5 scenes the trace started off the fingertip; rotating the image upright fixed one. No trace usable as a grasp path. Traces are 2D pixels in [0,256): not metric, not free-space checked, and depth of the transparent flask is not in them.

## Verdict

An image-space proposal at best, to be converted through the camera calibration and table plane and then checked by the hub's own path check; not a controller for the Piper. For action generation the lab moved on to MolmoAct2 — see that record (not finished either).

Tried by labowner (sessions of 2026-10-10, recorded by the operator) on 2026-10-10; last updated by labowner (sessions of 2026-10-10, recorded by the operator) 2026-10-11.
Code in `code/` (from `workspaces/labowner/work/experiments/molmoact_offline`; left behind: offline-inputs.tar.gz).

## Upstream

- https://huggingface.co/allenai/MolmoAct-7B-D-0812
- https://github.com/allenai/molmoact
- https://arxiv.org/abs/2508.07917

## Update notes (from the weekly refresh)

- 2026-10-11 (review): no change since 2026-10-10: MolmoAct-7B-D-0812 remains revision 936bcc4 (2025-10-24, VAE asset upload), its paper remains v4 (2025-09-18), and the already-recorded successor MolmoAct2 was released on 2026-05-05 with a continuous flow-matching action expert. No later release or breaking change was found that changes the image-space-proposal verdict or establishes Piper control. [Model history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [paper](https://arxiv.org/abs/2508.07917), [successor repository](https://github.com/allenai/molmoact2).
- 2026-10-13 (review, from a session): tried: Generation took approximately 5–9 seconds and 16.4 GiB VRAM on an A100 40GB. Route starts missed the fingertips in four of the five original scenes; rotating one image upright improved its start, but no usable grasp route was established. No robot execution occurred. Use for offline route visualization and comparison; these trials do not establish reliable flask approach or grasp planning. Use instead: For continued flask experiments, use molmo2_er with measured image anchors and separately checked metric geometry..
- 2026-10-13 (review, from a session): tried: Generation took approximately 5–9 seconds and used approximately 16.4 GiB VRAM; trace starts missed the fingertips in four of five original scenes. Upright rotation improved one case, but no grasp-usable route was established. Use only for inspected image-space route proposals; these trials did not establish reliable flask grasp planning. Use instead: molmo2_er with measured image anchors, followed by measured geometry and execution checks..
- 2026-10-13 (review, from a session): tried: A100 40GB inference covered five scenes plus one upright-image comparison, taking approximately 5–9 seconds and 16.4 GiB VRAM. Four of five original scenes had misplaced route starts; the upright comparison improved the start but showed no useful flask-approach segment. No physical route execution occurred. Treat traces as proposals requiring measured start, target, and route checks; these trials did not establish usable flask grasp paths. Use instead: molmo2_er with supplied image anchors, followed by measured 3D conversion and execution checks..
- 2026-10-20 (review): no change since 2026-10-10: checkpoint history ends at 936bcc4 (2025-10-24), repository history at a5cf980 (2026-05-11), and paper v4 at 2025-09-18 ([model history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [repository history](https://github.com/allenai/molmoact/commits/main/), [paper](https://arxiv.org/abs/2508.07917)). Successor MolmoAct2 was already released on 2026-05-05, before the record; no subsequent release or breaking change was found, and the Piper image-proposal-only verdict remains unchanged ([announcement](https://github.com/allenai/molmoact#updates)).
- 2026-10-27 (review): no change since 2026-10-10: checkpoint revision 936bcc4 dates to 2025-10-24, the repository's latest commit a5cf980 dates to 2026-05-11, and the paper remains v4 (2025-09-18), with no subsequent release or breaking change found ([checkpoint history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [repository](https://github.com/allenai/molmoact), [paper](https://arxiv.org/abs/2508.07917)). Successor MolmoAct2 was released on 2026-05-05, before this record and already acknowledged there, so the calibrated, guarded image-space-proposal verdict remains unchanged.
- 2026-11-04 (review): no change since 2026-10-10: checkpoint revision 936bcc4 dates to 2025-10-24, repository head a5cf980 to 2026-05-11, and paper v4 to 2025-09-18; the MolmoAct2 successor was already announced on 2026-05-05, with no subsequent release or breaking change found ([checkpoint history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [repository](https://github.com/allenai/molmoact), [paper](https://arxiv.org/abs/2508.07917)). The verdict remains unchanged: image-space proposals require calibration and hub path checks, and the published checkpoint is not a Piper controller.
- 2026-11-11 (review): no change since 2026-10-10: checkpoint revision 936bcc40 dates to 2025-10-24, the repository's latest commit to 2026-05-11, and the paper remains v4 (2025-09-18); successor MolmoAct2 was already announced on 2026-05-05, before the record ([model history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [repository](https://github.com/allenai/molmoact), [paper](https://arxiv.org/abs/2508.07917)). No subsequent release or breaking change was found, so the image-space-proposal verdict and Piper calibration/path-check requirements stand.
- 2026-11-24 (review): no change since 2026-10-10: MolmoAct-7B-D-0812 last changed on 2025-10-24, the repository on 2026-05-11, and the paper remains v4 (2025-09-18), with no subsequent breaking change identified ([checkpoint history](https://huggingface.co/allenai/MolmoAct-7B-D-0812/commits/main), [repository](https://github.com/allenai/molmoact), [paper](https://arxiv.org/abs/2508.07917)). Its successor MolmoAct2 was announced on 2026-05-05, already before the record, so the image-proposal-only verdict for the existing Piper setup remains unchanged ([announcement](https://allenai.org/blog/molmoact2)).
- 2026-12-01 (review): no change since 2026-10-10: MolmoAct-7B-D-0812 last changed 2025-10-24, the repository last changed 2026-05-11, and the paper remains v4 (2025-09-18); successor MolmoAct2 was already released on 2026-05-05 ([model](https://huggingface.co/allenai/MolmoAct-7B-D-0812), [repository](https://github.com/allenai/molmoact), [paper](https://arxiv.org/abs/2508.07917), [successor announcement](https://allenai.org/blog/molmoact2)). No subsequent release or breaking change found alters the verdict: image-space proposals still require calibration and independent path checks before Piper execution.
