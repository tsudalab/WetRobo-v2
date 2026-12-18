"""Read-only camera-reference comparison through hub.calibrate, 2026-10-24.

API search found hub.calibrate.view_shift; this entrypoint calls it unchanged.
Background correspondence can be ambiguous after the bench is rearranged. This
report is evidence for review, not an extra motion gate or a transform update.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def audit_reference(*, hub_root, cameras, output):
    sys.path.insert(0, str(hub_root))
    from hub import calibrate, vision
    from PIL import Image
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for camera in cameras:
        frame = vision.snapshot(camera)
        raw = output / f"{camera}-raw.png"
        Image.fromarray(frame.rgb).save(raw)
        rows.append({"camera": camera, "frame_unix_s": frame.unix_s,
                     "image": str(raw.resolve()),
                     "reference_comparison": calibrate.view_shift(camera, frame=frame)})
    report = {"created_s": time.time(), "motion_commanded": False,
              "calibration_changed": False, "cameras": rows}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--cameras", nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(audit_reference(**vars(parser.parse_args())), indent=2))
