"""Prepare original archived images upright for independent landmark inspection.

Last checked 2026-10-10. Applies only the manifest's 90-degree display rotation;
does not read model predictions, remove existing SAM marks, or change calibration.
"""

import hashlib
import json
from pathlib import Path

from PIL import Image


def main():
    folder = Path(__file__).resolve().parent
    manifest = json.loads((folder / "cases.json").read_text())
    root = (folder / manifest["root_relative_to_manifest"]).resolve()
    output = folder / "grounding-views"
    output.mkdir(exist_ok=True)
    records = []
    for case in manifest["cases"]:
        if case["id"] not in ("pre_approach", "target_after_withdrawal"):
            continue
        entry = case["input"]["images"][0]
        if entry["rotation_clockwise_deg"] != 90:
            raise ValueError("Review display rotation before reuse")
        path = root / entry["path"]
        with Image.open(path) as image:
            if image.getexif().get(274, 1) != 1:
                raise ValueError("Unexpected EXIF rotation")
            upright = image.transpose(Image.Transpose.ROTATE_270)
            target = output / f'{case["id"]}.png'
            upright.save(target)
        records.append({"case_id": case["id"], "source": entry["path"],
                        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "upright_path": str(target), "upright_size_wh": list(upright.size),
                        "upright_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                        "rotation_clockwise_deg": 90, "annotation": entry["annotation"]})
    (output / "sources.json").write_text(json.dumps(records, indent=2) + "\n")
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    main()
