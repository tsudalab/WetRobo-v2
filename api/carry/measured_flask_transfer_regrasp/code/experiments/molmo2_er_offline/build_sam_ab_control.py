"""Match the older SAM-overlay visual format on saved run01 with exact A/B text.

Last checked 2026-10-11. Uses the recorded frame_1 cap mask and original bbox.
Overlay matches target_motion.py: .65 RGB + .35 cyan, then a 3-pixel cyan box.
Like that source pipeline, encode the raw overlay as default PIL JPEG, reload,
rotate 90 CW and save the model input PNG. This is archived run01, not a current
post-movement observation. No S/T marks, intermediate points or motion APIs.
"""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np
from PIL import Image, ImageDraw
from build_exact_ab_controls import validate_controls

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parent = ROOT / "experiments/molmo_er_grasp"
    source = parent / "run01"
    obs = json.loads((source / "observation.json").read_text())
    archive = np.load(source / "frame_1.npz", allow_pickle=False)
    rgb, mask = archive["rgb"], archive["cap_mask"].astype(bool)
    if not np.array_equal(rgb, np.asarray(Image.open(source / "raw_1.png").convert("RGB"))):
        raise ValueError("Saved NPZ RGB and original raw image differ")
    box = obs["target_observations"][1]["box_raw_xyxy"]
    pixels = rgb.copy()
    pixels[mask] = (.65 * pixels[mask] + .35 * np.array([0, 255, 255])).astype("uint8")
    picture = Image.fromarray(pixels)
    ImageDraw.Draw(picture).rectangle(box, outline="cyan", width=3)
    folder = parent / "run01_sam_ab"
    folder.mkdir(exist_ok=True)
    picture.save(folder / "sam_raw.jpg")
    with Image.open(folder / "sam_raw.jpg") as decoded:
        decoded.convert("RGB").transpose(Image.Transpose.ROTATE_270).save(folder / "input.png")
    case = copy.deepcopy(json.loads((parent / "run01_exact_ab_controls/manifest.json").read_text())["cases"][0])
    case["id"] = "run01_sam_exact_AB"
    case["input"]["experiment_condition"] = "same_observation_sam_exact_AB"
    case["input"]["images"] = [{"path": "experiments/molmo_er_grasp/run01_sam_ab/input.png",
                                "sha256": digest(folder / "input.png"), "rotation_clockwise_deg": 0,
                                "annotation": "Recorded cap SAM cyan mask and cyan box only, matching target_motion style"}]
    case["image_transform"]["annotation"] = {
        "source_frame_npz_sha256": digest(source / "frame_1.npz"),
        "source_mask_array_sha256": hashlib.sha256(mask.tobytes()).hexdigest(),
        "source_mask_true_pixels": int(mask.sum()), "raw_bbox_xyxy": box,
        "mask_formula": "(.65*rgb+.35*[0,255,255]).astype(uint8)",
        "bbox_color": "cyan", "bbox_width_pixels": 3,
        "raw_overlay_encoding": "PIL JPEG defaults, matching target_motion.py; reload before 90-degree CW rotation",
        "raw_overlay_sha256": digest(folder / "sam_raw.jpg"), "final_input_encoding": "PNG"}
    case["interpretation"] = "Saved pre-staging run01 observation; visual-format control only, never dispatch after a later robot move"
    (folder / "manifest.json").write_text(json.dumps({"root_relative_to_manifest": "../../..",
        "hardware_actions": False, "cases": [case]}, indent=2) + "\n")
    shutil.copyfile(source / "observation.json", folder / "observation.json")
    provenance, _ = validate_controls(folder, expected_count=1)
    (folder / "control_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(json.dumps(provenance, indent=2))


if __name__ == "__main__":
    main()
