#!/usr/bin/env python3
"""Evaluate Molmo2-ER pointing and short reasoning on archived bench images.

Last checked: 2026-10-10 against the pinned official HF code and Molmo2 README.
Inference success must be established by a completed GPU run, not this source.
There is no robot API, action conversion, or motion dispatcher in this module.
Image-only inference uses current image paths and fixed task questions. Explicit
history-assisted and ordered-image conditions are separate opt-in experiments;
they use only the selected input observations and questions, never evaluator data.

Sources: https://huggingface.co/allenai/Molmo2-ER and
https://github.com/allenai/molmo2 (Apache-2.0).
Point formats follow olmo/preprocessing/point_formatter.py: modern coords=""
uses image index, then point-id/x/y triples on a 0..1000 scale; legacy x/y
attributes use percentages. Unknown formats remain unparsed rather than guessed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import time

MODEL = "allenai/Molmo2-ER"
REVISION = "dab22564403d2607855bb1fffb0721285b445081"
QUESTIONS = {
    "gripper": "Point to the robot gripper.",
    "fingertips": "Point to the midpoint between the two fingertips of the robot gripper.",
    "flask": "Point to the transparent cell culture flask.",
    "cap": "Point to the cap of the transparent cell culture flask.",
    "route_json": (
        "The task is to pick up the transparent cell culture flask on the table using the robot gripper. "
        "Propose an ordered 2D image-space route for the midpoint between the gripper fingertips, "
        "starting at its current visible position and ending after the pickup. Include intermediate "
        "waypoints needed to show the approach, intended grasp, and lift. Infer the route from this image. "
        "These are image coordinates only, not robot commands or validated 3D motion. "
        "If the relevant fingertips or target cannot be located well enough, return insufficient_visibility "
        "with an empty waypoint list instead of guessing. Return only a JSON object with keys status, "
        "waypoints, reason. status must be proposed or insufficient_visibility. waypoints must be an "
        "ordered list of objects with step (consecutive integer starting at 0), x, y, and phase. "
        "Coordinates x and y are numbers from 0 to 1000 normalized to the full input image, "
        "origin at the top left, x increasing right and y increasing down. phase is a short description "
        "such as start, approach, grasp, or lift. Use 3 to 7 waypoints if proposing a route. "
        "reason briefly explains visibility and remaining uncertainty. Do not output unrelated object points."
    ),
    "next_step": "The task is to pick up the transparent cell culture flask. Based only on the image, briefly describe the next manipulation step. If the relevant object or fingertips are not visible enough to decide, say so.",
}


def load_cases(manifest: Path, include_secondary: bool, condition: str = "image_only") -> list[dict]:
    """Whitelist each condition's image/question fields; never read evaluator data."""
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data.get("root_relative_to_manifest", ".")).resolve()
    source_key = {"image_only": "cases", "history_assisted": "history_conditions",
                  "ordered_image_comparison": "comparison_conditions", "explicit_route": "cases"}[condition]
    base_cases = {case["id"]: case for case in data["cases"]}
    cases = []
    seen = set()
    for case in data[source_key]:
        case_id = case["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id) or case_id in seen:
            raise ValueError(f"Invalid or repeated case id: {case_id!r}")
        seen.add(case_id)
        if condition == "history_assisted":
            image_entries = base_cases[case["base_case"]]["input"]["images"][:1]
        else:
            image_entries = case["input"]["images"]
        if condition == "image_only" and not include_secondary:
            image_entries = image_entries[:1]
        paths = [(root / (item["path"] if isinstance(item, dict) else item)).resolve() for item in image_entries]
        if not paths or any(not path.is_file() for path in paths):
            raise ValueError(f"Missing images in {case_id}: {paths}")
        selected = {"id": case_id, "images": paths}
        if condition != "image_only":
            question = case["input"]["question"]
            if not isinstance(question, str) or not question.strip():
                raise ValueError(f"Missing question for {case_id}")
            selected["question"] = question
        if condition == "explicit_route":
            selected["manifest_rotations"] = [item["rotation_clockwise_deg"] for item in image_entries]
            selected["route_experiment_condition"] = case["input"]["experiment_condition"]
        if condition == "history_assisted":
            history = case["input"]["history"]
            if not isinstance(history, str) or not history.strip():
                raise ValueError(f"Missing recorded observations for {case_id}")
            selected["history"] = history
            selected["base_case"] = case["base_case"]
        if condition == "ordered_image_comparison":
            if len(paths) != 2:
                raise ValueError("Ordered comparison currently requires exactly two images")
            rotations = [item["rotation_clockwise_deg"] for item in image_entries]
            if any(rotation not in (0, 90, 180, 270) for rotation in rotations):
                raise ValueError(f"Invalid manifest image rotation for {case_id}")
            selected["manifest_rotations"] = rotations
        cases.append(selected)
    if not cases:
        raise ValueError("Empty case manifest")
    return cases


def requests_for_case(case: dict, condition: str, tasks: list[str]) -> list[dict]:
    """Build exactly the question and permitted observation text seen by the model."""
    if condition == "explicit_route":
        return [{"task_id": "route_json", "question": case["question"]}]
    if condition == "history_assisted":
        return [{"task_id": "history_reasoning", "question": (
            "Recorded current and past observations:\n" + case["history"] +
            "\n\nThe attached image is the current observation.\n" + case["question"]
        )}]
    if condition == "ordered_image_comparison":
        return [{"task_id": "image_comparison", "question": (
            "Image 1 is the earlier observation. Image 2 is the later observation. "
            "They are ordered observations from the same camera.\n" + case["question"]
        )}]
    requests = []
    for task in tasks:
        question = QUESTIONS[task]
        if len(case["images"]) > 1:
            question += " Give any point coordinates in Image 1; the other images are additional simultaneous camera views."
        requests.append({"task_id": task, "question": question})
    return requests


def parse_points(text: str, image_sizes: list[tuple[int, int]]) -> dict:
    """Parse documented native coordinates; report invalid values without clipping."""
    points, errors, formats = [], [], []

    def add(image_index, point_index, x, y, denominator, format_name):
        if not 1 <= image_index <= len(image_sizes):
            errors.append(f"Image index outside input set: {image_index}")
            return
        if not all(math.isfinite(value) and 0 <= value <= denominator for value in (x, y)):
            errors.append(f"Out-of-range coordinate in {format_name}: {(x, y)}")
            return
        width, height = image_sizes[image_index - 1]
        points.append({
            "image_index": image_index, "point_index": point_index,
            "coordinates": [x, y], "normalization_denominator": denominator,
            "normalized_xy": [x / denominator, y / denominator],
            "pixel_xy": [x / denominator * width, y / denominator * height],
            "format": format_name,
        })

    for tag in re.findall(r"<points?\b[^>]*>", text):
        coords = re.search(r'\bcoords="([^"]*)"', tag)
        if coords:
            formats.append("molmo2_coords_1000")
            for group in re.split(r"[\t:;,]", coords.group(1)):
                tokens = group.strip().split()
                if not tokens:
                    continue
                if len(tokens) < 4 or (len(tokens) - 1) % 3 or not all(re.fullmatch(r"\d+", t) for t in tokens):
                    errors.append(f"Unrecognized coords group: {group!r}")
                    continue
                frame_id = int(tokens[0])
                for index in range(1, len(tokens), 3):
                    point_id, x, y = map(int, tokens[index:index + 3])
                    add(frame_id, point_id, x, y, 1000, "molmo2_coords_1000")
            continue
        attributes = dict(re.findall(r'\b([xy]\d*)="([+-]?(?:\d+(?:\.\d*)?|\.\d+))"', tag))
        x_keys = [key for key in attributes if key.startswith("x")]
        if x_keys:
            formats.append("legacy_xy_percent")
        for key in x_keys:
            suffix = key[1:]
            if "y" + suffix not in attributes:
                errors.append(f"Missing y coordinate for {key}")
                continue
            add(1, int(suffix or 1), float(attributes[key]), float(attributes["y" + suffix]), 100, "legacy_xy_percent")
    return {
        "points": points, "parse_errors": errors, "formats": sorted(set(formats)),
        "status": "parsed_unvalidated_points" if points and not errors else "partial_or_invalid" if errors else "no_documented_points",
    }


def draw_points(image, points, destination: Path, task: str) -> None:
    from PIL import ImageDraw

    output = image.copy()
    draw = ImageDraw.Draw(output)
    radius = max(5, round(min(output.size) / 90))
    for point in points:
        if point["image_index"] != 1:
            continue
        x, y = point["pixel_xy"]
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), outline="#ff2dcc", width=3)
        draw.line((x - radius * 2, y, x + radius * 2, y), fill="#00ffff", width=2)
        draw.line((x, y - radius * 2, x, y + radius * 2), fill="#00ffff", width=2)
        draw.text((x + radius + 3, y), str(point["point_index"]), fill="white", stroke_width=1, stroke_fill="black")
    draw.rectangle((0, 0, output.width, 26), fill="black")
    draw.text((5, 6), f"MOLMO2-ER {task} | OFFLINE PROPOSAL - NOT EXECUTED", fill="white")
    output.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", default=MODEL)
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--case-id", action="append")
    parser.add_argument("--condition", choices=("image_only", "history_assisted", "ordered_image_comparison", "explicit_route"), default="image_only")
    parser.add_argument("--followup-condition", action="append", default=[], choices=("history_assisted", "ordered_image_comparison"),
                        help="Repeatable: run conditions using the same model, without conversation/cache reuse")
    parser.add_argument("--followup-output-dir", action="append", default=[], type=Path,
                        help="Repeatable: separate output directory for each --followup-condition, in order")
    parser.add_argument("--tasks", nargs="+", choices=tuple(QUESTIONS), default=["fingertips", "flask", "next_step"])
    parser.add_argument("--include-secondary", action="store_true", help="Include additional simultaneous camera views")
    parser.add_argument("--primary-rotation-clockwise", type=int, choices=(0, 90, 180, 270), default=0)
    parser.add_argument("--max-image-side", type=int, default=0, help="0 preserves image resolution before official preprocessing")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    cases = load_cases(args.manifest.resolve(), args.include_secondary, args.condition)
    for case in cases:
        case["run_condition"] = args.condition
        case["run_output_dir"] = args.output_dir
    if len(args.followup_condition) != len(args.followup_output_dir):
        raise ValueError("Specify one --followup-output-dir for every --followup-condition")
    output_paths = [path.resolve() for path in [args.output_dir, *args.followup_output_dir]]
    if len(set(output_paths)) != len(output_paths):
        raise ValueError("Each condition requires a separate output directory")
    for followup_condition, followup_output in zip(args.followup_condition, args.followup_output_dir):
        for case in load_cases(args.manifest.resolve(), args.include_secondary, followup_condition):
            case["run_condition"] = followup_condition
            case["run_output_dir"] = followup_output
            cases.append(case)
    if args.case_id:
        missing = set(args.case_id) - {case["id"] for case in cases}
        if missing:
            raise ValueError(f"Unknown cases: {sorted(missing)}")
        cases = [case for case in cases if case["id"] in args.case_id]
    if args.max_image_side < 0 or args.max_new_tokens <= 0:
        raise ValueError("Invalid size or generation limit")
    if args.validate_only:
        print(json.dumps({"cases": [{"id": case["id"], "condition": case["run_condition"],
                                     "output_dir": str(case["run_output_dir"]),
                                     "tasks": [request["task_id"] for request in requests_for_case(case, case["run_condition"], args.tasks)]}
                                    for case in cases],
                          "primary_rotation_clockwise_deg": args.primary_rotation_clockwise,
                          "manifest_rotations": {case["id"]: case.get("manifest_rotations") for case in cases},
                          "model_input": "only whitelisted input fields for the selected condition"}))
        return

    import torch
    import transformers
    from PIL import Image, ImageOps
    from transformers import AutoProcessor, AutoModelForImageTextToText
    from transformers.cache_utils import DynamicCache

    # The pinned model accesses this property on its first generation. Its config
    # names 4.56.2, which lacks the API; fail before costly checkpoint loading.
    cache = DynamicCache()
    if not hasattr(cache, "is_initialized"):
        raise RuntimeError(
            f"Transformers {transformers.__version__} lacks DynamicCache.is_initialized; "
            "install this experiment's requirements.txt (pinned to 4.57.1)"
        )
    print(json.dumps({"cache_api_preflight": "passed", "transformers": transformers.__version__,
                      "empty_cache_is_initialized": cache.is_initialized}), flush=True)
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("The selected device must support CUDA BF16")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    options = {"trust_remote_code": True, "revision": args.revision}
    processor = AutoProcessor.from_pretrained(args.checkpoint, padding_side="left", **options)
    model = AutoModelForImageTextToText.from_pretrained(
        args.checkpoint, dtype=torch.bfloat16, device_map={"": 0}, **options,
    ).eval()
    torch.cuda.synchronize()
    load_seconds = time.perf_counter() - start
    summaries = {}
    for case in cases:
        condition = case["run_condition"]
        output_dir = case["run_output_dir"]
        output_dir.mkdir(parents=True, exist_ok=True)
        summary = summaries.setdefault(str(output_dir), [])
        source_images = [ImageOps.exif_transpose(Image.open(path)).convert("RGB") for path in case["images"]]
        oriented = [image.copy() for image in source_images]
        rotations = case.get("manifest_rotations", [args.primary_rotation_clockwise] + [0] * (len(oriented) - 1))
        for index, rotation in enumerate(rotations):
            if rotation:
                oriented[index] = oriented[index].transpose({
                    90: Image.Transpose.ROTATE_270,
                    180: Image.Transpose.ROTATE_180,
                    270: Image.Transpose.ROTATE_90,
                }[rotation])
        input_images = [image.copy() for image in oriented]
        if args.max_image_side:
            for image in input_images:
                image.thumbnail((args.max_image_side, args.max_image_side), Image.Resampling.LANCZOS)
        image_sizes = [image.size for image in oriented]
        input_metadata = [{
            "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source_size": list(source.size), "oriented_size": list(rotated.size),
            "inference_size": list(resized.size),
            "rotation_clockwise_deg": rotations[index],
        } for index, (path, source, rotated, resized) in enumerate(zip(case["images"], source_images, oriented, input_images))]
        for request in requests_for_case(case, condition, args.tasks):
            task = request["task_id"]
            destination = output_dir / case["id"] / task
            destination.mkdir(parents=True, exist_ok=True)
            question = request["question"]
            content = [{"type": "text", "text": question}] + [{"type": "image", "image": image} for image in input_images]
            preprocess_start = time.perf_counter()
            inputs = processor.apply_chat_template(
                [{"role": "user", "content": content}], tokenize=True,
                add_generation_prompt=True, return_tensors="pt", return_dict=True, padding=True,
            )
            inputs = {key: value.to(model.device) if hasattr(value, "to") else value for key, value in inputs.items()}
            torch.cuda.synchronize()
            preprocessing_seconds = time.perf_counter() - preprocess_start
            prefix_length = inputs["input_ids"].size(1)
            processed_input_shapes = {key: list(value.shape) if hasattr(value, "shape") else type(value).__name__
                                      for key, value in inputs.items()}
            configured_image_token_counts = {}
            for name, token_id in model.config.to_dict().items():
                if "image" in name and "token" in name and type(token_id) is int:
                    configured_image_token_counts[name] = {
                        "token_id": token_id, "count": int((inputs["input_ids"] == token_id).sum().item())}
            torch.cuda.reset_peak_memory_stats()
            generation_start = time.perf_counter()
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                generated = model.generate(**inputs, max_new_tokens=args.max_new_tokens, do_sample=False)
            torch.cuda.synchronize()
            generation_seconds = time.perf_counter() - generation_start
            tokens = generated[0, prefix_length:]
            decoded = processor.decode(tokens, skip_special_tokens=True)
            raw_decoded = processor.decode(tokens, skip_special_tokens=False)
            parsed = parse_points(decoded, image_sizes)
            result = {
                "case_id": case["id"], "task_id": task, "question": question,
                "model": args.checkpoint, "requested_revision": args.revision,
                "resolved_revision": getattr(model.config, "_commit_hash", None),
                "input_condition": "image_only_fixed_question" if condition == "image_only" else condition,
                "route_experiment_condition": case.get("route_experiment_condition"),
                "recorded_observations_supplied": case.get("history"),
                "image_order": "Image 1 earlier; Image 2 later; same camera" if condition == "ordered_image_comparison" else "current observation(s)",
                "input_images": input_metadata,
                "primary_rotation_clockwise_deg": rotations[0],
                "rotation_reason": "Explicit display-upright experiment condition; not a camera calibration",
                "point_coordinate_frame": "each indexed image after recorded rotation; pixel coordinates scaled to oriented_size",
                "pointing": parsed,
                "model_load_seconds": load_seconds,
                "model_shared_between_conditions": bool(args.followup_condition),
                "conversation_or_generation_cache_reused": False,
                "preprocessing_seconds": preprocessing_seconds,
                "generation_seconds": generation_seconds,
                "input_token_count": prefix_length,
                "processed_input_shapes": processed_input_shapes,
                "configured_image_token_counts": configured_image_token_counts,
                "generated_token_count": tokens.numel(),
                "generation_limit_reached": tokens.numel() >= args.max_new_tokens,
                "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
                "peak_cuda_reserved_bytes": torch.cuda.max_memory_reserved(),
                "gpu": torch.cuda.get_device_name(),
                "torch": torch.__version__, "transformers": transformers.__version__,
                "generation_settings": {"do_sample": False, "max_new_tokens": args.max_new_tokens, "dtype": "bfloat16"},
                "robot_actions_executed": False,
                "limitations": [
                    "Pointing is unvalidated image-space perception, not a grasp pose",
                    "The next-step response is a language proposal, not a controller command",
                    "Evaluation labels and future outcomes were not supplied",
                    "Any recorded measurements appear explicitly in question and recorded_observations_supplied",
                    "No control-state tensor or measured depth image was supplied to a robot policy",
                ],
            }
            (destination / "generated.txt").write_text(decoded)
            (destination / "generated_raw.txt").write_text(raw_decoded)
            (destination / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            draw_points(oriented[0], parsed["points"], destination / "points.jpg", task)
            summary.append({"case_id": case["id"], "task_id": task, "condition": condition,
                            "point_status": parsed["status"], "point_count": len(parsed["points"]),
                            "generation_seconds": generation_seconds})
            (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
            print(json.dumps(summary[-1]), flush=True)


if __name__ == "__main__":
    main()
