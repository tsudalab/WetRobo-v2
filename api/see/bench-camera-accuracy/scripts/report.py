"""Summarise the saved camera comparisons. Summarizes numeric records only.
find_api returned saved-rgbd-correspondence-review and multiview-snapshot, which handle images.
This is the offline statistical reduction after capture, including failed rows for report_outcome."""

import csv
import json
import sys
from pathlib import Path

import numpy as np


def summary(data):
    rows = []
    for method in "abcdefgh":
        for name in data["references"]:
            samples = [s for s in data["rows"] if s["target"] == name and s["method"] == method]

            def avg(k):
                v = [s[k] for s in samples if s[k] is not None]
                if v:
                    return float(np.mean(v))

            x = np.array([s["xyz"] for s in samples if s["xyz"] is not None])
            sigma = x.std(axis=0, ddof=1) if len(x) > 1 else None
            rows.append(
                dict(
                    method=method,
                    target=name,
                    n=len(x),
                    mean_H_mm=avg("horizontal"),
                    mean_abs_Z_mm=avg("vertical"),
                    scatter_xy_mm=None if sigma is None else np.linalg.norm(sigma[:2]),
                    sd_Z_mm=None if sigma is None else sigma[2],
                    depth_fraction=avg("valid_fraction"),
                    seconds=avg("seconds"),
                )
            )
    return rows


def render(root):
    data = json.loads((root / "measurements.json").read_text())
    rows = summary(data)
    with (root / "summary.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    def fmt(x, n=1):
        return "—" if x is None else f"{x:.{n}f}"

    def pair(x, y, n=1):
        return "—" if x is None else f"{fmt(x, n)} / {fmt(y, n)}"

    names = [
        "Front + side",
        "Orbbec depth",
        "Front + height",
        "D405 far",
        "D405 near",
        "Module2 + height",
        "Wrist stereo",
        "Fixed → far",
    ]
    lines = [
        "# Five-frame results",
        "",
        "Errors are mean horizontal distance and mean absolute vertical error in mm. Spread is horizontal sample scatter and vertical sample SD in mm. Times are seconds per frame or frame set, excluding approach and review. See [the study](../REPORT.md) for limitations.",
        "",
        "| Method | Point | Valid | H / V error | H / V spread | Valid depth | Seconds |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        k, t = r["method"], r["target"]
        z = r["depth_fraction"]
        depth = "—" if z is None else f"{z:.1%}"
        error = pair(r["mean_H_mm"], r["mean_abs_Z_mm"])
        spread = pair(r["scatter_xy_mm"], r["sd_Z_mm"], 3)
        lines.append(
            f"| {k} · {names[ord(k) - 97]} | {t} | {r['n']}/5 | {error} | {spread} | {depth} | {fmt(r['seconds'], 3)} |"
        )
    lines += [
        "",
        "## Actual wrist views",
        "",
        "Distances are vertical camera height above the reference in mm. Each travel time is the measured move into that view from its actual predecessor, excluding the subsequent two-second pause and image capture. A shared view incurs travel once.",
        "",
        "| Point | Far mm | Near mm | Stereo separation mm | Far / near travel s | Other stereo / module travel s |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    if (root / "audit.json").exists():
        audit = json.loads((root / "audit.json").read_text())
        for t, bursts in data["views"].items():
            v = bursts[0]
            a = audit[t]
            if not all(k in v for k in ("far", "near", "other", "module")):
                continue
            sep = np.linalg.norm(np.array(v["far"]["o"]) - v["other"]["o"])
            travel = lambda k: a[k]["approach_s"]
            lines.append(
                f"| {t} | {fmt(a['far']['above_mm'])} | {fmt(a['near']['above_mm'])} | {fmt(sep)} | {pair(travel('far'), travel('near'))} | {pair(travel('other'), travel('module'))} |"
            )
    (root / "TABLE.md").write_text("\n".join(lines) + "\n")
    for r in rows:
        print(*["-" if v is None else round(v, 3) if isinstance(v, float) else v for v in r.values()])
    return rows


if __name__ == "__main__":
    render(Path(sys.argv[1]))
