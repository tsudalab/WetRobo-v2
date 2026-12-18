"""Build two controlled input variants from one existing bench observation.

Last checked 2026-10-10. Full upright S/T rings and an independently unmarked
crop retain the same source observation. No intermediate coordinates or path
lines are supplied. Exact crop-to-original transforms and input hashes are
recorded for a separate metric adapter; this utility does not infer 3D or move.
"""
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
from PIL import Image, ImageDraw, ImageFont, ImageOps
from infer_fresh_route import supplied_endpoint_question, validate_manifest

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    source = ROOT / "experiments/molmo_er_grasp/run01"
    case, _ = validate_manifest(source / "manifest.json")
    raw = source / case["input"]["images"][0]["path"]
    original = ImageOps.exif_transpose(Image.open(raw)).convert("RGB")
    rotation = case["input"]["images"][0]["rotation_clockwise_deg"]
    if rotation:
        original = original.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[rotation])
    width, height = original.size
    anchors = [case["anchors"][name]["normalized_xy"] for name in ["start", "target"]]
    pixels = [[x * width / 1000, y * height / 1000] for x, y in anchors]
    margin = 160
    crop = [max(0, math.floor(min(p[0] for p in pixels) - margin)),
            max(0, math.floor(min(p[1] for p in pixels) - margin)),
            min(width, math.ceil(max(p[0] for p in pixels) + margin)),
            min(height, math.ceil(max(p[1] for p in pixels) + margin))]
    batch = {"root_relative_to_manifest": "../../..", "hardware_actions": False,
             "description": "Two transformed inputs from the same run01 observation, not fresh bench captures", "cases": []}
    for condition in ["marked", "crop"]:
        folder = source.parent / ("run01_" + condition)
        folder.mkdir(exist_ok=True)
        box = [0, 0, width, height] if condition == "marked" else crop
        picture = original.copy() if condition == "marked" else original.crop(box)
        if condition == "marked":
            draw = ImageDraw.Draw(picture)
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
            for (x, y), label, color in zip(pixels, ["S", "T"], ["#00FFFF", "#FF00FF"]):
                draw.ellipse((x - 12, y - 12, x + 12, y + 12), outline=color, width=3)
                draw.text((x + 17, y - 17), label, font=font, fill=color, stroke_width=2, stroke_fill="black")
        image_path = folder / "input.png"
        picture.save(image_path)
        mapped = [[round((x - box[0]) / picture.width * 1000, 4),
                   round((y - box[1]) / picture.height * 1000, 4)] for x, y in pixels]
        variant = copy.deepcopy(case)
        variant["id"] = "fresh_flask_cap_" + condition
        variant["input"]["images"] = [{"path": "input.png", "sha256": digest(image_path),
                                        "rotation_clockwise_deg": 0,
                                        "annotation": "S/T rings and labels only" if condition == "marked" else "unmarked crop"}]
        variant["input"]["experiment_condition"] = "same_observation_" + condition
        variant["input"]["question"] = supplied_endpoint_question(*mapped)
        for name, xy in zip(["start", "target"], mapped):
            variant["anchors"][name]["normalized_xy"] = xy
        variant["image_transform"] = {"original_upright_size_wh": [width, height],
                                      "crop_box_xyxy": box, "resize_scale": 1,
                                      "source_raw_sha256": digest(raw), "source_raw_rotation_clockwise_deg": rotation,
                                      "source_manifest_sha256": digest(source / "manifest.json"),
                                      "source_observation_sha256": digest(source / "observation.json"),
                                      "input_size_wh": list(picture.size), "crop_margin_px": margin if condition == "crop" else None,
                                      "to_original_upright": "x_original=x_input/resize_scale+crop_box_xyxy[0]; y_original=y_input/resize_scale+crop_box_xyxy[1]",
                                      "same_observation_as": "experiments/molmo_er_grasp/run01"}
        variant["interpretation"] = "Same captured observation; supplied-endpoint image-space drafting only; all 3D feasibility separate"
        (folder / "manifest.json").write_text(json.dumps({"root_relative_to_manifest": ".", "hardware_actions": False,
                                                        "cases": [variant]}, indent=2) + "\n")
        shutil.copyfile(source / "observation.json", folder / "observation.json")
        validate_manifest(folder / "manifest.json")
        variant["variant_manifest"] = str((folder / "manifest.json").relative_to(ROOT))
        variant["input"]["images"][0]["path"] = str(image_path.relative_to(ROOT))
        batch["cases"].append(variant)
    batch_folder = source.parent / "run01_variants"
    batch_folder.mkdir(exist_ok=True)
    (batch_folder / "manifest.json").write_text(json.dumps(batch, indent=2) + "\n")
    print(json.dumps({"batch_manifest": str(batch_folder / "manifest.json"), "crop_box_xyxy": crop,
                      "conditions": [case["id"] for case in batch["cases"]]}))


if __name__ == "__main__":
    main()
