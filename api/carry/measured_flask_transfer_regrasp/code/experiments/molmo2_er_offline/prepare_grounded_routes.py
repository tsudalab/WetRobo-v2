"""Build controlled image-only / coordinates / marked-coordinates route inputs.

Last checked 2026-10-10. Reads independently inspected coarse 2D landmarks,
not calibrated jaw-center truth. Only endpoints/regions are supplied, never
intermediate waypoints or a reference trajectory. Does not call a robot/model.
"""
import hashlib
import json
from pathlib import Path
import tarfile

from PIL import Image, ImageDraw, ImageFont
from infer_saved import QUESTIONS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    folder = Path(__file__).resolve().parent
    root = folder.parent.parent
    annotations = json.loads((folder / "grounding_landmarks.json").read_text())
    destination = folder / "grounded_inputs"
    destination.mkdir(exist_ok=True)
    cases = []
    for case in annotations["cases"]:
        original, upright = root / case["source"], root / case["upright_path"]
        if sha(original) != case["source_sha256"] or sha(upright) != case["upright_sha256"]:
            raise ValueError("Landmark source hash mismatch")
        image = Image.open(upright).convert("RGB")
        width, height = image.size
        if list(image.size) != case["upright_size_wh"]:
            raise ValueError("Landmark image size mismatch")
        plain_path = destination / (case["case_id"] + ".png")
        image.save(plain_path)
        anchors = {}
        for role, field in (("start", "distal_fingertip_region"), ("target", "cap_neck_target_region")):
            item = case[field]
            x, y = item["center_pixel_xy"]
            x0, y0, x1, y1 = item["region_xyxy"]
            if not (0 <= x0 <= x <= x1 < width and 0 <= y0 <= y <= y1 < height):
                raise ValueError("Invalid coarse anchor region")
            anchors[role] = {"pixel_xy": [x, y], "region_xyxy": [x0, y0, x1, y1],
                             "normalized_xy": [round(x/width*1000, 2), round(y/height*1000, 2)],
                             "normalized_region_xyxy": [round(x0/width*1000, 2), round(y0/height*1000, 2), round(x1/width*1000, 2), round(y1/height*1000, 2)]}
        marked = image.copy()
        draw = ImageDraw.Draw(marked)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 23)
        for role, symbol, color in (("start", "A", "#ffd400"), ("target", "B", "#ff70cc")):
            x, y = anchors[role]["pixel_xy"]
            draw.ellipse((x-9, y-9, x+9, y+9), outline=color, width=3)
            draw.text((x+14, y-13), symbol, font=font, fill=color, stroke_width=2, stroke_fill="black")
        marked_path = destination / (case["case_id"] + "-marked.png")
        marked.save(marked_path)
        hint = (
            "Additional coarse 2D landmarks visually inspected in this exact image are supplied below. "
            "They are approximate image anchors, not calibrated 3D positions or verified grasp poses. "
            "A is the current distal fingertip-region center, used as an approximate start; "
            "B is the intended flask cap/neck region, used as the grasp target. "
            "Coordinates and region bounds use the same 0-to-1000 full-image scale as your output. "
            f"A center={anchors['start']['normalized_xy']}, rough region [xmin,ymin,xmax,ymax]={anchors['start']['normalized_region_xyxy']}. "
            f"B center={anchors['target']['normalized_xy']}, rough region [xmin,ymin,xmax,ymax]={anchors['target']['normalized_region_xyxy']}. "
            "Use these as positional hints for the 2D route sketch. No intermediate route points, "
            "metric depths, physical clearances or demonstrated successful path have been supplied.\n\n"
        )
        for condition in ("image_only", "coordinates", "coordinates_marked"):
            source = marked_path if condition == "coordinates_marked" else plain_path
            question = QUESTIONS["route_json"]
            if condition != "image_only":
                extra = "The visible A/B markers indicate exactly these same supplied anchors.\n\n" if condition == "coordinates_marked" else ""
                question = hint + extra + question
            cases.append({"id": case["case_id"] + "__" + condition, "base_case": case["case_id"],
                          "condition": condition,
                          "comparison_source": {"path": str(plain_path.relative_to(root)), "rotation_clockwise_deg": 0},
                          "original_source": {"path": case["source"], "sha256": case["source_sha256"]},
                          "anchors": anchors, "anchors_provided_to_model": condition != "image_only",
                          "input": {"images": [{"path": str(source.relative_to(root)), "camera": case["camera"],
                                                "rotation_clockwise_deg": 0, "sha256": sha(source),
                                                "annotation": "existing cyan SAM" + (" plus supplied A/B anchor markers" if condition == "coordinates_marked" else "")}],
                                    "experiment_condition": condition, "question": question}})
    manifest = {"description": __doc__, "root_relative_to_manifest": "../..", "cases": cases,
                "landmarks_sha256": sha(folder / "grounding_landmarks.json"),
                "baseline_question_sha256": hashlib.sha256(QUESTIONS["route_json"].encode()).hexdigest(),
                "hardware_actions": False}
    manifest_path = folder / "grounding_cases.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    # This archive contains only this experiment's code and exact model inputs.
    paths = [manifest_path, folder / "infer_saved.py", folder / "cluster_grounded.sh"] + sorted(destination.glob("*.png"))
    archive = folder / "grounded-inputs.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        for path in paths:
            bundle.add(path, arcname=str(path.relative_to(root)))
    print(json.dumps({"manifest": str(manifest_path), "cases": len(cases), "archive": str(archive),
                      "landmarks": "coarse visual annotations, not exact jaw-center truth", "hardware_actions": False}))


if __name__ == "__main__":
    main()
