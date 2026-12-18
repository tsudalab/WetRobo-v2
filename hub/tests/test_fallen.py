"""Things that fell, were dropped or knocked over are listed on the monitor until they are put back (2026-12-07)."""
import importlib.util
import io
import json
from pathlib import Path

import pytest

from hub import fallen

ROOT = Path(__file__).resolve().parents[2]
PROFILE = {"name": "arm3", "table": "left", "gripper": {"empty_closed_ratio": 0.0014}}


@pytest.fixture(autouse=True)
def bench(tmp_path, monkeypatch):
    state = tmp_path / "fallen"
    monkeypatch.setattr(fallen, "STATE", state)
    monkeypatch.setattr(fallen, "OPEN", state / "open.json")
    monkeypatch.setattr(fallen, "LOG", state / "log.jsonl")
    monkeypatch.setattr(fallen, "HELD", state / "held")
    return state


def test_listed_until_cleared_and_the_log_keeps_both(bench):
    rec = fallen.add("cap of the 50 mL tube", "back of the right table", "right", "labowner")
    assert [r["id"] for r in fallen.items()] == [rec["id"]]
    assert fallen.items("left") == [] and fallen.items("right")[0]["what"] == "cap of the 50 mL tube"
    with pytest.raises(ValueError):
        fallen.clear(rec["id"], "")
    fallen.clear(rec["id"], "labowner")
    assert fallen.items() == []
    with pytest.raises(KeyError):
        fallen.clear(rec["id"], "labowner")
    events = [json.loads(line)["event"] for line in (bench / "log.jsonl").read_text().splitlines()]
    assert events == ["added", "cleared"]


def test_a_hand_that_closes_to_empty_without_opening_dropped_what_it_held(bench):
    fallen.note_grip("arm3", 0.0, 0.42, 0.0014, "falcon_50ml")         # stopped on the tube's body
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.42}) is None  # still holding
    item = fallen.watch_hand(PROFILE, {"gripper_ratio": 0.0016, "ee_xyz_m": [0.3, 0.1, 0.2]})
    assert item and item["what"] == "arm3 dropped falcon_50ml" and item["table"] == "left"
    assert item["source"] == "hand" and not (bench / "held" / "arm3.json").exists()
    # Operator, 2026-12-15: only what needs a person is listed - a drop from the hand is noted in the log
    assert item["listed"] is False and fallen.items() == []
    assert json.loads(fallen.LOG.read_text().splitlines()[-1])["event"] == "noted"
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.0016}) is None  # said once


def test_opening_on_purpose_is_not_a_drop(bench):
    fallen.note_grip("arm3", 0.0, 0.42, 0.0014)
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.9}) is None    # opened by a command other than grip()
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.0014}) is None  # closed on nothing afterwards
    fallen.note_grip("arm3", 0.0, 0.42, 0.0014)
    fallen.note_grip("arm3", 1.0, 0.98, 0.0014)                           # grip(1.0): let go
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.0014}) is None
    fallen.note_grip("arm3", 0.0, 0.0015, 0.0014)                         # closed on nothing: holds nothing
    assert fallen.watch_hand(PROFILE, {"gripper_ratio": 0.0014}) is None
    assert fallen.items() == []


def test_the_problem_screen_lists_what_has_fallen(monkeypatch):
    spec = importlib.util.spec_from_file_location("problem_screen", ROOT / "admin/site/problem_screen.py")
    screen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(screen)
    status = {"arms": [], "cameras": [], "fallen": [
        {"id": "1206-1730-1", "what": "cap of the 50 mL tube", "where": "at the back", "table": "right",
         "since": "2026-12-06 17:30", "by": "labowner-codex"}]}
    monkeypatch.setattr(screen.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(status).encode()))
    monkeypatch.setattr(screen, "arm_profiles", lambda: {})
    lines = {key: (ja, en) for key, ja, en in screen.find_problems()}
    ja, en = lines["fallen:1206-1730-1"]
    assert ja[0] == "人の手が要る：cap of the 50 mL tube" and "右テーブル" in ja[1]
    assert "hub/fallen.py clear 1206-1730-1" in en[1]


def test_a_wrist_camera_is_not_reported_as_fallen_over(monkeypatch, tmp_path):
    from hub import camview, registry
    monkeypatch.setattr(camview, "STATUS", tmp_path / "status.json")
    monkeypatch.setattr(camview, "REFS", tmp_path)
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {"u": {"name": "module", "wrist_of": "arm3"}}})
    monkeypatch.setattr(camview, "check", lambda *a, **k: pytest.fail("a wrist camera's view is not compared"))
    out = camview.check_all(["module"])
    assert out["module"]["state"] == "on a wrist" and out["module"]["reported"] is False


def test_agents_report_and_clear_through_the_hub():
    from hub import mcp_server
    names = {t[0] for t in mcp_server.TOOLS}
    assert {"report_fallen", "clear_fallen", "fallen"} <= names
    rec = mcp_server.BY_NAME["report_fallen"]({"agent": "tester", "what": "15 mL tube on its side",
                                               "where": "beside the blue rack", "table": "left"})
    assert mcp_server.BY_NAME["fallen"]({"table": "left"})["fallen"][0]["id"] == rec["id"]
    assert mcp_server._fallen_on("left")["fallen_here"][0]["what"] == "15 mL tube on its side"
    mcp_server.BY_NAME["clear_fallen"]({"agent": "tester", "id": rec["id"]})
    assert fallen.items() == [] and mcp_server._fallen_on("left") == {}


def test_every_grip_tells_the_list_what_the_hand_holds(bench, monkeypatch):
    from hub import motion
    monkeypatch.setattr(motion, "GRIPS", bench / "grips.jsonl")

    class Hand:
        name, profile = "arm3", {"gripper": {"empty_closed_ratio": 0.0014}}

    motion.Arm._note_grip(Hand(), 0.0, 0.42, "falcon_50ml")
    assert json.loads((bench / "held" / "arm3.json").read_text())["expect"] == "falcon_50ml"
    src = (ROOT / "hub/motion.py").read_text()
    assert src.count("self._note_grip(ratio, measured, expect)") == 2          # both ways grip() can end


def test_every_grip_is_written_down_with_its_times_and_where_the_jaws_stopped(bench, monkeypatch):
    """Operator, 2026-12-08: a classifier of the wrist camera's pictures at grips that held and grips that did not.
    No grip was recorded anywhere; the examples had to be dug out of reports and transcripts."""
    from hub import motion
    monkeypatch.setattr(motion, "GRIPS", bench / "grips.jsonl")

    class Hand:
        name, profile = "arm3", {"gripper": {"empty_closed_ratio": 0.0014}}
        _grip_began = (1000.0, 0.65)

    motion.Arm._note_grip(Hand(), 0.0, 0.33, "falcon_50ml")              # stopped on the tube
    motion.Arm._note_grip(Hand(), 0.0, 0.002, None)                      # closed on nothing
    motion.Arm._note_grip(Hand(), 0.65, 0.647, None)                     # opened
    rows = [json.loads(line) for line in (bench / "grips.jsonl").read_text().splitlines()]
    assert [r["holding"] for r in rows] == [True, False, False]
    assert rows[0]["arm"] == "arm3" and rows[0]["began_s"] == 1000.0 and rows[0]["from"] == 0.65
    assert rows[0]["commanded"] == 0.0 and rows[0]["measured"] == 0.33 and rows[0]["unix_s"] > 1000.0


# ---- looking again (operator, 2026-12-15: "it lists a great many, but I think it is 0 now") -------------------

def _listed(what, table, age_s, now):
    rec = fallen.add(what, "on the table", table, "labowner")
    listed = json.loads(fallen.OPEN.read_text())
    listed[rec["id"]]["since_s"] = now - age_s
    fallen.OPEN.write_text(json.dumps(listed))
    return rec["id"]


def test_what_the_eye_twice_does_not_see_is_cleared_and_the_rest_stays(bench):
    now = 1_000_000.0
    gone = _listed("blue cap", "right", 86400, now)
    there = _listed("pipette tip", "right", 86400, now)
    unclear = _listed("microtube lid", "right", 86400, now)
    fresh = _listed("50 mL tube", "right", 60, now)                 # reported a minute ago: left alone
    asked = []

    def ask(question, pictures):
        asked.append(question)
        return "1: NO\n2: YES\n3: UNSURE", "test-eye"

    shots = lambda table: [("head", b"jpeg")]
    first = fallen.recheck(now=now, ask=ask, pictures=shots)
    assert first["cleared"] == [] and len(asked) == 1 and "50 mL tube" not in asked[0]
    soon = fallen.recheck(now=now + 60, ask=ask, pictures=shots)    # two NOs a minute apart are not enough
    assert soon["cleared"] == []
    later = fallen.recheck(now=now + 60 + fallen.RECHECK_GAP_S, ask=ask, pictures=shots)
    assert later["cleared"] == [gone]
    left = {r["id"] for r in fallen.items()}
    assert left == {there, unclear, fresh}
    log = [json.loads(line) for line in fallen.LOG.read_text().splitlines()]
    assert any(e["event"] == "cleared" and e["id"] == gone and e["by"] == "auto-check" for e in log)


def test_no_pictures_of_a_table_means_nothing_is_asked_or_cleared(bench):
    now = 1_000_000.0
    _listed("blue cap", "left", 86400, now)
    out = fallen.recheck(now=now, ask=lambda q, p: ("1: NO", "eye"), pictures=lambda table: [])
    assert out["asked"] == 0 and len(fallen.items()) == 1


def test_the_eye_is_asked_without_a_tool_list(bench, monkeypatch):
    """2026-12-15: every recheck failed with HTTP 400 - vLLM refuses "tools": [] - so none ran for an hour."""
    from hub import localagent
    sent = {}
    monkeypatch.setattr(localagent, "settings", lambda: {"model": "eye", "base_url": "http://x/v1", "label": "Eye",
                                                          "plain_request": {"chat_template_kwargs": {"enable_thinking": False}}})
    def post(conf, body, timeout_s):
        sent.update(body)
        return {"choices": [{"message": {"content": "1: NO"}}]}
    monkeypatch.setattr(localagent, "_post", post)
    answer, label = fallen.eye_ask("is it there?", [("head", b"\xff\xd8jpeg")])
    assert (answer, label) == ("1: NO", "Eye")
    assert "tools" not in sent and sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent["messages"][0]["content"][-1]["type"] == "image_url"


def test_frequent_looks_clear_it_once_it_has_not_been_seen_for_long_enough_and_a_sighting_starts_again(bench):
    """2026-12-15: a monitor restarted for new code looks at once; four looks in ten minutes never had two of them
    RECHECK_GAP_S apart, so nothing was cleared. What counts is how long every look has missed it."""
    now = 1_000_000.0
    item = _listed("blue cap", "left", 86400, now)
    answers = iter(["1: NO", "1: NO", "1: YES", "1: NO", "1: NO", "1: NO"])
    ask = lambda q, p: (next(answers), "eye")
    shots = lambda table: [("front", b"jpeg")]
    for dt in (0, 300):                                       # not seen twice, five minutes apart
        assert fallen.recheck(now=now + dt, ask=ask, pictures=shots)["cleared"] == []
    fallen.recheck(now=now + 400, ask=ask, pictures=shots)   # seen: the clock starts again
    for dt in (450, 600):
        assert fallen.recheck(now=now + dt, ask=ask, pictures=shots)["cleared"] == []
    assert fallen.recheck(now=now + 450 + fallen.RECHECK_GAP_S, ask=ask, pictures=shots)["cleared"] == [item]


def test_a_rack_that_only_shifted_is_noted_but_not_listed(bench):
    """Operator, 2026-12-15: 「ラックがずれるのは載せない」."""
    shifted = fallen.add("Blue rack shifted and tilted during arm4 parking; tubes remain standing", "in front of arm4",
                         "left", "labowner")
    assert shifted["listed"] is False and fallen.items() == []
    log = [json.loads(line) for line in fallen.LOG.read_text().splitlines()]
    assert log[-1]["event"] == "noted"
    fell = fallen.add("blue tube rack knocked over, tubes on the table", "front of the left table", "left", "claude")
    assert [r["id"] for r in fallen.items()] == [fell["id"]]
    assert fallen.rack_only_shifted("Green microtube rack displaced (still upright)")
    assert not fallen.rack_only_shifted("cap of the 50 mL tube rolled behind the rack")


def test_a_tube_displaced_from_a_rack_is_still_listed(bench):
    """2026-12-15: the first version of the rule took "microtube displaced from the green rack" off the list."""
    assert not fallen.rack_only_shifted("Additional clear open-lid microtube displaced from green rack's arm-near end")
    assert fallen.add("cap knocked off, lying beside the rack", "left table", "left", "labowner")["id"]


def test_what_no_camera_can_see_is_never_cleared_by_the_eye(bench):
    """2026-12-15: the first rechecks cleared a tube "most likely on the floor ... (no camera shows it)"."""
    now = 1_000_000.0
    rec = fallen.add("capped 50 mL tube", "most likely on the floor beside arm1's base (no camera shows it)", "right",
                     "claude")
    listed = json.loads(fallen.OPEN.read_text()); listed[rec["id"]]["since_s"] = now - 86400
    fallen.OPEN.write_text(json.dumps(listed))
    asked = []
    ask = lambda q, p: (asked.append(q) or "1: NO", "eye")
    for dt in (0, 700, 1400):
        assert fallen.recheck(now=now + dt, ask=ask, pictures=lambda table: [("head", b"jpeg")])["cleared"] == []
    assert asked == [] and len(fallen.items()) == 1
    assert fallen.rack_only_shifted("Blue tube rack shifted and rotated", note="No tube has fallen out.")


def test_what_its_reporter_saw_in_the_pictures_is_cleared_only_by_a_person(bench):
    """2026-12-18: a pipette lying on the table was answered NO by the eye and cleared within the hour, twice."""
    now = 1_000_000.0
    rec = fallen.add("electronic pipette", "lying on the table beside the box", "right", "claude", source="image",
                     person_clears=True)
    listed = json.loads(fallen.OPEN.read_text()); listed[rec["id"]]["since_s"] = now - 86400
    fallen.OPEN.write_text(json.dumps(listed))
    asked = []
    ask = lambda q, p: (asked.append(q) or "1: NO", "eye")
    for dt in (0, 700, 1400):
        assert fallen.recheck(now=now + dt, ask=ask, pictures=lambda table: [("head", b"jpeg")])["cleared"] == []
    assert asked == [] and len(fallen.items()) == 1
    fallen.clear(rec["id"], by="labowner")
    assert fallen.items() == []
