"""Will this close hold? A classifier of the wrist camera's picture, taught by the bench's own grips.

Operator, 2026-12-08: 「持てた時と持てなかった時のwristカメラにおける画像でclassifier作れば？」. The wrist camera is
fixed to the hand: a thing between the open pads lies in the same part of every picture, whatever the arm's pose.
So a small picture and a logistic regression can learn "between the pads / not" from this bench's own closes - the
jaws say afterwards whether each held (hub/motion.py grip(): where they stopped), which labels the picture taken
before. Local models judged wrist pictures badly (2026-12-08: ten closes on nothing after looking each time).

    import sys; sys.path.insert(0, "<hub>/api/see/held-in-wrist")
    import held_in_wrist as hiw
    got = hiw.will_hold("arm1")             # the hand at its approach, open; takes a new wrist picture
    got["p"], got["holds"]                  # how likely a close now is to hold; p over 0.5
    got["examples"], got["right_of"]        # how many examples taught it, and how it did on runs it had not seen

Examples live in state/held_in_wrist/<arm>/ (pictures and index.jsonl): `add()` writes one, `collect.py` makes
them on the bench with deliberate misses, `from_grips()` cuts them from the day's wrist recordings at every grip
written down in state/grips.jsonl. `train()` fits and says how it did, leaving one run out at a time.

It refuses nothing: it gives a number. Read Status in SKILL.md before relying on it.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SIZE = (16, 12)                                     # the picture as the classifier sees it (width, height)
MIN_EXAMPLES = 30                                   # under this (or with one kind only) it says so and gives no number
WAIT_S = 20.0                                       # wrist cameras publish every ~6 s


def _hub() -> Path:
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


WHENS = ("close", "hover")     # the picture just before the close (the hand down, open) / before coming down


def store(arm_name: str, when: str = "close") -> Path:
    """Where an arm's examples and classifier are kept; one of each for every moment a picture is judged at."""
    return _hub() / "state" / "held_in_wrist" / arm_name / when


def wrist_camera(arm_name: str) -> str | None:
    """The name of the camera on this arm's hand (devices.json "wrist_of"), or None."""
    _hub()
    from hub import registry
    return next((c.get("name") for c in registry.devices()["cameras"].values() if c.get("wrist_of") == arm_name), None)


def fresh(camera: str, since: float, wait_s: float = WAIT_S) -> tuple[np.ndarray, float] | None:
    """The first picture of this camera taken after `since` (RGB, as state/frames keeps it), and its time."""
    from PIL import Image
    root = _hub()
    meta, image = root / "state" / "frames" / f"{camera}.json", root / "state" / "frames" / f"{camera}.jpg"
    end = time.time() + wait_s
    while time.time() < end:
        try:
            taken = float(json.loads(meta.read_text()).get("unix_s") or 0)
            if taken > since:
                return np.asarray(Image.open(image).convert("RGB")), taken
        except (OSError, ValueError):
            pass
        time.sleep(0.3)
    return None


def feature(rgb: np.ndarray) -> np.ndarray:
    """The picture as numbers: shrunk to SIZE, its saturation and brightness (a blue cap is colour, a clear tube
    is edges of brightness, the bare table is neither), each less its own mean so that the room's light at the
    time counts for little."""
    import cv2
    small = cv2.resize(np.asarray(rgb, np.uint8), SIZE, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV).astype(np.float32) / 255.0
    s, v = hsv[:, :, 1], hsv[:, :, 2]
    return np.concatenate([s.ravel(), (v - v.mean()).ravel()])


def fit(X: np.ndarray, y: np.ndarray, l2: float = 3.0, steps: int = 600, rate: float = 0.3) -> dict:
    """A logistic regression (plain numpy: the bench's Python has no learning library), both kinds weighing the
    same however many of each there are."""
    X, y = np.asarray(X, float), np.asarray(y, float)
    mean, spread = X.mean(0), X.std(0) + 0.05           # 0.05: a pixel that hardly ever changes is not blown up
    Z = (X - mean) / spread
    weight = np.where(y > 0.5, 0.5 / max(y.sum(), 1), 0.5 / max(len(y) - y.sum(), 1)) * len(y)
    w, b = np.zeros(Z.shape[1]), 0.0
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
        w -= rate * (Z.T @ ((p - y) * weight) / len(y) + l2 * w / len(y))
        b -= rate * float(np.mean((p - y) * weight))
    return {"mean": mean.tolist(), "spread": spread.tolist(), "w": w.tolist(), "b": b}


def chance(model: dict, x: np.ndarray) -> float:
    z = (np.asarray(x, float) - np.asarray(model["mean"])) / np.asarray(model["spread"])
    return float(1.0 / (1.0 + np.exp(-(z @ np.asarray(model["w"]) + model["b"]))))


def examples(arm_name: str, when: str = "close") -> list[dict]:
    """Every example of this arm: {"picture", "held", "run", ...} (index.jsonl; one whose picture is gone is left out)."""
    folder, out = store(arm_name, when), []
    try:
        lines = (folder / "index.jsonl").read_text().splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if (folder / row["picture"]).is_file():
            out.append(row)
    return out


def add(arm_name: str, rgb: np.ndarray, held: bool, run: str, when: str = "close", **more) -> dict:
    """Keep one example: the wrist picture before a close, and whether the close held. `run`: what the examples of
    one sitting share (a run's name): train() leaves one run out at a time, since pictures of one sitting look
    alike and would flatter it. `when`: "close" (the hand down around the thing, about to close) or "hover" (over
    it, before coming down: operator, 2026-12-08, 「掴む動作の直前もあるといいのでは？事前に成功確率を上げる
    という意味で」)."""
    from PIL import Image
    folder = store(arm_name, when)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 1000:03d}-{'held' if held else 'empty'}.jpg"
    Image.fromarray(np.asarray(rgb, np.uint8)).save(folder / name, quality=90)
    row = {"picture": name, "held": bool(held), "run": run, "unix_s": round(time.time(), 2), **more}
    with (folder / "index.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def _load(arm_name: str, rows: list[dict], when: str = "close") -> tuple[np.ndarray, np.ndarray]:
    from PIL import Image
    folder = store(arm_name, when)
    X = np.array([feature(np.asarray(Image.open(folder / r["picture"]).convert("RGB"))) for r in rows])
    return X, np.array([1.0 if r["held"] else 0.0 for r in rows])


def train(arm_name: str, when: str = "close", write: bool = True) -> dict:
    """Fit this arm's classifier from its examples and say how it does on runs it has not seen (each run left out
    in turn). Written to model.json beside the examples. With too few examples, or one kind only: {"ok": False, "why"}."""
    rows = examples(arm_name, when)
    held = sum(1 for r in rows if r["held"])
    out = {"ok": False, "arm": arm_name, "when": when, "examples": len(rows), "held": held, "empty": len(rows) - held}
    if len(rows) < MIN_EXAMPLES or min(held, len(rows) - held) < 5:
        out["why"] = (f"{len(rows)} examples ({held} held, {len(rows) - held} not): under {MIN_EXAMPLES}, or fewer "
                      f"than 5 of one kind; make more with collect.py")
        return out
    X, y = _load(arm_name, rows, when)
    runs = [str(r.get("run")) for r in rows]
    right, tried, wrong = 0, 0, []
    for run in sorted(set(runs)):
        test = np.array([q == run for q in runs])
        if test.all() or len(set(y[~test])) < 2:
            continue
        model = fit(X[~test], y[~test])
        for i in np.nonzero(test)[0]:
            p = chance(model, X[i])
            tried += 1
            if (p > 0.5) == bool(y[i]):
                right += 1
            else:
                wrong.append({"picture": rows[i]["picture"], "held": rows[i]["held"], "p": round(p, 2)})
    model = fit(X, y)
    out.update(ok=True, runs=len(set(runs)), right=right, of=tried, wrong=wrong[:20],
               trained=time.strftime("%Y-%m-%d %H:%M"))
    if write:
        (store(arm_name, when) / "model.json").write_text(json.dumps({**model, **{k: out[k] for k in
                                                    ("arm", "examples", "held", "empty", "runs", "right", "of", "trained")}}))
    return out


def will_hold(arm_name: str, rgb: np.ndarray | None = None, when: str = "close") -> dict:
    """How likely a close is to hold, by the wrist picture (a new one is taken unless `rgb` is given). when="close":
    the hand is down around the thing, about to close. when="hover": the hand is over it and has yet to come down
    (a low number there: measure again before going down at all)."""
    out = {"ok": False, "arm": arm_name, "when": when}
    try:
        model = json.loads((store(arm_name, when) / "model.json").read_text())
    except (OSError, ValueError):
        out["why"] = "no classifier for this arm yet: train() after collect.py has made examples"
        return out
    if rgb is None:
        camera = wrist_camera(arm_name)
        got = fresh(camera, time.time()) if camera else None
        if got is None:
            out["why"] = f"no new picture from the wrist camera ({camera})"
            return out
        rgb, out["picture_unix_s"] = got[0], round(got[1], 2)
    p = chance(model, feature(rgb))
    out.update(ok=True, p=round(p, 3), holds=bool(p > 0.5), examples=model.get("examples"),
               right_of=f"{model.get('right')}/{model.get('of')}", trained=model.get("trained"))
    return out


def from_grips(arm_name: str, since: float = 0.0, low_m: float | None = None) -> list[dict]:
    """Examples cut from the wrist recordings at the closes written down in state/grips.jsonl since `since`: for
    each close that began open, the last wrist frame before it began (at most 12 s before) and whether the jaws
    stopped on something. `low_m`: only closes with the hand (the row's "ee") at most this high above the table,
    which leaves out closing the empty hand in the air. Returns the rows added."""
    import bisect
    import cv2
    root, camera = _hub(), wrist_camera(arm_name)
    frame = None
    if low_m is not None:
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        frame = TableFrame(Arm(arm_name))
    known = {r.get("grip_unix_s") for r in examples(arm_name)}
    frames = []
    for index in sorted((root / "state" / "recordings").glob(f"*/*-{camera}.frames.jsonl")):
        for k, line in enumerate(index.read_text().splitlines()):
            frames.append((float(json.loads(line)["unix_s"]), str(index)[:-len(".frames.jsonl")] + ".mp4", k))
    frames.sort()
    added = []
    try:                        # with the grips made inside agents' sandboxes (state/motion/*-gripnote-*.json, 12-11)
        from hub.motion import grip_rows
        grips = grip_rows(0.0, root / "state" / "grips.jsonl", root / "state" / "motion")
    except ImportError:
        try:
            grips = [json.loads(line) for line in (root / "state" / "grips.jsonl").read_text().splitlines()
                     if line.strip()]
        except OSError:
            grips = []
    for g in grips:
        if g.get("arm") != arm_name or g["unix_s"] < since or g["unix_s"] in known or not g.get("began_s"):
            continue
        if not (g["commanded"] < 0.2 and (g.get("from") or 0) >= 0.25):
            continue                                    # not a close from open
        if frame is not None and (not g.get("ee") or float(frame.table(np.asarray(g["ee"], float))[2]) > low_m):
            continue
        k = bisect.bisect_right(frames, (g["began_s"] - 0.3, "~", 0)) - 1
        if k < 0 or g["began_s"] - frames[k][0] > 12.0 or not Path(frames[k][1]).is_file():
            continue
        video = cv2.VideoCapture(frames[k][1])
        video.set(cv2.CAP_PROP_POS_FRAMES, frames[k][2])
        ok, bgr = video.read()
        if not ok:
            continue
        added.append(add(arm_name, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), g["holding"],
                         run=time.strftime("grips-%Y%m%d-%H", time.localtime(g["unix_s"])), source="grips",
                         grip_unix_s=g["unix_s"], closed_to=g["measured"], frame_age_s=round(g["began_s"] - frames[k][0], 1)))
    return added
