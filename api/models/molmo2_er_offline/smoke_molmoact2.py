"""Measure MolmoAct2-DROID on its official recorded sample, without robot APIs.

Last source audit: 2026-10-10; local GPU execution is performed separately.
The fixture is allenai/droid_lerobot episode 1, frame 0, as published in the
checkpoint model card. Outputs are Franka absolute joint actions, never Piper
commands. This smoke test measures availability/latency, not task success.
"""

import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import statistics
import time
import traceback


REPO_ID = "allenai/MolmoAct2-DROID"
REVISION = "d8c1abd8a27d8e859455bbe514df2bcc617db0fb"
SOURCE = f"https://huggingface.co/{REPO_ID}/blob/{REVISION}/README.md"
TASK = "Put the black objects into the drawer and close the drawer."
# Official recorded Franka fixture, not fabricated Piper measurements.
STATE = [-0.12726949, -0.30641943, 0.09134164, -2.4143615,
         -0.26460838, 2.068765, 0.123698, 0.0]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True,
                        help=f"Locally downloaded {REPO_ID} revision {REVISION}; no downloads here")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--no-cuda-graph", action="store_true")
    args = parser.parse_args()
    if args.warmup < 2 or args.repeats < 3:
        parser.error("Use at least two warmups and three measurements.")
    if args.model_dir.name != REVISION or args.model_dir.parent.name != "snapshots":
        parser.error("--model-dir must be the Hugging Face cache snapshot for the pinned revision")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "description": __doc__, "status": "starting", "repo_id": REPO_ID,
        "expected_revision": REVISION, "source": SOURCE,
        "model_dir": str(args.model_dir), "hardware_actions": False,
        "piper_performance_evaluated": False, "task_success_evaluated": False,
        "input_source": "allenai/droid_lerobot episode 1 frame 0, official model-card fixture",
        "state": STATE, "task": TASK,
        "camera_order": ["exterior_1", "exterior_1_copy", "wrist"],
        "norm_tag": "franka_droid", "action_semantics": "absolute Franka joint pose and gripper",
        "dtype": "bfloat16", "autocast": True,
        "cuda_graph_requested": not args.no_cuda_graph,
        "num_flow_steps": 10, "warmups": [], "measurements": [],
        "source_patches": [], "measurement_scope": "synchronized full predict_action call; excludes initial loading",
        "limits": ["One recorded scene, no environment rollout or robot movement",
                   "Finite tensors and latency do not establish correct actions or Piper transfer",
                   "Chunk throughput is not fresh-vision feedback frequency"],
    }

    def save():
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")

    save()
    try:
        import numpy as np
        from PIL import Image
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
            raise RuntimeError("A CUDA GPU supporting bfloat16 is required")
        result["packages"] = {name: importlib.metadata.version(name) for name in
                              ["torch", "transformers", "huggingface-hub", "Pillow", "numpy"]}
        result["gpu"] = torch.cuda.get_device_name(0)
        result["cuda_version"] = torch.version.cuda
        result["gpu_total_gib"] = torch.cuda.get_device_properties(0).total_memory / 2**30
        files = ["assets/sample_exterior_1_left_rgb.png", "assets/sample_wrist_left_rgb.png",
                 "README.md", "config.json", "norm_stats.json", "modeling_molmoact2.py", "inference.py"]
        result["input_and_code_sha256"] = {name: sha256(args.model_dir / name) for name in files}
        ext = Image.open(args.model_dir / files[0]).convert("RGB")
        wrist = Image.open(args.model_dir / files[1]).convert("RGB")
        result["image_sizes_wh"] = [list(ext.size), list(ext.size), list(wrist.size)]
        state = np.asarray(STATE, dtype=np.float32)
        tokenizer_cfg = json.loads((args.model_dir / "tokenizer_config.json").read_text())
        processor_options = {}
        if isinstance(tokenizer_cfg.get("extra_special_tokens"), list):
            processor_options["extra_special_tokens"] = {}
            result["processor_compatibility"] = "extra_special_tokens={} override, as in official server"
        processor = AutoProcessor.from_pretrained(str(args.model_dir), trust_remote_code=True,
                                                 local_files_only=True, **processor_options)
        load_start = time.perf_counter()
        model = AutoModelForImageTextToText.from_pretrained(
            str(args.model_dir), trust_remote_code=True, local_files_only=True,
            dtype=torch.bfloat16,
        ).to("cuda").eval()
        torch.cuda.synchronize()
        result["load_seconds"] = time.perf_counter() - load_start
        result["status"] = "loaded"
        save()
        print(json.dumps({"status": "loaded", "gpu": result["gpu"]}), flush=True)
        torch.cuda.reset_peak_memory_stats()
        for index in range(args.warmup + args.repeats):
            seed = 9100 + index
            torch.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)
            torch.cuda.synchronize()
            start = time.perf_counter()
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                output = model.predict_action(
                    processor=processor, images=[ext, ext, wrist], task=TASK, state=state,
                    norm_tag="franka_droid", inference_action_mode="continuous",
                    enable_depth_reasoning=False, num_steps=10, normalize_language=True,
                    enable_cuda_graph=not args.no_cuda_graph,
                )
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - start
            raw_actions = output.actions
            if torch.is_tensor(raw_actions):
                raw_actions = raw_actions.detach().float().cpu().numpy()
            actions = np.asarray(raw_actions, dtype=np.float32)
            if not np.isfinite(actions).all():
                raise RuntimeError("Non-finite action output")
            if actions.ndim not in (2, 3) or actions.shape[-1] != 8:
                raise RuntimeError(f"Unexpected Franka action shape: {actions.shape}")
            row = {"seed": seed, "seconds": elapsed, "shape": list(actions.shape),
                   "finite": True, "actions": actions.tolist()}
            phase = "warmups" if index < args.warmup else "measurements"
            result[phase].append(row)
            save()
            print(json.dumps({"phase": phase, "index": index, "seconds": elapsed,
                              "shape": row["shape"]}), flush=True)
        timings = [row["seconds"] for row in result["measurements"]]
        result["latency_seconds"] = {"median": statistics.median(timings), "min": min(timings),
                                     "max": max(timings), "mean": statistics.mean(timings)}
        result["peak_allocated_gib"] = torch.cuda.max_memory_allocated() / 2**30
        result["peak_reserved_gib"] = torch.cuda.max_memory_reserved() / 2**30
        result["status"] = "completed"
        save()
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()
        save()
        raise


if __name__ == "__main__":
    main()
