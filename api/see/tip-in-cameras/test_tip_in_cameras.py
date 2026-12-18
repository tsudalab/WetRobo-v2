"""The fingers' end found in two synthetic cameras: a black finger drawn where a known 3-D point projects."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tip_in_cameras as tic  # noqa: E402

cv2 = pytest.importorskip("cv2")
W, H, F = 720, 960, 720.0


def camera(position, look_at):
    """T_robot_camera of a camera at `position` looking at `look_at` (x right, y down, z forward)."""
    z = np.asarray(look_at, float) - np.asarray(position, float)
    z /= np.linalg.norm(z)
    x = np.cross(z, [0.0, 0.0, 1.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    T = np.eye(4)
    T[:3, :3] = np.c_[x, y, z]
    T[:3, 3] = position
    return T


def frame(rgb):
    return types.SimpleNamespace(rgb=rgb, fx=F, fy=F, cx=W / 2, cy=H / 2, unix_s=0.0)


def table_with_cap(T, cap_m):
    image = np.full((H, W, 3), 225, np.uint8)
    u, v = tic.project(T, frame(image), cap_m)
    cv2.circle(image, (int(u), int(v)), 14, (30, 60, 200), -1)                       # a blue cap (RGB)
    return image


def with_finger(image, T, tip_m, axis, shadow=True):
    out = image.copy()
    a = tic.project(T, frame(out), np.asarray(tip_m) - np.asarray(axis) * 0.12)
    b = tic.project(T, frame(out), tip_m)
    if shadow:                                                                       # the hand's shadow: darker, not black
        cv2.line(out, (int(a[0]) + 25, int(a[1]) + 30), (int(b[0]) + 25, int(b[1]) + 30), (150, 150, 150), 20)
    cv2.line(out, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (20, 20, 20), 16)
    return out


@pytest.fixture
def bench(monkeypatch):
    T = {"left": camera([0.9, -0.5, 0.75], [0.25, 0.0, 0.15]), "right": camera([0.8, 0.6, 0.7], [0.25, 0.0, 0.15])}
    monkeypatch.setattr(tic, "transform", lambda name, arm_name: T[name])
    return T


def test_the_end_of_the_fingers_is_found_where_it_is_not_where_kinematics_says(bench):
    cap = np.array([0.25, 0.0, 0.11])
    true_tip, axis = np.array([0.262, 0.011, 0.135]), np.array([0.0, 0.0, -1.0])     # really 16 mm beside the cap, 25 mm up
    believed_tip = np.array([0.25, 0.0, 0.135])                                      # kinematics says: over the cap
    before = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    now = {name: frame(with_finger(before[name].rgb, T, true_tip, axis)) for name, T in bench.items()}
    arm = types.SimpleNamespace(name="arm9", profile={"frame": {"vertical_m": [0, 0, 1]}})
    seen = tic.tip_seen(arm, before, now, tip_m=believed_tip, axis=axis)
    assert seen["ok"], seen
    assert np.linalg.norm(np.array(seen["seen_m"]) - true_tip) < 0.004               # found where the finger really ends
    assert abs(seen["off_mm"] - 16.3) < 4.0
    assert all(row["from_expected_px"] > 5 for row in seen["cameras"].values())


def test_the_step_is_sideways_only_and_brings_the_seen_end_over_the_point(bench, monkeypatch):
    cap = np.array([0.25, 0.0, 0.11])
    true_tip, axis = np.array([0.262, 0.011, 0.14]), np.array([0.0, 0.0, -1.0])
    before = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    now = {name: frame(with_finger(before[name].rgb, T, true_tip, axis)) for name, T in bench.items()}
    arm = types.SimpleNamespace(name="arm9", profile={"frame": {"vertical_m": [0, 0, 1]}})
    monkeypatch.setattr(tic, "tip_of", lambda a: (np.array([0.25, 0.0, 0.14]), axis))
    step = tic.toward(arm, before, cap + [0, 0, 0.025], now=now)
    assert step["ok"] and abs(step["step_m"][2]) < 1e-9                              # height is left alone
    assert np.linalg.norm(np.array(step["step_m"][:2]) - [-0.012, -0.011]) < 0.004
    assert abs(step["sideways_mm"] - 16.3) < 4.0


def test_a_hand_seen_by_one_camera_only_gives_no_point(bench):
    cap, axis = np.array([0.25, 0.0, 0.11]), np.array([0.0, 0.0, -1.0])
    before = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    now = {"left": frame(with_finger(before["left"].rgb, bench["left"], [0.26, 0.0, 0.135], axis)), "right": before["right"]}
    arm = types.SimpleNamespace(name="arm9", profile={})
    seen = tic.tip_seen(arm, before, now, tip_m=[0.25, 0.0, 0.135], axis=axis)
    assert not seen["ok"] and "1 camera" in seen["why"] and "not_seen" in seen["cameras"]["right"]


def test_rays_that_do_not_meet_are_not_a_point(bench):
    cap, axis = np.array([0.25, 0.0, 0.11]), np.array([0.0, 0.0, -1.0])
    before = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    now = {"left": frame(with_finger(before["left"].rgb, bench["left"], [0.26, 0.0, 0.135], axis, shadow=False)),
           "right": frame(with_finger(before["right"].rgb, bench["right"], [0.25, 0.06, 0.175], axis, shadow=False))}   # another thing
    arm = types.SimpleNamespace(name="arm9", profile={})
    seen = tic.tip_seen(arm, before, now, tip_m=[0.25, 0.0, 0.135], axis=axis)
    assert not seen["ok"] and "apart" in seen["why"]


def test_the_picture_for_checking_is_written(bench, tmp_path):
    cap, axis = np.array([0.25, 0.0, 0.11]), np.array([0.0, 0.0, -1.0])
    before = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    now = {name: frame(with_finger(before[name].rgb, T, [0.26, 0.01, 0.135], axis)) for name, T in bench.items()}
    seen = tic.tip_seen(types.SimpleNamespace(name="arm9", profile={}), before, now, tip_m=[0.25, 0.0, 0.135], axis=axis)
    path = tic.draw(seen, now, tmp_path / "check.jpg")
    assert path and Path(path).stat().st_size > 5000


def test_a_thing_named_in_words_is_the_mask_nearest_the_rough_place_in_each_camera(bench, monkeypatch):
    """2026-12-07: a cap's centre picked by eye in one camera was on the rack beside it; the rays still met."""
    cap, other = np.array([0.25, 0.0, 0.11]), np.array([0.25, 0.12, 0.11])
    images = {name: table_with_cap(T, cap) for name, T in bench.items()}
    for name, T in bench.items():
        u, v = tic.project(T, frame(images[name]), other)
        cv2.circle(images[name], (int(u), int(v)), 14, (30, 60, 200), -1)          # a second blue cap 12 cm away
    frames = {name: frame(img) for name, img in images.items()}

    def segment_text(rgb, prompt, threshold=0.25):
        blue = (rgb[:, :, 2] > 150) & (rgb[:, :, 0] < 80)
        count, labels = cv2.connectedComponents(blue.astype(np.uint8))
        masks = [labels == k for k in range(1, count)]
        return {"masks": masks, "scores": [0.9] * len(masks)}

    import types as t
    monkeypatch.setitem(sys.modules, "hub.segment", t.SimpleNamespace(segment_text=segment_text))
    monkeypatch.setattr(tic, "_hub", lambda: None)
    import hub
    monkeypatch.setattr(hub, "segment", sys.modules["hub.segment"], raising=False)
    found = tic.point_of("arm9", "blue cap", near_m=cap + [0.02, -0.01, 0.0], frames=frames)
    assert found["ok"], found
    assert np.linalg.norm(np.array(found["point_m"]) - cap) < 0.004
    far = tic.point_of("arm9", "blue cap", near_m=cap + [0.0, 0.0, 0.3], frames=frames, within_m=0.03)
    assert not far["ok"] and "near the place given" in far["why"]


def test_two_look_alikes_side_by_side_are_told_apart_by_where_their_rays_meet(bench, monkeypatch):
    """2026-12-08: a 50 mL and a 15 mL tube's blue caps side by side in one rack; from a rough place between them
    the front camera's nearest mask was one cap and the side camera's the other (rays 10 mm apart, not ok)."""
    a, b = np.array([0.25, 0.0, 0.11]), np.array([0.285, 0.035, 0.11])
    images = {}
    for name, T in bench.items():
        img = np.full((H, W, 3), 225, np.uint8)
        for cap in (a, b):                                                  # two small caps, apart in both pictures
            u, v = tic.project(T, frame(img), cap)
            cv2.circle(img, (int(u), int(v)), 5, (30, 60, 200), -1)
        images[name] = img
    frames = {name: frame(img) for name, img in images.items()}

    def nearest_is(name, near):
        pa, pb, pn = (np.array(tic.project(bench[name], frames[name], q)) for q in (a, b, near))
        return "a" if np.linalg.norm(pa - pn) < np.linalg.norm(pb - pn) else "b"

    split = None
    for dx in np.linspace(-0.04, 0.04, 17):
        for dz in np.linspace(-0.04, 0.04, 17):
            near = (a + b) / 2 + [dx, 0.0, dz]
            if len({nearest_is(name, near) for name in bench}) == 2:
                split = near
                break
        if split is not None:
            break
    assert split is not None, "no rough place where the two cameras' nearest masks differ"

    def segment_text(rgb, prompt, threshold=0.25):
        blue = (rgb[:, :, 2] > 150) & (rgb[:, :, 0] < 80)
        count, labels = cv2.connectedComponents(blue.astype(np.uint8))
        masks = [labels == k for k in range(1, count)]
        return {"masks": masks, "scores": [0.9] * len(masks)}

    import types as t
    monkeypatch.setitem(sys.modules, "hub.segment", t.SimpleNamespace(segment_text=segment_text))
    monkeypatch.setattr(tic, "_hub", lambda: None)
    import hub
    monkeypatch.setattr(hub, "segment", sys.modules["hub.segment"], raising=False)
    assert all(len(segment_text(frames[name].rgb, "blue cap")["masks"]) == 2 for name in bench)   # two masks apart
    found = tic.point_of("arm9", "blue cap", near_m=split, frames=frames)
    assert found["ok"] and found.get("paired"), found
    assert min(np.linalg.norm(np.array(found["point_m"]) - c) for c in (a, b)) < 0.004


def test_a_place_hidden_by_the_hand_in_one_picture_and_not_the_other_is_clear_in_the_merged_one(bench):
    tip, axis = np.array([0.25, 0.0, 0.135]), np.array([0.0, 0.0, -1.0])
    over = (tip.tolist(), axis.tolist())                                        # a hand right there
    away = ([0.05, 0.3, 0.30], axis.tolist())                                   # a hand far off
    frames = lambda hand: {name: frame(np.zeros((H, W, 3), np.uint8)) for name in bench}  # noqa: E731
    covered, clear = frames(over), frames(away)
    for name in bench:
        covered[name].hand, clear[name].hand = over, away
    assert all(tic.in_the_way(covered, "arm9", tip, axis).values())
    assert not any(tic.in_the_way(clear, "arm9", tip, axis).values())
    merged = tic.background(covered, clear)
    assert not any(tic.in_the_way(merged, "arm9", tip, axis).values())
    assert all(tic.in_the_way(tic.background(covered, covered), "arm9", tip, axis).values())


def test_picks_on_a_0_to_1000_scale_meet_in_the_point_they_were_taken_from(bench, monkeypatch):
    """Qwen3.8 answers points on a 0-1000 scale whatever it is asked (2026-12-07)."""
    cap = np.array([0.25, 0.0, 0.11])
    frames = {name: frame(np.zeros((H, W, 3), np.uint8)) for name in bench}
    picks = {}
    for name, T in bench.items():
        u, v = tic.project(T, frames[name], cap)
        picks[name] = (u / W * 1000, v / H * 1000)
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    found = tic.point_from_picks("arm9", picks, frames=frames)
    assert found["ok"] and np.linalg.norm(np.array(found["point_m"]) - cap) < 0.002
    off = dict(picks); off["right"] = (picks["right"][0] + 60, picks["right"][1])
    assert not tic.point_from_picks("arm9", off, frames=frames)["ok"]


def test_a_pick_on_the_upright_picture_is_turned_back_to_the_cameras_own_pixels(monkeypatch):
    f = frame(np.zeros((960, 720, 3), np.uint8))                 # a camera 720 wide and 960 high, shown turned 90 deg
    monkeypatch.setattr(tic, "_rotation", lambda camera: 90)
    x, y = tic.to_sensor("cam", f, 250, 500, on="upright")       # the upright picture is 960 wide, 720 high
    assert (round(x), round(y)) == (360, 959 - 240)
    assert tic.to_sensor("cam", f, 250, 500, on="look") == (180.0, 480.0)


def test_to_upright_is_the_inverse_of_to_sensor(monkeypatch):
    f = frame(np.zeros((960, 720, 3), np.uint8))
    for rot in (0, 90, 180, 270):
        monkeypatch.setattr(tic, "_rotation", lambda camera, rot=rot: rot)
        x, y = tic.to_upright("cam", f, 200.0, 700.0)
        assert np.allclose(tic.to_sensor("cam", f, x, y, on="upright"), (200.0, 700.0), atol=1.5)


def test_a_pick_in_one_camera_meets_the_plane_at_the_things_height(bench, monkeypatch):
    import types as tt
    point = np.array([0.25, 0.05, 0.017])                         # a lying cap's centre, 17 mm above a table at z = 0
    f = frame(np.zeros((H, W, 3), np.uint8))
    u, v = tic.project(bench["left"], f, point)
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    import hub.calibrate_tip as ct, hub.motion as hm
    class Flat:
        def __init__(self, arm): pass
        def robot(self, f_, l_, h_): return np.array([f_, l_, h_])
        def table(self, p): return np.asarray(p, float)
    monkeypatch.setattr(ct, "TableFrame", Flat)
    monkeypatch.setattr(hm, "Arm", lambda name: tt.SimpleNamespace(name=name))
    got = tic.point_on_table("arm9", "left", (u / W * 1000, v / H * 1000), 0.017, frame=f, on="look")
    assert got["ok"] and np.linalg.norm(np.array(got["point_m"]) - point) < 0.001 and got["grazing_deg"] > 20
    assert got["read_as"].endswith(f"= pixel ({u:.0f}, {v:.0f}) of the {W}x{H} look picture")


def test_the_long_axis_of_a_lying_tubes_mask_ends_at_its_ends():
    import cv2
    mask = np.zeros((300, 400), np.uint8)
    cv2.line(mask, (80, 220), (300, 90), 1, 34)                    # a tube 34 px wide from (80, 220) to (300, 90)
    got = tic.long_axis(mask.astype(bool))
    a, b = sorted(got["ends_px"])
    assert np.linalg.norm(np.array(a) - (80, 220)) < 20 and np.linalg.norm(np.array(b) - (300, 90)) < 20
    assert got["elongation"] > 4
    disc = np.zeros((300, 400), np.uint8)
    cv2.circle(disc, (200, 150), 40, 1, -1)
    assert tic.long_axis(disc.astype(bool))["elongation"] < 1.2    # a cap seen end-on has no long axis


def test_a_pick_made_on_a_blown_up_cut_out_is_the_same_point_as_on_the_whole_picture(bench, monkeypatch):
    """The second look is taken on a square cut out of the picture; the way back is arithmetic, done here."""
    cap = np.array([0.25, 0.0, 0.11])
    frames = {name: frame(np.zeros((H, W, 3), np.uint8)) for name in bench}
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    picks, cuts = {}, {}
    for name, T in bench.items():
        u, v = tic.project(T, frames[name], cap)
        side = 320
        x0, y0 = min(max(u - side / 2, 0), W - side), min(max(v - side / 2, 0), H - side)
        cuts[name] = [int(x0), int(y0), side]                      # what look(around=...) reports
        picks[name] = ((u - int(x0)) / side * 1000, (v - int(y0)) / side * 1000)   # the pick on the cut-out
    found = tic.point_from_picks("arm9", picks, frames=frames, cuts=cuts)
    assert found["ok"] and np.linalg.norm(np.array(found["point_m"]) - cap) < 0.002
    whole = {c: tic.from_cut(c, frames[c], picks[c], cuts[c], on="look") for c in picks}
    assert tic.point_from_picks("arm9", whole, frames=frames)["ok"]


def test_a_cut_out_pick_on_an_upright_picture_knows_the_picture_is_turned(monkeypatch):
    f = frame(np.zeros((960, 720, 3), np.uint8))                   # upright: 960 wide, 720 high
    monkeypatch.setattr(tic, "_rotation", lambda camera: 90)
    x, y = tic.from_cut("cam", f, (500, 500), [160, 120, 320])     # the cut-out's middle is pixel (320, 280)
    assert (round(x), round(y)) == (round(320 / 960 * 1000), round(280 / 720 * 1000))


# ---- by eye ----------------------------------------------------------------------------------------------------------
def _blue_eye(off_px=(0, 0)):
    """A stand-in for the model: it finds the blue cap in whatever picture it is shown (the whole upright picture or
    the blown-up cut-out) and answers on that picture's 0-1000 scale, as the model is asked to."""
    import io
    from PIL import Image

    def ask(conf, jpeg, question):
        rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)
        ys, xs = np.nonzero((rgb[..., 2] > 150) & (rgb[..., 0] < 90))
        h, w = rgb.shape[:2]
        dx, dy = off_px if "close-up" not in question else (0, 0)
        return {"pick": ((xs.mean() + dx) / w * 1000, (ys.mean() + dy) / h * 1000), "said": "", "s": 0.1}
    return ask


def _eye_bench(bench, monkeypatch, rotations=None):
    cap = np.array([0.25, 0.0, 0.11])
    frames = {name: frame(table_with_cap(T, cap)) for name, T in bench.items()}
    monkeypatch.setattr(tic, "_rotation", lambda camera: (rotations or {}).get(camera, 0))
    monkeypatch.setattr(tic, "eye_model", lambda name=None: {"model": name or "eye", "base_url": f"http://{name or 'eye'}",
                                                              "label": name or "eye"})
    return cap, frames


def test_the_eye_places_a_thing_from_two_looks_in_each_camera_one_of_them_turned(bench, monkeypatch, tmp_path):
    cap, frames = _eye_bench(bench, monkeypatch, rotations={"left": 90})
    asked = []
    blue = _blue_eye(off_px=(12, -9))                                    # the first look is 15 px off, the second true

    def ask(conf, jpeg, question):
        asked.append(question)
        return blue(conf, jpeg, question)
    monkeypatch.setattr(tic, "ask_point", ask)
    got = tic.point_by_eye("arm9", "the blue cap", frames=frames, save_to=tmp_path, near_m=cap + [0.01, 0, 0])
    assert got["ok"] and got["by"] == "eye" and np.linalg.norm(np.array(got["point_m"]) - cap) < 0.002, got
    assert got["second_look_moved_mm"] > 3                                # the closer look is what put it right
    assert abs(got["from_given_mm"] - 10) < 2.5
    assert set(got["cameras"]) == {"left", "right"} and all(r["cut"][2] == 320 for r in got["cameras"].values())
    assert len(asked) == 4 and all("the centre of the blue cap?" in q for q in asked)   # the same words, every look
    assert Path(got["picture"]).is_file() and (tmp_path / "eye.json").is_file()


def test_a_second_model_gives_its_own_point_and_how_far_the_two_are_apart(bench, monkeypatch, tmp_path):
    cap, frames = _eye_bench(bench, monkeypatch)
    true, off = _blue_eye(), _blue_eye(off_px=(60, 0))

    def ask(conf, jpeg, question):                                       # the second model sees the cap 60 px over at
        return (off if conf["model"] == "other" else true)(conf, jpeg, question)   # first, and the cut-out still holds it
    monkeypatch.setattr(tic, "ask_point", ask)
    got = tic.point_by_eye("arm9", "the blue cap", frames=frames, save_to=tmp_path, also="other")
    assert got["ok"] and got["second_opinion"]["model"] == "other" and got["second_opinion"]["apart_mm"] < 3
    same = tic.point_by_eye("arm9", "the blue cap", frames=frames, save_to=tmp_path, also=None)
    assert "second_opinion" not in same


def test_an_answer_without_a_point_says_which_camera_gave_it(bench, monkeypatch, tmp_path):
    import io
    from PIL import Image
    cap, frames = _eye_bench(bench, monkeypatch, rotations={"left": 90})   # left's upright picture is the wide one
    blue = _blue_eye()

    def ask(conf, jpeg, question):
        w, h = Image.open(io.BytesIO(jpeg)).size
        return {"pick": None, "said": "I cannot see it", "s": 0.1} if w > h else blue(conf, jpeg, question)
    monkeypatch.setattr(tic, "ask_point", ask)
    got = tic.point_by_eye("arm9", "the blue cap", frames=frames, save_to=tmp_path)
    assert not got["ok"] and "left: no point on the 0-1000 scale in the answer: 'I cannot see it'" in got["why"]
    assert got["cameras"]["right"]["pick"]                                 # the other camera's pick is still given


def test_the_model_is_asked_without_thinking_and_shown_the_picture(monkeypatch):
    import hub.localagent as la
    sent = {}

    def post(conf, body, timeout_s):
        sent.update(body)
        return {"choices": [{"message": {"content": 'The cap: {"x": 512, "y": 300}'}}]}
    monkeypatch.setattr(la, "_post", post)
    conf = {"model": "m", "base_url": "http://x/v1", "request": {"reasoning_effort": "medium"},
            "plain_request": {"chat_template_kwargs": {"enable_thinking": False}}}
    got = tic.ask_point(conf, b"\xff\xd8jpeg", "Where is it?")
    assert got["pick"] == (512.0, 300.0)
    assert sent["chat_template_kwargs"] == {"enable_thinking": False} and "reasoning_effort" not in sent
    assert sent["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_find_point_takes_sams_point_when_sam_has_one_and_the_eye_when_not(bench, monkeypatch, tmp_path):
    cap, frames = _eye_bench(bench, monkeypatch)
    monkeypatch.setattr(tic, "ask_point", _blue_eye())
    monkeypatch.setattr(tic, "point_of", lambda *a, **k: {"ok": True, "point_m": cap.tolist(), "ray_gap_mm": 1.0})
    assert tic.find_point("arm9", "the blue cap", near_m=cap, frames=frames, save_to=tmp_path)["by"] == "sam"
    monkeypatch.setattr(tic, "point_of", lambda *a, **k: {"ok": False, "why": "'blue cap' was found in 0 camera(s)"})
    got = tic.find_point("arm9", "the blue cap", near_m=cap, frames=frames, save_to=tmp_path)
    assert got["by"] == "eye" and got["ok"] and "0 camera(s)" in got["sam"]
    assert tic.find_point("arm9", "the blue cap", frames=frames, save_to=tmp_path)["sam"].startswith("no rough place")


def test_the_cameras_for_an_arm_are_found_by_their_names_not_their_device_ids(monkeypatch):
    """2026-12-09: cameras_for() asked about device ids ("00008101-...") and found no camera for any arm."""
    import hub.registry as registry
    import hub.vision as vision
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "00008101-0011": {"name": "head"}, "00008101-0015": {"name": "phone5"}, "rs-9384": {"name": "realsense"}}})
    monkeypatch.setattr(vision, "calibrated_arms", lambda name: {"arm2": "x"} if name in ("head", "phone5") else {})
    monkeypatch.setattr(vision, "snapshot", lambda name: object())
    assert tic.cameras_for("arm2") == ["head", "phone5"] and tic.cameras_for("arm4") == []


def test_the_eye_with_fewer_than_two_cameras_says_so(monkeypatch):
    monkeypatch.setattr(tic, "eye_model", lambda name=None: {"model": "eye", "base_url": "http://eye"})
    got = tic.point_by_eye("arm9", "the blue cap", frames={"left": frame(np.zeros((H, W, 3), np.uint8))})
    assert not got["ok"] and "two cameras" in got["why"]


def _tube_bench(bench, monkeypatch, cap, tip):
    """A lying tube's two ends as two blobs: its blue cap and a red far end."""
    def picture(T):
        image = np.full((H, W, 3), 225, np.uint8)
        for point, colour in ((cap, (30, 60, 200)), (tip, (200, 40, 40))):
            u, v = tic.project(T, frame(image), point)
            cv2.circle(image, (int(u), int(v)), 12, colour, -1)
        return image
    frames = {name: frame(picture(T)) for name, T in bench.items()}
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    monkeypatch.setattr(tic, "eye_model", lambda name=None: {"model": "eye", "base_url": "http://eye", "label": "eye"})
    import io
    from PIL import Image

    def ask(conf, jpeg, question):                     # the cap when asked for the cap, the red end otherwise
        rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)
        blue = (rgb[..., 2] > 150) & (rgb[..., 0] < 90)
        red = (rgb[..., 0] > 150) & (rgb[..., 2] < 90)
        ys, xs = np.nonzero(blue if "blue screw cap of" in question else red)
        if not len(xs):
            return {"pick": None, "said": "I do not see it", "s": 0.1}
        h, w = rgb.shape[:2]
        return {"pick": (xs.mean() / w * 1000, ys.mean() / h * 1000), "said": "", "s": 0.1}
    monkeypatch.setattr(tic, "ask_point", ask)
    import hub.calibrate_tip as ct, hub.motion as hm
    class Flat:                                         # the arm's frame is the table's here, the table at z = 0
        def __init__(self, arm): pass
        def robot(self, f_, l_, h_): return np.array([f_, l_, h_])
        def table(self, p): return np.asarray(p, float)
    monkeypatch.setattr(ct, "TableFrame", Flat)
    monkeypatch.setattr(hm, "Arm", lambda name: types.SimpleNamespace(name=name))
    return frames


def test_the_two_ends_of_a_lying_tube_by_eye_give_a_mark_its_middle_ends_and_length(bench, monkeypatch, tmp_path):
    cap, tip = np.array([0.22, -0.05, 0.022]), np.array([0.28, 0.035, 0.03])
    frames = _tube_bench(bench, monkeypatch, cap, tip)
    got = tic.ends_by_eye("arm9", ["the blue screw cap of the tube", "the far end of the tube"], frames=frames,
                          height_m=0.014, save_to=tmp_path)
    assert got["ok"], got
    assert np.linalg.norm(np.array(got["ends_m"][0]) - cap) < 0.002 and np.linalg.norm(np.array(got["ends_m"][1]) - tip) < 0.002
    assert abs(got["length_m"] - np.linalg.norm(tip - cap)) < 0.003
    middle = (cap + tip) / 2
    assert np.allclose(got["point_m"][:2], middle[:2], atol=0.002) and abs(got["point_m"][2] - 0.014) < 1e-6   # put at the body's height
    assert got["table_m"][2] == 0.014 and abs(got["radius_m"] - np.hypot(*middle[:2])) < 0.002
    assert got["mark"] == {"point_m": got["point_m"], "ends_m": got["ends_m"]}                 # marks()' shape, for the body grasp
    assert (tmp_path / "ends.json").is_file() and all(Path(p).is_file() for p in got["pictures"])


def test_an_end_the_eye_cannot_place_says_which_end(bench, monkeypatch, tmp_path):
    cap = np.array([0.22, -0.05, 0.022])
    frames = _tube_bench(bench, monkeypatch, cap, np.array([5.0, 5.0, 5.0]))   # the far end is out of both pictures
    got = tic.ends_by_eye("arm9", ["the blue screw cap of the tube", "the far end of the tube"], frames=frames,
                          save_to=tmp_path)
    assert not got["ok"] and got["why"].startswith("end 1 ('the far end of the tube'):") and "I do not see it" in got["why"]
    assert got["each"][0]["ok"]                                                 # the end it did place is still given


def test_with_one_camera_the_ends_meet_the_table_plane(bench, monkeypatch, tmp_path):
    cap, tip = np.array([0.22, -0.05, 0.014]), np.array([0.28, 0.035, 0.014])
    frames = _tube_bench(bench, monkeypatch, cap, tip)
    got = tic.ends_by_eye("arm9", ["the blue screw cap of the tube", "the far end of the tube"],
                          frames={"right": frames["right"]}, height_m=0.014, save_to=tmp_path)
    assert got["ok"] and got["ray_gap_mm"] is None and got["grazing_deg"] > 20, got
    assert np.linalg.norm(np.array(got["ends_m"][0]) - cap) < 0.002 and np.linalg.norm(np.array(got["ends_m"][1]) - tip) < 0.002
    with pytest.raises(ValueError):
        tic.ends_by_eye("arm9", ["a", "b"], frames={"right": frames["right"]}, save_to=tmp_path)   # no plane to meet


def test_a_thing_among_look_alikes_is_found_in_one_camera_on_its_known_plane(bench, monkeypatch, tmp_path):
    """2026-12-10: an empty hole among identical holes, by eye in two cameras, agreed 3 times in 96."""
    cap, tip = np.array([0.22, -0.05, 0.03]), np.array([0.30, 0.04, 0.014])
    frames = _tube_bench(bench, monkeypatch, cap, tip)
    got = tic.point_on_plane_by_eye("arm9", "the blue screw cap of the tube", "right", 0.03,
                                    frame=frames["right"], save_to=tmp_path)
    assert got["ok"] and np.linalg.norm(np.array(got["point_m"]) - cap) < 0.002, got
    assert got["table_m"] == [round(float(v), 3) for v in got["point_m"]] and got["grazing_deg"] > 20


def test_a_point_from_a_camera_whose_calibration_was_withdrawn_says_so(bench, monkeypatch, tmp_path):
    """2026-12-10: side.arm3 was withdrawn at 12:06 and the eye kept measuring with it, 45-61 mm off, unsaid."""
    import json
    from hub import vision
    cap, tip = np.array([0.22, -0.05, 0.03]), np.array([0.30, 0.04, 0.014])
    frames = _tube_bench(bench, monkeypatch, cap, tip)
    records = {"right": {"accepted": False, "reason": "withdrawn by the watcher"}, "left": {"accepted": True}}
    for name, record in records.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(record))
    monkeypatch.setattr(vision, "calibration_path", lambda camera, arm=None: tmp_path / f"{camera}.json")
    got = tic.point_on_plane_by_eye("arm9", "the blue screw cap of the tube", "right", 0.03, frame=frames["right"],
                                    save_to=tmp_path / "one")
    assert got["ok"] and "watcher" in got["calibration_withdrawn"]["right"], got
    assert tic.withdrawn(["left", "nowhere"], "arm9") == {}


def test_a_rack_s_holes_come_from_its_four_corner_holes_in_one_camera(bench, monkeypatch, tmp_path):
    """Holes all look alike; corner holes do not, and one picture's top-left is one hole."""
    import io
    from PIL import Image
    pitch, rows, cols, top = 0.013, 5, 16, 0.03
    origin, along, across = np.array([0.18, -0.12, top]), np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    truth = {(i, j): origin + along * j * pitch + across * i * pitch for i in range(rows) for j in range(cols)}
    T = bench["right"]
    image = np.full((H, W, 3), 225, np.uint8)
    for (i, j), point in truth.items():
        if i in (0, rows - 1) and j in (0, cols - 1):
            u, v = tic.project(T, frame(image), point)
            cv2.circle(image, (int(u), int(v)), 4, (20, 20, 20), -1)
    monkeypatch.setattr(tic, "_rotation", lambda camera: 0)
    monkeypatch.setattr(tic, "eye_model", lambda name=None: {"model": "eye", "base_url": "http://eye", "label": "eye"})

    def ask(conf, jpeg, question):                    # a perfect eye: the dark blob at the named place
        rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)
        n, _, _, centres = cv2.connectedComponentsWithStats((rgb.sum(axis=2) < 200).astype(np.uint8))
        blobs = sorted(centres[1:].tolist(), key=lambda c: c[1])    # the two higher ones are the top pair
        h, w = rgb.shape[:2]
        name = next(k for k in tic.CORNERS if f"the {k} corner" in question)
        pair = sorted(blobs[:2] if name.startswith("top") else blobs[-2:])
        x, y = pair[0] if name.endswith("left") else pair[-1]
        return {"pick": (x / w * 1000, y / h * 1000), "said": "", "s": 0.1}
    monkeypatch.setattr(tic, "ask_point", ask)
    import hub.calibrate_tip as ct, hub.motion as hm
    class Flat:
        def __init__(self, arm): pass
        def robot(self, f_, l_, h_): return np.array([f_, l_, h_])
        def table(self, p): return np.asarray(p, float)
    monkeypatch.setattr(ct, "TableFrame", Flat)
    monkeypatch.setattr(hm, "Arm", lambda name: types.SimpleNamespace(name=name))
    got = tic.rack_holes("arm9", "the yellow rack", rows, cols, "right", top, frame=frame(image), save_to=tmp_path)
    assert got["ok"] and len(got["holes"]) == rows * cols and "pitch_check" not in got, got.get("pitch_mm")
    assert abs(got["pitch_mm"]["along"] - 13) < 1 and abs(got["pitch_mm"]["across"] - 13) < 1
    found = {tuple(np.round(h[2], 3)) for h in got["holes"]}
    worst = max(min(np.linalg.norm(np.array(f) - p) for f in found) for p in truth.values())
    assert worst < 0.003, worst                          # every true hole has a grid hole within 3 mm
    tube_top = truth[(2, 5)] + np.array([0.001, -0.001, 0.02])
    near = tic.nearest_hole(got["holes"], tube_top)
    assert near["off_mm"] < 4
    assert np.linalg.norm(np.array(near["point_m"]) - truth[(2, 5)]) < 0.003
    wrong = tic.rack_holes("arm9", "the yellow rack", rows, 8, "right", top, frame=frame(image), save_to=tmp_path / "b")
    assert "pitch_check" in wrong                        # counted half the holes along: the pitches disagree


def test_the_step_by_eye_puts_the_fingertips_the_eye_sees_over_the_point_whatever_the_arm_says(bench, monkeypatch,
                                                                                               tmp_path):
    """The fingertips stand where the eye sees them (the blue blob here), not where kinematics puts them."""
    tips, frames = _eye_bench(bench, monkeypatch)
    monkeypatch.setattr(tic, "ask_point", _blue_eye())
    monkeypatch.setattr(tic, "scene", lambda cameras, *a, **k: {c: frames[c] for c in cameras})
    arm = types.SimpleNamespace(name="arm9", profile={"frame": {"vertical_m": [0.0, 0.0, 1.0]}})
    monkeypatch.setattr(tic, "tip_of", lambda a: (tips + np.array([0.006, 0.0, 0.0]), np.array([0.0, 0.0, -1.0])))
    target = tips + np.array([-0.003, 0.004, -0.03])                    # 5 mm across, 3 cm below
    got = tic.toward_by_eye(arm, target, cameras=["left", "right"], save_to=tmp_path)
    assert got["ok"], got
    assert np.allclose(got["step_m"], [-0.003, 0.004, 0.0], atol=0.0015)   # across only, from what the eye saw
    assert abs(got["sideways_mm"] - 5) < 1.5 and abs(got["above_mm"] - 30) < 2
    assert abs(got["seen_minus_kinematics_mm"] - 6) < 1.5


def test_the_step_by_eye_takes_the_middle_of_several_looks(monkeypatch, tmp_path):
    """Three answers for the same fingertips, one of them 9 mm off and one not placed: the middle one counts."""
    tips = np.array([0.30, 0.10, 0.60])
    answers = iter([{"ok": True, "point_m": (tips + [0.009, 0.0, 0.0]).tolist(), "ray_gap_mm": 1.0},
                    {"ok": False, "why": "the rays pass 40 mm apart"},
                    {"ok": True, "point_m": (tips + [0.001, 0.0, 0.0]).tolist(), "ray_gap_mm": 0.5},
                    {"ok": True, "point_m": (tips + [0.0, 0.001, 0.0]).tolist(), "ray_gap_mm": 0.7}])
    asked = []

    def eye(arm_name, thing, cameras=None, model=None, also=None, save_to=None):
        asked.append(save_to)
        return next(answers)

    monkeypatch.setattr(tic, "point_by_eye", eye)
    monkeypatch.setattr(tic, "tip_of", lambda a: (tips, np.array([0.0, 0.0, -1.0])))
    arm = types.SimpleNamespace(name="arm9", profile={"frame": {"vertical_m": [0.0, 0.0, 1.0]}})
    got = tic.toward_by_eye(arm, tips + [0.0, 0.0, -0.03], cameras=["left", "right"], save_to=tmp_path, looks=4)
    assert got["ok"] and len(got["looks"]) == 4 and not got["looks"][1]["ok"]
    assert np.allclose(got["seen_m"], tips + [0.001, 0.0, 0.0], atol=1e-6)       # per-axis middle of the three placed
    assert got["sideways_mm"] < 1.5 and abs(got["spread_mm"] - 8.0) < 0.2
    assert len(set(asked)) == 4                                                   # each look keeps its own pictures


def test_one_camera_on_the_fingertips_plane_gives_an_aim_without_the_last_moves_miss(monkeypatch):
    """2026-12-11 23:35-23:53: two cameras placed arm3's fingertips at 2 of 5 places over the green rack, the side camera
    alone at 5 of 5, its offset from the arm's numbers steady within 2.7 mm. aim_m = point - offset: the arm's landing
    error (where it stood when looked at) is not in it."""
    up = np.array([0.0, 0.7071, 0.7071])
    kin = np.array([0.22, 0.02, 0.63])                       # where the arm's numbers put the fingertips
    seen_offset = np.array([-0.0007, 0.0026, -0.0026])       # the camera sees them here, sideways of kin
    heights = []

    def on_plane(arm_name, thing, camera, height_m, model=None, save_to=None):
        heights.append(height_m)
        return {"ok": True, "point_m": (kin + seen_offset).tolist(), "picture": "p.jpg"}

    monkeypatch.setattr(tic, "point_on_plane_by_eye", on_plane)
    monkeypatch.setattr(tic, "tip_of", lambda arm: (kin, -up))
    monkeypatch.setattr(tic, "_eye_folder", lambda save_to: Path("/tmp"))
    arm = types.SimpleNamespace(name="arm3", profile={"frame": {"vertical_m": up.tolist(), "table_up_m": 0.3915}})
    tube_top = np.array([0.225, 0.015, 0.62])                # placed by the same camera
    got = tic.toward_on_plane_by_eye(arm, tube_top, "side")
    assert got["ok"] and len(heights) == 3 and abs(heights[0] - (kin @ up / np.linalg.norm(up) - 0.3915)) < 1e-3
    assert np.allclose(got["aim_m"], tube_top - seen_offset, atol=2e-5)       # seen over the tube once sent there
    assert abs(got["offset_mm"] - 3.7) < 0.1 and got["spread_mm"] == 0.0
    monkeypatch.setattr(tic, "point_on_plane_by_eye", lambda *a, **k: {"ok": False, "why": "no answer"})
    assert not tic.toward_on_plane_by_eye(arm, tube_top, "side", looks=1)["ok"]
