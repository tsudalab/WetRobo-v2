"""The set on a bench of make-believe: pictures that are arrays, labels that arrive after the lift."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wrist_grasp_outcome as outcome  # noqa: E402


@pytest.fixture
def records(tmp_path, monkeypatch):
    monkeypatch.setattr(outcome, "records_dir", lambda: tmp_path)
    return tmp_path


def picture(tmp_path, name, content=b"a picture"):
    path = tmp_path / name
    path.write_bytes(content)
    return str(path)


def test_a_close_is_written_down_with_its_pictures_and_what_the_jaws_read(records, tmp_path):
    here = picture(tmp_path, "after.jpg")
    record = outcome.note("arm4", {"after-close": here, "before-close": None}, held=True,
                          closed_mm=39.5, cap_diameter_mm=34.0)
    assert record and record.endswith("-arm4")
    row = outcome.rows("arm4")[0]
    assert row["pictures"]["after-close"]["path"] == here
    assert row["pictures"]["after-close"]["sha256"] and "before-close" not in row["pictures"]
    assert row["held"] is True and row["label_source"] == outcome.JAWS_SOURCE
    assert row["facts"]["closed_mm"] == 39.5


def test_the_jaws_verdict_is_not_a_training_label_until_the_lift_confirms_it(records, tmp_path):
    held = outcome.note("arm4", {"after-close": picture(tmp_path, "held.jpg")}, held=True)
    empty = outcome.note("arm4", {"after-close": picture(tmp_path, "empty.jpg", b"another")}, held=True)
    assert outcome.dataset("arm4") == []                       # the jaws alone train nothing
    outcome.confirm(held, held=True, label_source="lift", rise_mm=86.5)
    outcome.confirm(empty, held=False, label_source="lift", why="the tube stayed in its hole")
    rows = outcome.dataset("arm4")
    assert [(r["id"], r["held"], r["jaws_held"]) for r in rows] == [(held, True, True), (empty, False, True)]
    assert all(row["label_source"] == "lift" and row["present"] for row in rows)
    assert len(outcome.dataset("arm4", trust=None)) == 2        # every labelled attempt, to score the jaws


def test_the_last_word_wins_and_nothing_earlier_is_rewritten(records, tmp_path):
    record = outcome.note("arm1", {"after-close": picture(tmp_path, "one.jpg")}, held=True)
    outcome.confirm(record, held=True, label_source="lift")
    time.sleep(0.002)
    outcome.confirm(record, held=False, label_source="person", why="labowner: the cap was in the rack, not held")
    only = outcome.dataset("arm1")
    assert len(only) == 1 and only[0]["held"] is False and only[0]["label_source"] == "person"
    assert len(outcome.rows("arm1")) == 3                      # both labels are still in the file


def test_pictures_that_went_to_the_archive_are_listed_rather_than_lost(records, tmp_path):
    gone = picture(tmp_path, "gone.jpg")
    record = outcome.note("arm2", {"after-close": gone}, held=False)
    outcome.confirm(record, held=False, label_source="image review")
    Path(gone).unlink()                                        # as the offload does a few hours later
    rows = outcome.dataset("arm2")
    assert rows[0]["present"] is False and outcome.missing(rows) == [gone]
    assert rows[0]["sha256"], "the picture is still identifiable when it comes back"


def test_a_record_that_cannot_be_written_does_not_stop_the_step(monkeypatch, tmp_path):
    blocked = tmp_path / "a-file-not-a-folder"
    blocked.write_text("")                                     # mkdir under a file cannot succeed
    monkeypatch.setattr(outcome, "records_dir", lambda: blocked / "records")
    assert outcome.note("arm4", {"after-close": "/pictures/after.jpg"}, held=True) is None
    assert outcome.confirm("1.0-arm4", held=True) is None


def separable(n=12, seed=0):
    """Pictures of two kinds: bright between the pads (something there) and dark (nothing)."""
    rng = np.random.default_rng(seed)
    vectors, labels = [], []
    for i in range(n):
        held = i % 2 == 0
        cells = rng.normal(0.2, 0.05, (6, 6))
        cells[2:4, 2:4] += 0.6 if held else 0.0
        vectors.append(outcome.features(cells))
        labels.append(held)
    return vectors, labels


def test_the_baseline_classifier_separates_the_two_kinds_of_picture():
    vectors, labels = separable()
    model = outcome.fit(vectors, labels)
    assert model["examples"] == 12 and model["held_examples"] == 6
    said = [outcome.predict(model, v) >= 0.5 for v in vectors]
    assert said == labels


def test_features_do_not_follow_the_room_light():
    rng = np.random.default_rng(1)
    cells = rng.normal(0.3, 0.05, (6, 6))
    np.testing.assert_allclose(outcome.features(cells), outcome.features(cells * 0.6 + 0.2), atol=1e-3)
    with pytest.raises(ValueError):
        outcome.features(np.zeros((2, 2, 2)))


def test_a_day_is_tested_on_a_model_that_never_saw_it_and_the_jaws_are_scored_too():
    vectors, labels = separable(16)
    day = time.time()
    # Both answers on both days: a day that held every time could not be tested at all.
    rows = [{"id": str(i), "held": labels[i], "unix_s": day - 86400 * ((i // 2) % 2), "present": True,
             "picture": f"/pictures/{i}.jpg", "jaws_held": True} for i in range(len(labels))]
    out = outcome.evaluate(rows, vectors=vectors)
    assert len(out["days"]) == 2 and out["tested"] == 16 and out["accuracy"] >= 0.8
    assert out["interval_95"][0] > 0.5 and out["jaws_agree"] == 0.5   # the width rule called every close held
    one_day = outcome.evaluate(rows[:1], vectors=vectors[:1])
    assert one_day.get("accuracy") is None and "not enough" in one_day["why"]


def test_advise_reports_a_probability_and_keeps_quiet_when_there_is_no_model(records, tmp_path):
    vectors, labels = separable()
    model = outcome.fit(vectors, labels)
    model["evaluation"] = {"accuracy": 0.9}
    model["side"], model["crop"] = 6, 1.0
    held = np.full((6, 6), 0.2)
    held[2:4, 2:4] += 0.6
    said = outcome.advise(held, model)
    assert said["held_probability"] > 0.5 and said["tested_accuracy"] == 0.9 and "stops nothing" in said["note"]
    elsewhere = np.full((6, 6), 0.2)
    elsewhere[0, 0] += 0.6                                               # bright, but not between the pads
    assert outcome.advise(elsewhere, model)["held_probability"] < said["held_probability"]
    assert outcome.advise(held, arm="arm4") is None                      # no model trained yet
    assert outcome.advise("/pictures/not-there.jpg", model) is None      # an unreadable picture is silent
    (tmp_path / "arm4-model.json").write_text(json.dumps(model))
    assert outcome.advise(held, arm="arm4")["held_probability"] > 0.5


def test_report_counts_what_is_there_and_says_what_to_fetch(records, tmp_path):
    one = outcome.note("arm4", {"after-close": picture(tmp_path, "a.jpg")}, held=True)
    outcome.confirm(one, held=True, label_source="lift")
    two = outcome.note("arm4", {"after-close": picture(tmp_path, "b.jpg", b"bb")}, held=True)
    outcome.confirm(two, held=False, label_source="lift")
    outcome.note("arm4", {"after-close": picture(tmp_path, "c.jpg", b"cc")}, held=False)   # jaws only
    Path(tmp_path / "b.jpg").unlink()
    out = outcome.report("arm4")
    assert out["attempts_with_a_label"] == 3 and out["trainable"] == 2 and out["held"] == 1
    assert out["pictures_here"] == 1 and out["fetch_from_the_archive"] == [str(tmp_path / "b.jpg")]
    assert out["by_label_source"]["lift"] == {"held": 1, "not_held": 1}
    assert out["by_label_source"][outcome.JAWS_SOURCE] == {"held": 0, "not_held": 1}
    assert "why" in out["evaluation"]                       # one picture is not a test


def test_training_without_both_answers_says_so_rather_than_fitting(records, tmp_path):
    one = outcome.note("arm3", {"after-close": picture(tmp_path, "only.jpg")}, held=True)
    outcome.confirm(one, held=True, label_source="lift")
    out = outcome.train("arm3")
    assert out["examples"] == 1 and "both a held and a not-held" in out["why"]
