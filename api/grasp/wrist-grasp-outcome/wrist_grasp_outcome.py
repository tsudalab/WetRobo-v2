"""The wrist pictures of closes that held and closes that did not, kept as one labelled set, and a
baseline classifier over it.

    note(arm, {"after-close": path}, held=..., label_source=...)  one attempt: its pictures and its label
    confirm(record_id, held=..., label_source="lift")             the label the lift (or a person) proved
    dataset(arm=None)                                             one row per attempt, with its final label
    evaluate(dataset())                                           leave-one-day-out accuracy, and the jaws' own
    train(arm=None) / advise(picture, model)                      a probability to report; never a veto

Why this exists. The hub's verdict at a close is the jaws' width alone (`hub/motion.py` grip: the jaws
stopped short of empty-closed), and this lab has written down more than once that a width is not a held
object - 12-07 a grip that held read 39.8 mm against a 34 mm cap, and widths in the cap's own band have
come from a rack rim and from a tube below the cap. The wrist camera looks straight down the pads and sees
what the fixed cameras cannot: whether something stands between them. Labowner's reader asked for the obvious
next step under the 2026-12-08 video (tube_to_another_hole_20261208_codex):
"持てた時と持てなかった時のwristカメラにおける画像でclassifier作れば?" - make a classifier from the wrist
pictures of the times it could hold and the times it could not.

Nothing here can be trained before the pictures are labelled, and nothing was labelling them: `grip_cap`
took wrist pictures at the hover, the touch and before the close, printed their paths, and the pictures
were offloaded to the archive a few hours later with no record of how that attempt ended. So this unit is
first a recorder (one JSONL row per close: the pictures, their sha256, what the jaws read, the label and
where the label came from) and second the classifier the rows allow.

Two things to keep straight, because they decide whether the classifier is worth anything:

- **The label is not the jaws' verdict.** A model trained on `held = the jaws stopped short` only learns to
  reproduce the rule it is meant to improve on. `note()` records that verdict as the starting label with
  `label_source="jaws at the close"`; the label that counts arrives later from the lift (`confirm()`), from
  the image review, or from a person. `dataset()` returns only those by default (`trust=TRUSTED_SOURCES`).
- **It reports, it never refuses.** `advise()` returns a probability and a sentence for the result and for
  whoever is watching, beside the jaws' own verdict. No call in this unit stops, gates or retries a motion,
  and none should be given that job: the lab's standing rule is that a check which can refuse work piles up
  (AGENTS.md, operator 2026-10-24).

Searched before writing (2026-12-10, `grep` over the whole workspace, this session's hub tools being
read-only): nothing records grasp outcomes against images - `tasks/drill` counts trials by a measured `ok`
but keeps no pictures, `grasp/finger_contact_review` and `grasp/review-grasp-contact` are an agent's review
of one attempt, `carry/flask_cycles/visual_lift` tracks a body region after a lift, and the only wrist
pictures taken anywhere are `cap/grip-cap-from-above.wrist_picture`, which this unit calls rather than
copies. The classifier of `models/` is somebody else's vendored code, not a grasp outcome.

Written 2026-12-10 with no arm leased: the recorder is wired into the close, the classifier waits for the
rows that wiring will produce.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import uuid
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TAG = "after-close"                 # the picture a classifier is asked about: the pads where they stopped
TRUSTED_SOURCES = ("lift", "image review", "person")
JAWS_SOURCE = "jaws at the close"
SIDE = 24                           # the picture is reduced to SIDE x SIDE grey cells
CROP = 0.5                          # the middle of the wrist view: where the pads meet (a hypothesis of this
                                    # bench's wrist mounting, not a measurement - widen it if the pads sit off centre)


def _hub() -> Path:
    """The hub this copy of the unit lives in, with the sibling units it calls on the path."""
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    for path in (root, root / "api" / "tasks" / "drill", HERE.parent.parent / "tasks" / "drill",
                 HERE.parent.parent / "cap" / "grip-cap-from-above", root / "api" / "cap" / "grip-cap-from-above"):
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))
    return root


def _drill():
    """tasks/drill, for the member, the unit version and the Wilson interval; None when it is not reachable."""
    try:
        _hub()
        import drill
        return drill
    except Exception:                                   # noqa: BLE001 - the set is still a set without the drill
        return None


def records_dir() -> Path:
    return _hub() / "state" / "grasp_outcomes"


def records_path(arm: str) -> Path:
    return records_dir() / f"{arm}.jsonl"


def _member() -> str:
    drill = _drill()
    return drill._member() if drill is not None else "unknown"


def _unit_version(unit) -> str | None:
    drill = _drill()
    return None if drill is None else drill.unit_version(unit)


def _unit_name(unit) -> str | None:
    """area/unit, wherever this copy of it lives, so rows from a workspace and from the hub compare."""
    if unit is None:
        return None
    folder = Path(unit)
    return f"{folder.resolve().parent.name}/{folder.resolve().name}" if folder.is_dir() else str(unit)


def wilson(ok: int, n: int) -> list[float]:
    drill = _drill()
    if drill is not None:
        return drill.wilson(ok, n)
    if n == 0:
        return [0.0, 1.0]
    p, z = ok / n, 1.96
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    centre = p + z * z / (2 * n)
    return [round(max(0.0, (centre - half) / (1 + z * z / n)), 3), round(min(1.0, (centre + half) / (1 + z * z / n)), 3)]


def _seen(path: str | None) -> dict:
    """What is kept of a picture so it is still identifiable after it has gone to the archive."""
    row: dict = {"path": str(path) if path else None}
    try:
        data = Path(path).read_bytes()                  # type: ignore[arg-type]
        row["sha256"], row["bytes"] = hashlib.sha256(data).hexdigest()[:16], len(data)
    except (OSError, TypeError):
        pass
    return row


def note(arm: str, pictures: dict, *, held: bool | None = None, label_source: str = JAWS_SOURCE,
         unit=None, why: str | None = None, records: Path | None = None, **facts) -> str | None:
    """Write down one close: its wrist pictures, what was measured, and the label as it stands now.

    arm: the arm's name. pictures: {tag: path}, tag being where in the step it was taken ("after-close",
    "before-close", "touch", "hover"); a None path is dropped. held: True when something was between the
    pads, False when the jaws closed on nothing, None when it is not known yet - the honest value at a
    close whose lift has not happened. Returns the record's id, for `confirm`, or None when the records
    cannot be written (a read-only state, no hub): a picture never stands in the way of the step, and
    neither does writing it down.
    """
    kept = {tag: _seen(path) for tag, path in (pictures or {}).items() if path}
    record_id = f"{time.time():.3f}-{uuid.uuid4().hex[:6]}-{arm}"   # two closes never share a row, however fast
    row = {"id": record_id, "unix_s": round(time.time(), 3), "arm": arm, "member": _member(),
           "unit": _unit_name(unit), "unit_version": _unit_version(unit),
           "pictures": kept, "held": None if held is None else bool(held),
           "label_source": None if held is None else label_source, "why": why, "facts": _plain(facts)}
    return record_id if _append(arm, row, records) else None


def confirm(record_id: str | None, *, held: bool | None, label_source: str = "lift", why: str | None = None,
            arm: str | None = None, pictures: dict | None = None, records: Path | None = None, **facts) -> str | None:
    """The label the lift, the image review or a person settled, appended to the attempt `record_id`.

    `pictures` are the ones taken at that moment ({"after-lift": path}): they join the attempt's own in
    `dataset()`, under their own tags, so the pads under load are an example too. The file is only ever
    appended to: an earlier label is never rewritten, so a label that was itself wrong stays visible. The
    last confirmation wins in `dataset()`.
    """
    if not record_id:
        return None
    arm = arm or str(record_id).rsplit("-", 1)[-1]
    row = {"id": f"{time.time():.3f}-{uuid.uuid4().hex[:6]}-{arm}", "confirms": record_id,
           "unix_s": round(time.time(), 3), "arm": arm,
           "member": _member(), "held": None if held is None else bool(held), "label_source": label_source,
           "why": why, "pictures": {tag: _seen(path) for tag, path in (pictures or {}).items() if path},
           "facts": _plain(facts)}
    return record_id if _append(arm, row, records) else None


def _append(arm: str, row: dict, records: Path | None = None) -> bool:
    try:
        folder = Path(records) if records else records_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"{arm}.jsonl").open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        return True
    except Exception:                                   # noqa: BLE001 - the step goes on without its record
        return False


def _plain(value):
    drill = _drill()
    if drill is not None:
        return drill._plain(value)
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return str(value)


def rows(arm: str | None = None, *, records: Path | None = None) -> list[dict]:
    """Every row written for this arm (all arms when None), oldest first."""
    folder = Path(records) if records else records_dir()
    out: list[dict] = []
    for path in sorted(folder.glob(f"{arm or '*'}.jsonl")) if folder.is_dir() else []:
        for line in path.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return sorted(out, key=lambda r: r.get("unix_s", 0.0))


def dataset(arm: str | None = None, *, tag: str = TAG, trust=TRUSTED_SOURCES, records: Path | None = None) -> list[dict]:
    """One row per close that has a picture `tag` and a label: {id, arm, unix_s, picture, held, label_source,
    jaws_held, present}. `trust` keeps only labels from those sources - by default the lift, the image review
    and a person, never the jaws' own verdict at the close, which is what the pictures are meant to improve
    on. trust=None keeps every labelled attempt (useful to see how often the jaws were right, not to train).
    `present` says the picture is still on disk here; `missing()` lists the rest for `archive_fetch`.
    """
    attempts, labels, later = {}, {}, {}
    for row in rows(arm, records=records):
        if row.get("confirms"):
            later.setdefault(row["confirms"], {}).update(row.get("pictures") or {})
            if row.get("held") is not None:
                labels[row["confirms"]] = row
        elif row.get("pictures"):
            attempts[row["id"]] = row
    out = []
    for key, attempt in attempts.items():
        pictures = {**attempt["pictures"], **later.get(key, {})}
        picture = (pictures.get(tag) or {}).get("path")
        if not picture:
            continue
        final = labels.get(key, attempt)
        if final.get("held") is None:
            continue
        source = final.get("label_source") or JAWS_SOURCE
        if trust is not None and source not in trust:
            continue
        out.append({"id": key, "arm": attempt.get("arm"), "unix_s": attempt.get("unix_s", 0.0), "picture": picture,
                    "sha256": (pictures.get(tag) or {}).get("sha256"),
                    "held": bool(final["held"]), "label_source": source,
                    "jaws_held": attempt.get("held"), "unit_version": attempt.get("unit_version"),
                    "facts": attempt.get("facts") or {}, "present": Path(picture).is_file()})
    return sorted(out, key=lambda r: r["unix_s"])


def missing(examples: list[dict]) -> list[str]:
    """The pictures of these examples that are no longer on this disk: they went to the lab's archive a few
    hours after they were written (AGENTS.md). `archive_fetch` brings them back to the same paths."""
    return [row["picture"] for row in examples if not row.get("present")]


def features(picture, *, side: int = SIDE, crop: float = CROP) -> np.ndarray:
    """One picture as a vector: the middle `crop` of it, in grey, reduced to side x side cells, each cell
    centred and scaled by the picture's own spread so that the room's light does not decide the answer.
    `picture` is a path, or an array of grey values (for a test, or a picture already read)."""
    if isinstance(picture, (str, Path)):
        from PIL import Image                            # pillow is the lab's image reader everywhere else
        with Image.open(picture) as image:
            grey = image.convert("L")
            width, height = grey.size
            box = ((1 - crop) / 2 * width, (1 - crop) / 2 * height, (1 + crop) / 2 * width, (1 + crop) / 2 * height)
            cells = np.asarray(grey.crop(box).resize((side, side)), float) / 255.0
    else:
        cells = np.asarray(picture, float)
        if cells.ndim != 2:
            raise ValueError("a picture is a path or a two-dimensional array of grey values")
    flat = cells.reshape(-1)
    return (flat - flat.mean()) / (flat.std() + 1e-6)


def fit(x, y, *, rounds: int = 800, step: float = 0.5, l2: float = 0.02) -> dict:
    """Logistic regression (gradient descent, L2), the smallest thing that can answer the question at all.
    x: one row per example, y: 1 for held, 0 for not. Returns {"w", "b", "rounds", "examples"}."""
    x, y = np.atleast_2d(np.asarray(x, float)), np.asarray(y, float).reshape(-1)
    if x.shape[0] != y.shape[0] or x.shape[0] == 0:
        raise ValueError(f"{x.shape[0]} example(s) against {y.shape[0]} label(s)")
    w, b = np.zeros(x.shape[1]), 0.0
    for _ in range(rounds):
        error = 1.0 / (1.0 + np.exp(-(x @ w + b))) - y
        w -= step * (x.T @ error / len(y) + l2 * w)
        b -= step * float(error.mean())
    return {"w": w.tolist(), "b": float(b), "rounds": rounds, "examples": int(len(y)),
            "held_examples": int(y.sum()), "side": SIDE, "crop": CROP}


def predict(model: dict, x) -> float:
    """How sure the model is that something is between the pads, 0 to 1."""
    value = float(np.asarray(x, float) @ np.asarray(model["w"], float) + model["b"])
    return float(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, value)))))


def _day(unix_s: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(unix_s))


def evaluate(examples: list[dict], *, vectors=None, **fit_kw) -> dict:
    """Leave one day out: train on the other days, answer this day's pictures, count. A day is the smallest
    group that keeps one scene's pictures out of its own training set - a classifier that has seen the same
    tube in the same hole an hour earlier is not being tested. Reports the jaws' own score on the same
    examples, so that a model is only worth wiring in when it beats the width rule it would stand beside."""
    usable = [row for row in examples if row.get("present") or vectors is not None]
    if vectors is None:
        vectors = [features(row["picture"]) for row in usable]
    labels = [bool(row["held"]) for row in usable]
    groups = [_day(row.get("unix_s", 0.0)) for row in usable]
    jaws = [row for row in usable if row.get("jaws_held") is not None]
    out = {"examples": len(usable), "held": int(sum(labels)), "days": sorted(set(groups)),
           "skipped_missing_picture": len(examples) - len(usable),
           "jaws_agree": (round(sum(bool(r["jaws_held"]) == bool(r["held"]) for r in jaws) / len(jaws), 3)
                          if jaws else None), "jaws_examples": len(jaws)}
    folds = sorted(set(groups))
    if len(folds) < 2 or len(set(labels)) < 2:
        out["why"] = ("not enough to test yet: two days and both answers are needed "
                      f"(have {len(folds)} day(s), {len(set(labels))} answer(s))")
        return out
    right, tested = 0, 0
    for fold in folds:
        train_i = [i for i, g in enumerate(groups) if g != fold]
        test_i = [i for i, g in enumerate(groups) if g == fold]
        if len({labels[i] for i in train_i}) < 2:
            continue
        model = fit([vectors[i] for i in train_i], [labels[i] for i in train_i], **fit_kw)
        for i in test_i:
            right += int((predict(model, vectors[i]) >= 0.5) == labels[i])
            tested += 1
    out.update(tested=tested, right=right, accuracy=round(right / tested, 3) if tested else None,
               interval_95=wilson(right, tested))
    return out


def train(arm: str | None = None, *, records: Path | None = None, output: Path | None = None, **fit_kw) -> dict:
    """Fit on everything labelled so far and say how it did when tested a day at a time. Writes the model
    beside the records as <arm>-model.json when `output` is given or an arm is named."""
    examples = [row for row in dataset(arm, records=records) if row["present"]]
    gone = missing(dataset(arm, records=records))
    if len({row["held"] for row in examples}) < 2:
        return {"examples": len(examples), "why": "both a held and a not-held picture are needed to fit",
                "fetch_from_the_archive": gone}
    vectors = [features(row["picture"]) for row in examples]
    model = fit(vectors, [row["held"] for row in examples], **fit_kw)
    model["evaluation"] = evaluate(examples, vectors=vectors, **fit_kw)
    model["arm"], model["trained_unix_s"], model["member"] = arm, round(time.time(), 1), _member()
    path = Path(output) if output else (records_dir() / f"{arm}-model.json" if arm else None)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(model))
        model["path"] = str(path)
    model["fetch_from_the_archive"] = gone
    return model


def default_model_path(arm: str) -> Path:
    return records_dir() / f"{arm}-model.json"


def advise(picture, model=None, *, arm: str | None = None) -> dict | None:
    """What the pictures say about this close, to report beside the jaws' width - never instead of it, and
    never as a reason to stop. None when there is no model yet, no picture, or the picture cannot be read."""
    try:
        if model is None:
            if arm is None:
                return None
            path = default_model_path(arm)
            if not path.is_file():
                return None
            model = json.loads(path.read_text())
        elif isinstance(model, (str, Path)):
            model = json.loads(Path(model).read_text())
        probability = predict(model, features(picture, side=int(model.get("side", SIDE)),
                                              crop=float(model.get("crop", CROP))))
        accuracy = (model.get("evaluation") or {}).get("accuracy")
        return {"held_probability": round(probability, 3), "trained_on": model.get("examples"),
                "tested_accuracy": accuracy, "picture": str(picture),
                "note": "a report from the wrist picture, beside the jaws' verdict; it stops nothing"}
    except Exception:                                   # noqa: BLE001 - an opinion is never in the way of the step
        return None


def report(arm: str | None = None, *, records: Path | None = None) -> dict:
    """Where the set stands: how many closes are written down, how many carry a label worth training on,
    how many pictures are still here, and what a classifier would score today."""
    everything = dataset(arm, trust=None, records=records)
    trainable = dataset(arm, records=records)
    counts: dict = {}
    for row in everything:
        key = row["label_source"]
        counts.setdefault(key, {"held": 0, "not_held": 0})["held" if row["held"] else "not_held"] += 1
    out = {"arm": arm, "attempts_with_a_label": len(everything), "by_label_source": counts,
           "trainable": len(trainable), "held": sum(row["held"] for row in trainable),
           "pictures_here": sum(row["present"] for row in trainable),
           "fetch_from_the_archive": missing(trainable),
           "records": str((Path(records) if records else records_dir()))}
    present = [row for row in trainable if row["present"]]
    if present:
        try:
            out["evaluation"] = evaluate(present)
        except Exception as exc:                        # noqa: BLE001 - the counts are worth having on their own
            out["evaluation"] = {"why": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("report", "train"):
        command = sub.add_parser(name)
        command.add_argument("--arm")
        command.add_argument("--records")
        if name == "train":
            command.add_argument("--output")
    says = sub.add_parser("advise")
    says.add_argument("picture")
    says.add_argument("--model")
    says.add_argument("--arm")
    args = parser.parse_args()
    if args.cmd == "report":
        print(json.dumps(report(args.arm, records=Path(args.records) if args.records else None), indent=1))
    elif args.cmd == "train":
        print(json.dumps(train(args.arm, records=Path(args.records) if args.records else None,
                               output=Path(args.output) if args.output else None), indent=1))
    else:
        print(json.dumps(advise(args.picture, args.model, arm=args.arm), indent=1))
