# MolmoAct archived-image inference

Checked 2026-10-10. This experiment produces image-space model proposals only.
It has no robot client, no action denormalization, and no motion dispatcher.

## Official interface

- Checkpoint: `allenai/MolmoAct-7B-D-0812`.
- Revision checked: `936bcc40a2d9bda45cab41d11a06fbe2782ae360`.
- HF API reports 8,119,417,808 FP32 parameters. Weight storage is about 32.48 GB;
  BF16 weights consume about 16.24 GB (15.12 GiB), before activations and KV cache.
  At least a 24 GB GPU is a planning estimate, not a measured minimum. An A100
  gives useful headroom. The run records actual peak allocated CUDA memory.
- Use `AutoProcessor` and `AutoModelForImageTextToText`, both with
  `trust_remote_code=True`, pinned revision, and BF16 inference. No vLLM is needed.
- The official example accepts one or more RGB images. The **first image** is the
  trace coordinate system. Additional images are described as other camera views,
  not previous timesteps. A side + overhead pair is therefore an untrained camera
  configuration, and not equivalent to the demonstrated side + wrist setup.
- The standard depth/trace/action reasoning prompt is retained in `infer_saved.py`.
  Generation can include robot action tokens as inert text. Only `parse_trace` is
  called; the model's embodiment-specific action normalization is not used.
- `--stop-after-trace` is an optional experimental early stop after a complete
  numeric 2D trace. It does not alter the prompt. Full official generation is the
  default, and is preferable for the first smoke test.
- Points lie in `[0,256)` and are visualized with `x * width / 256` and
  `y * height / 256`. They are not metric positions, certified free-space paths,
  contact predictions, or a measurement of transparent flask depth.
- The runner shrinks each image to maximum side 378 while preserving aspect ratio;
  this follows the official note that training disabled high-resolution crops by
  shrinking images. Original image hashes, dimensions, generated text, latency,
  package versions, and peak GPU memory are saved for every case.

## Environment and launch

Use an isolated Python 3.11 environment and matching PyTorch/torchvision CUDA
wheels. One suitable pairing to validate is PyTorch 2.6.0 + torchvision 0.21.0.
Then install `requirements.txt`. The official model card specifies transformers
4.52; this experiment pins its final patch release, 4.52.4.

```sh
python experiments/molmoact_offline/infer_saved.py \
  --manifest experiments/molmoact_offline/cases.json \
  --output-dir experiments/molmoact_offline/results \
  --validate-only

python experiments/molmoact_offline/infer_saved.py \
  --checkpoint /path/to/pinned/model/snapshot \
  --manifest experiments/molmoact_offline/cases.json \
  --instruction "pick up the transparent cell culture flask" \
  --output-dir experiments/molmoact_offline/results
```

The manifest's `evaluator_only` fields and history are deliberately excluded from
the model prompt. Input paths resolve against `root_relative_to_manifest`.
Initially compare image-only cases. A later explicit history-assisted comparison
needs a separately recorded prompt condition.

For camera-orientation sensitivity, `--primary-rotation-clockwise 90` rotates only
the first image using an exact PIL right-angle transpose before the unchanged
thumbnail preprocessing. Allowed values are 0 (default), 90, 180, and 270. The
generated trace and its overlay use that rotated frame; they are not coordinates
in the original raw camera image. Results retain original image SHA-256, source
size, rotated size, inference size, and clockwise angle. Keep instruction, image
set, model revision, and generation settings unchanged for this comparison, and
use a separate output directory. This is an input-orientation experiment, not a
camera calibration or evidence of metric grasp improvement.

Downloading only model `*.safetensors`, `*.json`, `*.py`, `*.txt`, and `*.jinja`
files suffices for this path. `vae-final.pt` and `depth_anything_v2_vitb.pth` are
not needed to generate or draw the trace. Downloading the entire training repo or
installing its training/data-processing dependency set is unnecessary.

## Evidence and validation status

The official source interface was reviewed. Manifest validation and real GPU
results are separate checks; successful loading or a drawn line does not establish
that the policy grasps this flask or can control Piper. The parent session records
the allocation and actual inference outputs.

Sources:

- https://huggingface.co/allenai/MolmoAct-7B-D-0812
- https://huggingface.co/api/models/allenai/MolmoAct-7B-D-0812
- https://github.com/allenai/molmoact/blob/main/olmo/hf_model/molmoact/test_molmoact.py
- https://github.com/allenai/molmoact#414-inference
- https://github.com/allenai/molmoact#412-fine-tuning-post-training
