# Molmo2-ER archived-image evaluation

Reviewed 2026-10-10. This directory evaluates perception and language proposals;
it does not execute or translate robot actions. A valid point is not proof of a
reachable grasp, correct height, or successful holding.

## Checkpoint and isolated environment

- Model: `allenai/Molmo2-ER`.
- Pinned revision: `dab22564403d2607855bb1fffb0721285b445081`.
- Use Transformers 4.57.1 from this directory's `requirements.txt` in a separate
  environment from MolmoAct v1. The checkpoint's config identifies 4.56.2, but
  that version failed on the first GPU generation in job 41732: the pinned model
  references `DynamicCache.is_initialized`, an API absent in 4.56.2 and present
  in 4.57.1. The runner checks this API before loading any model weights.
- A compatible CUDA wheel pairing to validate on the allocated A100 is PyTorch
  2.6.0 and torchvision 0.21.0 (CUDA 12.4); the parent session owns installation
  and allocation. Model inference uses BF16 and the first Slurm-visible GPU.
- HF metadata reports 4,850,869,200 FP32 parameters: approximately 19.4 GB download
  and 9.7 GB BF16 weights before activations. Real peak memory is recorded per
  request. No video decoder is needed for these still-image inputs.
- Download model shards, Python modules, JSON, tokenizer TXT, and Jinja template
  files. Custom video processor code is imported by the processor even though
  only still images are supplied.

The model uses `AutoProcessor` and `AutoModelForImageTextToText`, with the official
image-containing chat template and ordinary `generate`. It needs no robot state,
normalization tag, or embodiment-specific action adapter. This distinguishes the
experiment from MolmoAct2's `predict_action` control API.

## Initial run

```sh
python experiments/molmo2_er_offline/infer_saved.py \
  --manifest experiments/molmo2_er_offline/cases.json \
  --case-id pre_approach --case-id empty_close --case-id dark_uncertain_cap \
  --primary-rotation-clockwise 90 \
  --tasks fingertips flask next_step \
  --output-dir experiments/molmo2_er_offline/results
```

Add `--validate-only` to check paths and selected cases without loading GPU
packages. `--case-id` is repeatable; `--tasks` accepts space-separated names.
Available tasks: `fingertips`, `gripper`, `flask`, `cap`, and `next_step`.
`gripper` asks for the whole gripper; `fingertips` asks for the midpoint between
the two fingertips. They require different evaluation references.

The default input is only `input.images[0]` from each case. Additional views
require `--include-secondary`; these must be simultaneous camera views, not an
unlabelled time series. Neither `input.instruction`, history, nor `evaluator_only`
is supplied to the model. The fixed task questions and actual image hashes are
recorded in each result.

## Separate context experiments

`--condition image_only` is the unchanged default. Two opt-in conditions select
different manifest arrays and never read their `evaluator_only` fields:

- `--condition history_assisted` uses each `history_conditions` item's current
  base-case image plus only `input.history` and `input.question`. Its two case IDs
  are `empty_close_with_opening` and `dark_with_repeatability`. Specify
  `--primary-rotation-clockwise 90` as for the image-only experiment.
- `--condition ordered_image_comparison` uses both `comparison_conditions`
  images in order and `input.question`. It explicitly identifies Image 1 as
  earlier and Image 2 as later from the same camera in the native multi-image
  chat template. Both are rotated according to the per-image manifest rotation
  (currently 90 degrees); `--primary-rotation-clockwise` does not override those
  manifest rotations. Its case IDs are `before_after_empty_attempt` and
  `stationary_dark_pair`.

In these two conditions, each selected case runs its one condition-specific
question; `--tasks` applies only to `image_only`. Outputs remain separate under
the condition case ID and task `history_reasoning` or `image_comparison`. Use a
new `--output-dir` for each condition, and report condition results separately.
The full actual prompt and any supplied observations appear in each result.
To reuse one loaded model across all conditions, repeat `--followup-condition`
and its matching `--followup-output-dir` for history and ordered-image conditions.
Each request creates a new conversation and generation cache. The persistent
`cluster_all_conditions.sh` performs this run in three separate output directories.
Context-assisted inference tests use of supplied evidence, not independent
image-only recognition or measurement of physical displacement.

The primary clockwise 90-degree rotation is an explicit display-upright experiment
condition for this camera, not a calibration or a universal assumption. Rotation
uses an exact PIL transpose before model preprocessing. The overlay and point
coordinates refer to the rotated frame. Source dimensions, rotated dimensions,
angle, and SHA-256 of the original file are retained.

Unlike the initial MolmoAct v1 run, this runner preserves source resolution by
default and lets the official processor choose crops. `--max-image-side 378`
can reproduce the earlier image-size condition if a controlled resolution
comparison is wanted. Differences in model output must not be attributed solely
to model version when resolution or prompts differ.

## Outputs and interpretation

Each case/task writes `generated.txt`, `generated_raw.txt`, `result.json`, and
`points.jpg`. The run also maintains `summary.json` after each completed request.
Metadata includes checkpoint revision, package versions, input dimensions and
hashes, exact question, deterministic generation settings, token counts, model
load time, preprocessing time, generation time, and peak allocated/reserved GPU
memory. Timings are not physical robot control rates.

Native modern Molmo2 output uses `<points coords="1 1 250 500"/>`, meaning image
1, point 1, x=250/1000 and y=500/1000. Legacy `<point x="25.0" y="50.0">` uses
percentages. `parse_points` distinguishes these formats and retains their scale;
unknown formats and out-of-range coordinates are not guessed or clipped. The
CPU regression checks cover frame indices, both scales, and invalid/prose input.

The three parser checks and a selected-manifest validation passed before GPU
execution. A completed GPU result is required to establish actual inference
compatibility; implementation alone is not an experimental result.

## Official sources

- https://huggingface.co/allenai/Molmo2-ER
- https://huggingface.co/api/models/allenai/Molmo2-ER
- https://github.com/allenai/molmo2#transformers-inference
- https://github.com/allenai/molmo2/blob/main/olmo/preprocessing/point_formatter.py
- https://github.com/huggingface/transformers/blob/v4.57.1/src/transformers/cache_utils.py
- https://huggingface.co/allenai/Molmo2-ER/blob/dab22564403d2607855bb1fffb0721285b445081/modeling_molmo2.py
