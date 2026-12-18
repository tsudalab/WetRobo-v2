#!/usr/bin/env python3
"""Run MolmoAct on archived RGB views and save non-executable visual traces.

Last checked: 2026-10-10 against the official HF model card and test_molmoact.py.
GPU inference has not been validated until an output run records its completion.
This module neither imports robot APIs nor decodes or dispatches robot actions.
The official reasoning prompt is retained; by default all generated text is saved
and only the image-space trace is interpreted. --stop-after-trace is experimental.
Sources (Apache-2.0): https://github.com/allenai/molmoact and
https://huggingface.co/allenai/MolmoAct-7B-D-0812 .
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import time


MODEL = "allenai/MolmoAct-7B-D-0812"
REVISION = "936bcc40a2d9bda45cab41d11a06fbe2782ae360"


def reasoning_prompt(instruction: str) -> str:
    """Match the official model's inference prompt, including image order."""
    return (
        f"The task is {instruction}. "
        "What is the action that the robot should take. "
        f"To figure out the action that the robot should take to {instruction}, "
        "let's think through it step by step. "
        "First, what is the depth map for the first image? "
        "Second, what is the trajectory of the end effector in the first image? "
        "Based on the depth map of the first image and the trajectory of the end effector in the first image, "
        "along with other images from different camera views as additional information, "
        "what is the action that the robot should take?"
    )


def load_cases(manifest: Path) -> list[dict]:
    """Accept only image paths and task text as model input, never evaluation labels."""
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    cases = []
    seen = set()
    for case in data["cases"]:
        case_id = case["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id) or case_id in seen:
            raise ValueError(f"Unsafe or duplicate case id: {case_id!r}")
        seen.add(case_id)
        model_input = case.get("input", case)
        paths = [
            (root / (item["path"] if isinstance(item, dict) else item)).resolve()
            for item in model_input["images"]
        ]
        if not paths or any(not path.is_file() for path in paths):
            raise ValueError(f"Missing image(s) for {case_id}: {paths}")
        instruction = model_input["instruction"]
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError(f"Missing instruction for {case_id}")
        cases.append({"id": case_id, "images": paths, "instruction": instruction})
    if not cases:
        raise ValueError("Empty manifest")
    return cases


def valid_traces(traces: list) -> list:
    """Reject malformed/out-of-range points rather than silently clipping them."""
    return [
        trace for trace in traces
        if trace and all(
            len(point) == 2 and all(
                isinstance(value, (float, int)) and math.isfinite(value) and 0 <= value < 256
                for value in point
            ) for point in trace
        )
    ]


def draw_trace(image, traces: list, destination: Path) -> None:
    """Render a proposed 2D trace; this is not actual movement or a simulation."""
    from PIL import ImageDraw

    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    width, height = canvas.size
    scale = max(2, round(min(width, height) / 180))
    for trace in traces:
        points = [(x / 256 * width, y / 256 * height) for x, y in trace]
        if len(points) > 1:
            draw.line(points, fill="#ff2dcc", width=scale)
        for i, (x, y) in enumerate(points):
            draw.ellipse((x - scale, y - scale, x + scale, y + scale), fill="#00ffee")
            draw.text((x + scale + 2, y), str(i), fill="white", stroke_width=1, stroke_fill="black")
    label = "OFFLINE MODEL PROPOSAL - NOT EXECUTED / NOT 3D"
    draw.rectangle((0, 0, width, 24), fill="black")
    draw.text((5, 5), label, fill="white")
    canvas.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", default=MODEL)
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--case-id", action="append", help="Select cases; repeatable")
    parser.add_argument("--instruction", help="Override every case instruction for a common task-only baseline")
    parser.add_argument("--max-new-tokens", type=int, default=512)
    parser.add_argument("--max-image-side", type=int, default=378)
    parser.add_argument(
        "--primary-rotation-clockwise", type=int, choices=(0, 90, 180, 270), default=0,
        help="Rotate only the first image by an exact right angle; trace uses that rotated frame",
    )
    parser.add_argument("--stop-after-trace", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    cases = load_cases(args.manifest.resolve())
    if args.case_id:
        missing = set(args.case_id) - {case["id"] for case in cases}
        if missing:
            raise ValueError(f"Unknown cases: {sorted(missing)}")
        cases = [case for case in cases if case["id"] in args.case_id]
    if args.validate_only:
        print(json.dumps({"validated_cases": [case["id"] for case in cases]}))
        return
    if args.max_new_tokens <= 0 or args.max_image_side <= 0:
        raise ValueError("Token and image limits must be positive")

    import torch
    import transformers
    from PIL import Image, ImageOps
    from transformers import AutoModelForImageTextToText, AutoProcessor, StoppingCriteria, StoppingCriteriaList

    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA GPU is required; CPU offload was not requested")
    if not torch.cuda.is_bf16_supported():
        raise RuntimeError("The selected GPU does not support the official BF16 inference path")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    load_start = time.perf_counter()
    options = {"trust_remote_code": True, "revision": args.revision}
    processor = AutoProcessor.from_pretrained(args.checkpoint, padding_side="left", **options)
    model = AutoModelForImageTextToText.from_pretrained(
        args.checkpoint, torch_dtype=torch.bfloat16, device_map={"": 0}, **options
    ).eval()
    torch.cuda.synchronize()
    load_seconds = time.perf_counter() - load_start
    summary = []

    for case in cases:
        destination = args.output_dir / case["id"]
        destination.mkdir(exist_ok=True)
        source_images = [ImageOps.exif_transpose(Image.open(path)).convert("RGB") for path in case["images"]]
        oriented_images = [image.copy() for image in source_images]
        if args.primary_rotation_clockwise:
            transpose = {
                90: Image.Transpose.ROTATE_270,
                180: Image.Transpose.ROTATE_180,
                270: Image.Transpose.ROTATE_90,
            }[args.primary_rotation_clockwise]
            oriented_images[0] = oriented_images[0].transpose(transpose)
        input_images = [image.copy() for image in oriented_images]
        for image in input_images:
            image.thumbnail((args.max_image_side, args.max_image_side), Image.Resampling.LANCZOS)
        instruction = args.instruction or case["instruction"]
        prompt = reasoning_prompt(instruction)
        text = processor.apply_chat_template(
            [{"role": "user", "content": [{"type": "text", "text": prompt}]}],
            tokenize=False, add_generation_prompt=True,
        )
        inputs = processor(images=[input_images], text=text, padding=True, return_tensors="pt")
        inputs = {key: value.to(model.device) for key, value in inputs.items()}
        prefix_length = inputs["input_ids"].size(1)

        class StopAfterTrace(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                decoded = processor.batch_decode(
                    input_ids[:, prefix_length:], skip_special_tokens=True,
                    clean_up_tokenization_spaces=False,
                )[0]
                return bool(valid_traces(model.parse_trace(decoded)))

        extra = {}
        if args.stop_after_trace:
            extra["stopping_criteria"] = StoppingCriteriaList([StopAfterTrace()])
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
        start = time.perf_counter()
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            generated = model.generate(
                **inputs, max_new_tokens=args.max_new_tokens, do_sample=False, **extra
            )
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - start
        new_tokens = generated[:, prefix_length:]
        decoded = processor.batch_decode(
            new_tokens, skip_special_tokens=True, clean_up_tokenization_spaces=False,
        )[0]
        parsed = model.parse_trace(decoded)
        accepted = valid_traces(parsed)
        result = {
            "case_id": case["id"], "model": args.checkpoint, "requested_revision": args.revision,
            "resolved_revision": getattr(model.config, "_commit_hash", None),
            "instruction": instruction, "manifest_instruction": case["instruction"],
            "instruction_condition": "common_override" if args.instruction else "manifest_instruction",
            "reasoning_prompt": prompt,
            "primary_rotation_clockwise_deg": args.primary_rotation_clockwise,
            "trace_frame_size": list(oriented_images[0].size),
            "input_images": [{
                "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "original_size": list(source.size), "oriented_size": list(oriented.size),
                "inference_size": list(resized.size),
                "rotation_clockwise_deg": args.primary_rotation_clockwise if index == 0 else 0,
            } for index, (path, source, oriented, resized) in enumerate(
                zip(case["images"], source_images, oriented_images, input_images)
            )],
            "trace_coordinate_system": "first image after recorded clockwise rotation, x/y integers in [0,256), scaled by trace_frame_size / 256",
            "parsed_traces": parsed, "valid_traces": accepted,
            "trace_status": "unvalidated_model_proposal" if accepted else "no_valid_trace",
            "generation_seconds": elapsed, "model_load_seconds": load_seconds,
            "generated_token_count": new_tokens.size(1),
            "generation_limit_reached": new_tokens.size(1) >= args.max_new_tokens,
            "stop_after_trace": args.stop_after_trace,
            "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
            "gpu": torch.cuda.get_device_name(), "torch": torch.__version__,
            "transformers": transformers.__version__, "robot_actions_executed": False,
            "limitations": ["No metric depth validation", "No Piper action adaptation", "No contact or collision verification"],
        }
        (destination / "generated.txt").write_text(decoded)
        (destination / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        draw_trace(oriented_images[0], accepted, destination / "trace.jpg")
        summary.append({"case_id": case["id"], "trace_status": result["trace_status"], "generation_seconds": elapsed})
        (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary[-1]), flush=True)


if __name__ == "__main__":
    main()
