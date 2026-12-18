"""Bind saved ER points to original image pixels; emit inert JSON only.

Last checked 2026-10-10. No calibrated geometry, SAM verification or robot client.
Coordinates follow infer_saved.py's continuous edge convention: normalized 1
means width/height, not the last pixel centre. Explicit rotation is inverted;
thumbnail resizing does not change normalized coordinates. Nonidentity EXIF is
refused because current result metadata does not preserve its inverse mapping.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re


FRAME_DESCRIPTION = "each indexed image after recorded rotation; pixel coordinates scaled to oriented_size"
FEATURES = {"flask": "culture_flask_whole_object", "fingertips": "midpoint_between_fingertips", "gripper": "distal_gripper_assembly"}
CONDITIONS = {"image_only_fixed_question", "history_assisted", "ordered_image_comparison"}


def pair(value, name):
    if not isinstance(value, list) or len(value) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError(f"Invalid {name}")
    return value


def size(value, name):
    pair(value, name)
    if any(not isinstance(v, int) or v <= 0 for v in value):
        raise ValueError(f"Invalid {name}")
    return value


def inverse_normalized(u, v, clockwise):
    if clockwise == 0:
        return [u, v]
    if clockwise == 90:
        return [v, 1 - u]
    if clockwise == 180:
        return [1 - u, 1 - v]
    if clockwise == 270:
        return [1 - v, u]
    raise ValueError("Unsupported rotation")


def adapt(result, bindings):
    """Pure adapter; bindings are hash-verified original image facts from caller."""
    if result.get("point_coordinate_frame") != FRAME_DESCRIPTION:
        raise ValueError("Unknown point-coordinate convention")
    condition = result.get("input_condition")
    feature = FEATURES.get(result.get("task_id"))
    if condition not in CONDITIONS or feature is None:
        raise ValueError("Unsupported input condition or ambiguous pointing feature")
    parsed = result.get("pointing", {})
    if parsed.get("status") != "parsed_unvalidated_points" or parsed.get("parse_errors") or not parsed.get("points"):
        raise ValueError("Missing or invalid parsed points")
    images = result.get("input_images")
    if not isinstance(images, list) or not images:
        raise ValueError("Missing image metadata")
    frames = []
    for meta in images:
        digest = meta.get("sha256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or digest not in bindings:
            raise ValueError("Image hash has no verified binding")
        binding = bindings[digest]
        if binding.get("exif_orientation", 1) != 1:
            raise ValueError("Nonidentity EXIF needs an explicit inverse transform")
        raw_size = size(binding["raw_size"], "raw image size")
        if not binding.get("camera") or size(meta["source_size"], "source_size") != raw_size:
            raise ValueError("Camera missing or original image shape mismatch")
        angle = meta.get("rotation_clockwise_deg")
        if type(angle) is not int or angle not in (0, 90, 180, 270):
            raise ValueError("Unsupported rotation")
        oriented = raw_size[::-1] if angle in (90, 270) else raw_size
        if size(meta["oriented_size"], "oriented_size") != oriented:
            raise ValueError("Rotated image shape mismatch")
        resized = size(meta["inference_size"], "inference_size")
        if any(a > b for a, b in zip(resized, oriented)):
            raise ValueError("Unknown enlargement convention")
        # PIL thumbnail preserves aspect, modulo integer rounding at either side.
        scale = min(resized[0] / oriented[0], resized[1] / oriented[1])
        if any(abs(a - scale * b) > 1.01 for a, b in zip(resized, oriented)):
            raise ValueError("Unknown resize/crop convention")
        frames.append({"sha256": digest, "camera": binding["camera"], "path": binding.get("path"),
                       "raw_size_wh": raw_size, "oriented_size_wh": oriented,
                       "inference_size_wh": resized, "rotation_clockwise_deg": angle,
                       "annotation": binding.get("annotation", "unknown"), "capture_unix_s": None})
    candidates = []
    for point in parsed["points"]:
        index = point.get("image_index")
        if type(index) is not int or not 1 <= index <= len(frames):
            raise ValueError("Point image index outside input set")
        frame = frames[index - 1]
        u, v = pair(point.get("normalized_xy"), "normalized point")
        if not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("Point outside image domain")
        den = {"molmo2_coords_1000": 1000, "legacy_xy_percent": 100}.get(point.get("format"))
        if den is None or point.get("normalization_denominator") != den:
            raise ValueError("Unknown normalized point format")
        coords = pair(point.get("coordinates"), "native coordinates")
        pixels = pair(point.get("pixel_xy"), "oriented pixels")
        if any(abs(a / den - b) > 1e-9 for a, b in zip(coords, [u, v])):
            raise ValueError("Native and normalized point disagree")
        if any(abs(a - b * c) > 1e-6 for a, b, c in zip(pixels, [u, v], frame["oriented_size_wh"])):
            raise ValueError("Point pixel coordinates use wrong image shape or resize")
        raw_uv = inverse_normalized(u, v, frame["rotation_clockwise_deg"])
        raw_xy = [a * b for a, b in zip(raw_uv, frame["raw_size_wh"])]
        inside = all(0 <= a < b for a, b in zip(raw_xy, frame["raw_size_wh"]))
        candidates.append({"image_index": index, "point_index": point.get("point_index"),
                           "feature": feature, "frame": frame, "raw_normalized_xy": raw_uv,
                           "raw_pixel_xy": raw_xy, "pixel_sampling_in_bounds": inside,
                           "status": "unverified_candidate" if inside else "boundary_not_sampleable",
                           "sam_verified": False, "metric_position": None})
    return {"description": __doc__, "status": "inert_unverified_candidates", "case_id": result.get("case_id"),
            "task_id": result["task_id"], "input_condition": condition,
            "model": result.get("model"), "model_revision": result.get("resolved_revision") or result.get("requested_revision"),
            "image_order": result.get("image_order"), "candidates": candidates,
            "coordinate_convention": "continuous image edges; no rounding or clipping; model resize undone by normalized coordinates",
            "uncertainty": "not calibrated; no metric or probabilistic confidence supplied",
            "hardware_actions": False, "execution_authorized": False}


def main():
    from PIL import Image
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = json.loads(args.result.read_text())
    manifest = json.loads(args.manifest.read_text())
    root = (args.manifest.parent / manifest.get("root_relative_to_manifest", ".")).resolve()
    needed = {image["sha256"] for image in result["input_images"]}
    bindings = {}
    for group in ("cases", "history_conditions", "comparison_conditions"):
        for case in manifest.get(group, []):
            for entry in case.get("input", {}).get("images", []):
                if not isinstance(entry, dict) or not entry.get("camera"):
                    continue
                path = (root / entry["path"]).resolve()
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest not in needed:
                    continue
                with Image.open(path) as image:
                    binding = {"camera": entry["camera"], "path": str(path), "raw_size": list(image.size),
                               "annotation": entry.get("annotation", "unknown"),
                               "exif_orientation": image.getexif().get(274, 1)}
                if digest in bindings and bindings[digest]["camera"] != binding["camera"]:
                    raise ValueError("Same image hash assigned to conflicting cameras")
                bindings[digest] = binding
    adapted = adapt(result, bindings)
    adapted["result_sha256"] = hashlib.sha256(args.result.read_bytes()).hexdigest()
    adapted["manifest_sha256"] = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(adapted, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"output": str(args.output), "candidates": len(adapted["candidates"]), "hardware_actions": False}))


if __name__ == "__main__":
    main()
