"""Run a short list of hand steps on leased arms and write what each really did (read back) with pictures.

The rehearsal (over_open_vessel.py) is built from these; this entry runs a hand-written list when a thing has to
be moved aside or looked at first. Each step is a JSON object; the list is a JSON file or a string.

    {"do": "go", "arm": "arm2", "at": "tip", "point": [F, L, H], "axis": [0, 0, -1], "closing": [0, 1, 0]}
    {"do": "shift", "arm": "arm2", "by_mm": [dF, dL, dH]}       # pose kept, read back
    {"do": "grip", "arm": "arm2", "mm": 40, "effort": 3000}     # over one second
    {"do": "roll", "arm": "arm2", "deg": -60}                   # about the tool, in place
    {"do": "pics", "tag": "after"}                              # fixed cameras and both wrists
    {"do": "fold", "arm": "arm2"} / {"do": "home", ...} / {"do": "release", "arm": "arm2"} / {"do": "wait", "s": 3}

    nohup python -u steps.py --out run01/s01 --steps '[...]' > run01/s01.log 2>&1 &
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

import bench


def run(steps: list, out: Path, purpose: str = "pipette over an open vessel: rehearsal") -> list:
    hands, log = {}, []
    out.mkdir(parents=True, exist_ok=True)

    def hand(name):
        if name not in hands:
            hands[name] = bench.Hand(bench.lease(name, purpose))
        return hands[name]

    for n, step in enumerate(steps):
        do, t0 = step["do"], time.time()
        row = {"n": n, "step": step}
        try:
            if do == "go":
                h = hand(step["arm"])
                row["result"] = h.go(step["point"], step.get("axis"), step.get("closing"), at=step.get("at", "flange"),
                                     duration_s=step.get("s", 4.0), rise_Nm=step.get("rise"),
                                     tries=step.get("tries", 2), close_enough_mm=step.get("close_enough_mm", 3.0))
            elif do == "shift":
                row["result"] = hand(step["arm"]).shift(np.asarray(step["by_mm"], float) / 1000.0, step.get("s", 3.0))
            elif do == "grip":
                row["result"] = hand(step["arm"]).grip_mm(step["mm"], step.get("s", 1.0), step.get("effort"))
            elif do == "roll":
                import turn_in_place as tip
                row["result"] = tip.turn(hand(step["arm"]).arm, step["deg"], step.get("camera", "head"))
            elif do == "unscrew":
                row["result"] = bench.unscrew(hand(step["arm"]), hand(step["holder"]) if step.get("holder") else None,
                                              step["cap_mm"], strokes=step.get("strokes", 8),
                                              stroke_deg=step.get("deg", -60.0), lift_mm=step.get("lift_mm", 8.0),
                                              effort_mNm=step.get("effort", 4000), out=out)
            elif do == "mark":
                import routes
                routes.MARKS = out.parent / "marks"
                row["result"] = bench.jsonable(routes.mark(step["arm"], step["name"], hand(step["arm"]).arm))
            elif do == "back":
                import routes
                routes.MARKS = out.parent / "marks"
                row["result"] = bench.jsonable(routes.back(hand(step["arm"]).arm, step["name"], step.get("s", 4.0)))
            elif do == "pics":
                row["result"] = bench.pictures(out, f"{n:02d}-{step.get('tag', 'pics')}", list(hands.values()),
                                               step.get("cameras", bench.FIXED))
            elif do == "fold":
                row["result"] = bench.jsonable(hand(step["arm"]).arm.park())
            elif do == "home":
                row["result"] = bench.jsonable(hand(step["arm"]).arm.go_home())
            elif do == "release":
                hands.pop(step["arm"], None)
                row["result"] = bench.release(step["arm"])
            elif do == "wait":
                time.sleep(float(step["s"]))
            elif do == "lease":
                hand(step["arm"])
            else:
                row["error"] = f"unknown step {do}"
        except Exception as exc:                                        # noqa: BLE001 - said; the list stops here
            row["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        if "arm" in step and step["arm"] in hands:
            p = hands[step["arm"]].pose()
            row["pose"] = {k: ([round(float(x), 4) for x in v] if hasattr(v, "__len__") else round(float(v), 2))
                           for k, v in p.items()}
        row["took_s"] = round(time.time() - t0, 1)
        log.append(bench.jsonable(row))
        (out / "steps.json").write_text(json.dumps(log, indent=1) + "\n")
        print(json.dumps(log[-1]), flush=True)
        if "error" in row:
            break
    return log


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", required=True, help="JSON list, or a path to one")
    a = ap.parse_args()
    text = Path(a.steps).read_text() if not a.steps.lstrip().startswith("[") else a.steps
    run(json.loads(text), Path(a.out))
