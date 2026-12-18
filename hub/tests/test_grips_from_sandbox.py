"""A grip made inside an agent's sandbox is written down too (firstbench, 2026-12-11: the sandboxes of Codex and of the
local models cannot write state/grips.jsonl, so none of their grips was recorded, and the bench microphone silenced
the closes made without a move). No arm: Arm._note_grip on a stand-in, a read-only folder for the main log."""
import json
import time
import types

from hub import fallen, motion, recorder


def test_a_grip_whose_log_cannot_be_written_goes_to_the_motion_records_and_is_read_back(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    (state / "grips.jsonl").write_text(json.dumps({"unix_s": 1.0, "arm": "arm4", "holding": False}) + "\n")
    notes = tmp_path / "motion"
    notes.mkdir()
    monkeypatch.setattr(motion, "GRIPS", state / "grips.jsonl")
    monkeypatch.setattr(motion, "GRIP_NOTES", notes)
    monkeypatch.setattr(fallen, "note_grip", lambda *a, **k: None)
    began = time.time() - 1.0
    hand = types.SimpleNamespace(name="arm3", profile={}, ee=lambda: [0.3, 0.0, 0.7], _grip_began=(began, 0.99))
    (state / "grips.jsonl").chmod(0o444)
    state.chmod(0o555)                                         # as inside the sandbox
    try:
        motion.Arm._note_grip(hand, 0.0, 0.15, "the microtube")
    finally:
        state.chmod(0o755)
        (state / "grips.jsonl").chmod(0o644)
    written = list(notes.glob("arm3-gripnote-*.json"))
    assert len(written) == 1 and len((state / "grips.jsonl").read_text().splitlines()) == 1
    assert json.loads(written[0].read_text().splitlines()[0])["unix_s"] == round(began, 3)
    rows = motion.grip_rows(0.0, state / "grips.jsonl", notes)
    assert [r["arm"] for r in rows] == ["arm4", "arm3"] and rows[1]["holding"] and rows[1]["expect"] == "the microtube"
    assert motion.grip_rows(began, state / "grips.jsonl", notes) == rows[1:]
    windows = recorder.event_windows("arm3", began - 30, time.time() + 30, notes, state / "grips.jsonl")
    assert len(windows) == 1 and windows[0][0] <= began <= windows[0][1]                # its sound is kept
