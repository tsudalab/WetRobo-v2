"""hub.taskvideo turns a job (recordings + the agent's record) into a chaptered 1920x1080 video (2026-12-02)."""
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import taskvideo  # noqa: E402

T0 = 1796191700.0


def write_clip(path: Path, n: int, t0: float, dt: float, colour) -> list[float]:
    """n frames of a square moving across a coloured background, encoded with the renderer's own ffmpeg."""
    w, h = 320, 240
    proc = subprocess.Popen([taskvideo.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{1 / dt:g}", "-i", "-", "-c:v", "libx264",
                             "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p", str(path)],
                            stdin=subprocess.PIPE)
    for i in range(n):
        img = np.full((h, w, 3), colour, np.uint8)
        x = 10 + i * (w - 60) // n
        cv2.rectangle(img, (x, 90), (x + 40, 130), (255, 255, 255), -1)
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    assert proc.wait() == 0
    return [round(t0 + i * dt, 3) for i in range(n)]


def test_frame_times_formats(tmp_path):
    (tmp_path / "a.frames.json").write_text(json.dumps([1.0, 2.0]))
    (tmp_path / "b.frames.json").write_text(json.dumps({"unix_s": [3.0, 4.5]}))
    (tmp_path / "c.frames.jsonl").write_text('{"unix_s": 5.0}\n{"unix_s": 6.25}\n')
    assert taskvideo.frame_times(tmp_path / "a.frames.json") == [1.0, 2.0]
    assert taskvideo.frame_times(tmp_path / "b.frames.json") == [3.0, 4.5]
    assert taskvideo.frame_times(tmp_path / "c.frames.jsonl") == [5.0, 6.25]


def test_only_moving_keeps_moves_and_events():
    job = taskvideo.normalize({"start": 0, "end": 1000, "cameras": ["front"], "sources": {"front": []},
                               "moving": [[100, 110]], "events": [{"t": 500, "kind": "success", "text": "done"}],
                               "speed": 5, "only_moving": True})
    spans = taskvideo.keep_spans(job)
    assert len(spans) == 3 and spans[0] == (0, taskvideo.CHAPTER_S * 5)      # the chapter's first seconds, then:
    assert spans[1][0] < 100 < 110 < spans[1][1] < 500
    assert spans[2][0] < 500 < spans[2][1] < 600


def test_every_chapter_is_seen_in_order_also_one_in_which_the_arm_stood_still():
    """Operator, 2026-12-08: a fail video went from step 1 straight to step 6. The run had looked for a tube for
    six minutes without moving the arm, then folded it; only_moving cut chapters 2-5 away, slides and all."""
    job = taskvideo.normalize({"start": 0, "end": 580, "cameras": ["front"], "sources": {"front": []},
                               "moving": [[-3, 0], [401, 456]], "speed": 5, "only_moving": True,
                               "chapters": [{"start": t, "title": f"c{k}"} for k, t in enumerate((0, 78, 141, 235, 345, 396))]})
    spans = taskvideo.keep_spans(job)
    r = taskvideo.Renderer(job)
    seen = []
    for a, b in spans:
        for k in (r.chapter_at(a), r.chapter_at(b - 0.01)):
            if k not in seen:
                seen.append(k)
    assert seen == [0, 1, 2, 3, 4, 5]
    assert all(b - a >= taskvideo.CHAPTER_S * 5 - 1e-6 for a, b in spans)
    # and should a chapter have nothing kept (no camera recorded in it), its slide still plays, in order
    assert r.slides_due(-1, 0) == [0] and r.slides_due(0, 5) == [1, 2, 3, 4, 5] and r.slides_due(2, 3) == [3]
    assert r.slides_due(5, 5) == [] and r.slides_due(3, 5) == [4, 5]      # at the end: the ones not played yet


def test_a_cross_holds_the_video_and_a_check_plays_on():
    """Operator, 2026-12-06: while the cross window is up the video must not go on."""
    job = taskvideo.normalize({"start": 0, "end": 100, "cameras": ["front"], "sources": {"front": []},
                               "events": [{"t": 20, "kind": "success", "text": "Found it"},
                                          {"t": 50, "kind": "collision", "text": "The finger met the other gripper"}],
                               "speed": 5, "fps": 4})
    r = taskvideo.Renderer(job)
    step, hold = 5 / 4, round(taskvideo.event_seconds("The finger met the other gripper") * 4)
    assert r.n_frames() == int(100 / step) + hold                 # the run's frames, plus the still of the cross
    assert [e["t"] for e in r.crosses(48.75, 50.0)] == [50]       # shown once, at the frame that reaches it
    assert r.crosses(50.0, 51.25) == [] and r.crosses(18, 21) == []          # and a check is no hold
    cross = job["events"].items[1]
    middle = lambda picture: picture[460:620, 820:1100]           # noqa: E731 - where a stamp is drawn
    assert not np.array_equal(middle(r.frame(50.0)), middle(r.frame(50.0, hold=cross)))   # the stamp is on the still
    assert np.array_equal(middle(r.frame(51.0)), middle(r.frame(58.0)))    # and not on the video that runs on after it
    assert not np.array_equal(middle(r.frame(21.0)), middle(r.frame(58.0)))   # a check is on the running video, as before
    # only_moving: a cross keeps its own moment, not the stretch that used to run under it
    cut = taskvideo.normalize({"start": 0, "end": 1000, "cameras": ["front"], "sources": {"front": []},
                               "moving": [[100, 110]], "events": [{"t": 500, "kind": "collision", "text": "x " * 30}],
                               "speed": 5, "only_moving": True})
    spans = taskvideo.keep_spans(cut)
    assert spans[-1][0] < 500 < spans[-1][1] <= 500 + taskvideo.AROUND_S + 1e-6


def test_renders_a_preview(tmp_path):
    front = write_clip(tmp_path / "rec-front.mp4", 40, T0, 0.25, (60, 90, 40))
    side = write_clip(tmp_path / "rec-side.mp4", 40, T0 + 0.1, 0.25, (40, 50, 110))
    (tmp_path / "rec-front.frames.json").write_text(json.dumps(front))
    (tmp_path / "rec-side.frames.jsonl").write_text("".join(json.dumps({"unix_s": t}) + "\n" for t in side))
    analysis = tmp_path / "analysis.png"
    cv2.imwrite(str(analysis), np.full((200, 300, 3), (0, 200, 255), np.uint8))
    job = {
        "title": "Moving a square", "subtitle": "synthetic · test", "summary": ["A generated run."],
        "start": T0, "end": T0 + 10,
        "cameras": ["front", "side"],
        "sources": {"front": [{"mp4": str(tmp_path / "rec-front.mp4"),
                               "frames": str(tmp_path / "rec-front.frames.json")}],
                    "side": [{"mp4": str(tmp_path / "rec-side.mp4")}]},          # frame times found next to the mp4
        "chapters": [{"start": T0, "title": "Finding the square", "status": "Found.", "next": "Move it."},
                     {"start": T0 + 6, "title": "Moving it", "status": "", "next": ""}],
        "phases": [{"start": T0 + 1, "text": "Looking from two views"}],
        "messages": [{"t": T0 + 1, "text": "I can see the square in both views."},
                     {"t": T0 + 7, "text": "Moving it to the right."}],
        "tools": [{"t": T0 + 1.5, "text": "python find_square.py", "apis": ["find_square", "Arm.move_to"]}],
        "images": [{"t": T0 + 2, "camera": "side", "path": str(analysis), "label": "square found"},
                   {"t": T0 + 3, "path": str(analysis), "label": "no camera: goes to front"}],
        "events": [{"t": T0 + 3, "kind": "success", "text": "Square found"},
                   {"t": T0 + 8, "kind": "collision", "text": "Bumped the edge"}],
        "moving": [[T0 + 2, T0 + 5], [T0 + 7, T0 + 9]],
        "result": ["The square moved."],
        "speed": 2, "only_moving": True, "fps": 4,
    }
    out = taskvideo.render(job, tmp_path / "out", preview_s=10)
    video, cover = Path(out["video"]), Path(out["cover"])
    assert video.exists() and video.stat().st_size > 0
    assert not (tmp_path / "out" / "video.part.mp4").exists()
    cap = cv2.VideoCapture(str(video))
    assert (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (1920, 1080)
    n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
    assert n == out["frames"] == 40 and fps > 0 and n / fps > 0 and out["duration_s"] == 10
    ok, frame = cap.read()
    assert ok and frame.shape == (1080, 1920, 3)
    assert cover.exists() and cv2.imread(str(cover)).shape == (1080, 1920, 3)


class _FakeSource(taskvideo.Source):
    """A recording whose frames are numbered images, without a file."""

    def __init__(self, stamps):
        super().__init__("none.mp4", stamps)

    def read(self, i):
        self.frame_idx = i
        return np.full((4, 4, 3), i, np.uint8)


def test_a_turn_taking_camera_keeps_its_last_picture_between_frames():
    # operator 2026-12-07: the wrist modules (a frame every ~6 s) blinked "no picture" between frames
    cam = taskvideo.Camera("module2", [_FakeSource([100.0, 106.2, 112.4])])
    assert cam.at(99.0) is None                                  # before its first frame: nothing to show
    key, img = cam.at(105.9)                                     # 5.9 s after a frame: still that frame
    assert img[0, 0, 0] == 0 and abs(cam.age_s - 5.9) < 1e-6
    assert cam.at(106.3)[1][0, 0, 0] == 1
    assert cam.at(400.0)[1][0, 0, 0] == 2 and cam.age_s > taskvideo.HELD_NOTE_S   # long after: held, and its age known


def test_a_turn_taking_camera_records_without_breaks():
    every_6s = taskvideo.Camera("module", [_FakeSource([100.0 + 6.2 * k for k in range(10)])])
    assert taskvideo.recorded({"module": every_6s}) == [(100.0, 100.0 + 6.2 * 9 + 12.4)]
    paused = taskvideo.Camera("front", [_FakeSource([0.0, 0.25, 0.5, 0.75, 60.0, 60.25])])
    assert len(taskvideo.recorded({"front": paused})) == 2     # a real pause still splits the recording


def test_the_result_is_shown_whole_however_long_it_is():
    """2026-12-13 00:55: a run reported that it had measured the tube three times, found the length outside the
    band its task gives and so never closed the gripper. The Result slide showed three lines and an ellipsis, and
    the reason was not in the video (operator, under the posted video: do not abbreviate the Result)."""
    r = taskvideo.Renderer.__new__(taskvideo.Renderer)           # the slides alone: no recordings to read
    r.j = {"title": "Picking up a lying tube", "chapters": [{"status": ""}],
           "result": ["The tube was carried and set down. It lies 1.2 cm from the target."]}
    assert len(r.result_slides()) == 1
    long_report = " ".join(f"Try {k}: the ends read ok, and the length came out too long to trust."
                           for k in range(1, 26))
    r.j = dict(r.j, result=[long_report])
    pages = r.result_slides()
    assert len(pages) > 1                                        # every word, over as many slides as it takes
    assert all(seconds >= taskvideo.RESULT_S for _, seconds in pages)
    assert all(frame.shape == (taskvideo.H, taskvideo.W, 3) for frame, _ in pages)


def test_a_long_run_on_result_is_broken_over_slides_not_dropped():
    """A run's own report is often one long line of numbers with no full stop in it. Paging by sentence
    cannot split that, and `slide` silently drops whatever falls off the bottom - which is how the Result
    was still arriving abbreviated on 2026-12-15, two days after the operator asked for all of it."""
    assert taskvideo._by_words("one two three", 50) == ["one two three"]
    long_line = " ".join(f"word{i}" for i in range(200))
    chunks = taskvideo._by_words(long_line, taskvideo.PIECE_CHARS)
    assert len(chunks) > 1
    assert all(len(c) <= taskvideo.PIECE_CHARS for c in chunks)
    assert " ".join(chunks).split() == long_line.split()        # every word kept, in order


def _job_with_two_cameras(tmp_path, moving="side", still="front"):
    """A job whose two cameras recorded the same window: one changes every frame, one does not."""
    import cv2
    import numpy as np
    job = {"start": 1000.0, "end": 1004.0, "speed": 1.0, "cameras": [still, moving], "rotate_cw": {},
           "sources": {}}
    rng = np.random.default_rng(3)
    for name, lively in ((still, False), (moving, True)):
        mp4 = tmp_path / f"{name}.mp4"
        writer = cv2.VideoWriter(str(mp4), cv2.VideoWriter_fourcc(*"mp4v"), 8, (64, 48))
        base = rng.integers(0, 255, (48, 64, 3), dtype=np.uint8)
        for i in range(32):
            writer.write(rng.integers(0, 255, (48, 64, 3), dtype=np.uint8) if lively else base)
        writer.release()
        times = tmp_path / f"{name}.frames.json"
        times.write_text(json.dumps([1000.0 + i / 8 for i in range(32)]))
        job["sources"][name] = [{"mp4": str(mp4), "frames": str(times)}]
    return job


def test_the_raw_single_view_is_the_camera_where_most_moved(tmp_path):
    """Operator, 2026-12-15: under the posted video, the raw footage of the one viewpoint it is best seen
    from. Which one that is cannot be read off a file, so the measure is where the most moved."""
    job = _job_with_two_cameras(tmp_path)
    assert taskvideo.best_view(job) == "side"


def test_the_raw_view_is_written_without_any_lettering(tmp_path):
    """It is the camera's own frames at its own size - no panels, no slides, nothing drawn on them."""
    import cv2
    job = _job_with_two_cameras(tmp_path)
    out = tmp_path / "raw-side.mp4"
    made = taskvideo.raw_view(job, "side", out, fps=8.0)
    assert made["made"] and made["frames"] > 1 and out.is_file()
    cap = cv2.VideoCapture(str(out))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[:2] == (48, 64)           # the camera's own size, not the composed video's
    assert taskvideo.raw_view(job, "nobody", tmp_path / "x.mp4")["made"] is False


def test_the_raw_view_can_be_cut_to_the_covers_yellow_box(tmp_path):
    """Slack, 2026-12-17: 「Headカメラだけの映像もください 表紙で黄色く囲ってあるところだけでOK」. With a box, only
    that part of the picture (fractions as shown) is written, exactly the box, with even sides for H.264."""
    import cv2
    job = _job_with_two_cameras(tmp_path)
    out = tmp_path / "raw-side-box.mp4"
    made = taskvideo.raw_view(job, "side", out, fps=8.0, box=[0.25, 0.25, 0.75, 0.75])
    assert made["made"] and made["box"] == [0.25, 0.25, 0.75, 0.75]
    cap = cv2.VideoCapture(str(out))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[:2] == (24, 32)
    assert taskvideo.crop_box((48, 64), [0.0, 0.0, 0.33, 0.51]) == (0, 0, 20, 24)   # 21 x 24.5 -> even sides
    assert taskvideo.crop_box((48, 64), [0.9, 0.9, 1.0, 1.0]) == (58, 43, 6, 4)     # stays inside the picture


def test_a_hands_own_camera_is_the_view_only_when_no_fixed_camera_recorded(tmp_path):
    """Operator, 2026-12-16: the plain clip under a success video never appeared; when cut by hand, the chosen
    view was a wrist camera showing the ceiling (it is carried about, so it changes most)."""
    job = _job_with_two_cameras(tmp_path, moving="module4", still="phone5")
    assert taskvideo.best_view(job) == "module4"                       # by movement alone: the wrong one
    assert taskvideo.best_view(job, wrists={"module4"}) == "phone5"
    only_wrist = {**job, "cameras": ["module4"], "sources": {"module4": job["sources"]["module4"]}}
    assert taskvideo.best_view(only_wrist, wrists={"module4"}) == "module4"
