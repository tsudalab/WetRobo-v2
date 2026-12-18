"""Build raw and matched SAM-visual-format exact A/B conditions for a source run.

Last checked 2026-10-11. Reads only the specified run's raw image, recorded mask,
observations and measured anchors. The old successful case supplies wording
only; its coordinates and pixels are never used. Neither condition contains
intermediate points. Output candidates require fresh geometry revalidation.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from build_exact_ab_controls import validate_controls
from infer_fresh_route import validate_manifest

ROOT = Path(__file__).resolve().parents[2]
TASK = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", type=Path, required=True)
    args = parser.parse_args()
    source = args.source_run.resolve()
    source_case, _ = validate_manifest(source / "manifest.json")
    obs = json.loads((source / "observation.json").read_text())
    raw = source / source_case["input"]["images"][0]["path"]
    index = int(raw.stem.split("_")[-1])
    archive_path = source / f"frame_{index}.npz"
    archive = np.load(archive_path, allow_pickle=False)
    rgb, mask = archive["rgb"], archive["cap_mask"].astype(bool)
    if not np.array_equal(rgb, np.asarray(Image.open(raw).convert("RGB"))):
        raise ValueError("NPZ RGB differs from recorded source image")
    rotation = source_case["input"]["images"][0]["rotation_clockwise_deg"]
    raw_image = ImageOps.exif_transpose(Image.open(raw)).convert("RGB")
    rotate = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}
    upright = raw_image.transpose(rotate[rotation]) if rotation else raw_image
    sam_folder = source.with_name(source.name + "_sam_ab")
    sam_folder.mkdir(exist_ok=True)
    box = obs["target_observations"][index]["box_raw_xyxy"]
    pixels = rgb.copy()
    pixels[mask] = (.65 * pixels[mask] + .35 * np.array([0, 255, 255])).astype("uint8")
    sam = Image.fromarray(pixels)
    ImageDraw.Draw(sam).rectangle(box, outline="cyan", width=3)
    sam.save(sam_folder / "sam_raw.jpg")
    with Image.open(sam_folder / "sam_raw.jpg") as decoded:
        ready = decoded.convert("RGB")
        if rotation:
            ready = ready.transpose(rotate[rotation])
        ready.save(sam_folder / "input.png")
    template = next(case for case in json.loads((TASK / "assumed_route_cases.json").read_text())["cases"]
                    if case["base_case"] == "target_after_withdrawal")
    question = template["input"]["question"]
    for label, name in [("A", "start"), ("B", "target")]:
        question = question.replace(f"{label}={template['anchors'][name]['normalized_xy']}",
                                    f"{label}={source_case['anchors'][name]['normalized_xy']}")
    cases = []
    for condition, image_path, image_rotation in [("raw", raw, rotation), ("sam", sam_folder / "input.png", 0)]:
        case = copy.deepcopy(source_case)
        case["id"] = source.name + "_" + condition + "_exact_AB"
        case["input"]["experiment_condition"] = condition + "_exact_AB_new_observation"
        case["input"]["question"] = question
        case["input"]["images"] = [{"path": str(image_path.relative_to(ROOT)),
                                    "sha256": digest(image_path), "rotation_clockwise_deg": image_rotation,
                                    "annotation": "none" if condition == "raw" else "recorded SAM cap cyan mask and bbox only"}]
        case["image_transform"] = {"original_upright_size_wh": list(upright.size),
                                   "crop_box_xyxy": [0, 0, *upright.size], "resize_scale": 1,
                                   "source_raw_sha256": digest(raw), "source_raw_rotation_clockwise_deg": rotation,
                                   "source_observation_sha256": digest(source / "observation.json"),
                                   "source_frame_npz_sha256": digest(archive_path), "input_size_wh": list(upright.size),
                                   "source_run": str(source.relative_to(ROOT))}
        if condition == "sam":
            case["image_transform"]["annotation"] = {"mask_formula": "(.65*rgb+.35*[0,255,255]).astype(uint8)",
                "mask_array_sha256": hashlib.sha256(mask.tobytes()).hexdigest(), "raw_bbox_xyxy": box,
                "bbox_width_pixels": 3, "raw_overlay_encoding": "PIL default JPEG then rotate and save PNG",
                "raw_overlay_sha256": digest(sam_folder / "sam_raw.jpg")}
        case["evaluator_only"] = {"paired_target_difference_m": obs["paired_target_difference_m"],
                                  "requires_fresh_geometry_revalidation_before_motion": True}
        case["interpretation"] = "Image-space candidate for the specified captured source run; no waypoint correction and no automatic execution"
        cases.append(case)
    folder = source.with_name(source.name + "_ab_pair")
    folder.mkdir(exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps({"root_relative_to_manifest": "../../..",
        "hardware_actions": False, "source_run": str(source.relative_to(ROOT)), "cases": cases}, indent=2) + "\n")
    # Standalone SAM manifest preserves the same converter-compatible schema.
    (sam_folder / "manifest.json").write_text(json.dumps({"root_relative_to_manifest": "../../..",
        "hardware_actions": False, "cases": [cases[1]]}, indent=2) + "\n")
    shutil.copyfile(source / "observation.json", folder / "observation.json")
    shutil.copyfile(source / "observation.json", sam_folder / "observation.json")
    provenance, _ = validate_controls(folder)
    (folder / "control_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(json.dumps({"batch_dir": str(folder), "conditions": provenance}, indent=2))


if __name__ == "__main__":
    main()
