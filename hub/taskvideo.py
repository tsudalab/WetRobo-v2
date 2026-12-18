#!/usr/bin/env python3
"""Chaptered video of one robot task, made from its camera recordings and the agent's own record.

Why it exists: on 2026-11-11 a one-off script (wetrobo_video/e3g/make_video.py) made a video of one Codex run that
people could follow without having been there: the cameras, what the agent said and ran, the analysis images it made,
what succeeded and what failed, in chapters. The lab wants the same kind of video for every task that succeeds, made
by anyone, so this renderer takes everything from a job description instead of hard-coded constants: whoever has the
recordings and the agent's transcript writes the job (by hand or with an agent) and runs it.

What it draws (1920x1080, dark, English): a title bar (chapter, current phase, the APIs used in the last minute,
elapsed time, speed, ARM MOVING / ARM STILL; no clock time, operator 2026-12-02); one panel per camera (one fills the area, two side by side,
three or four in a 2x2 grid), each repeating its latest recorded frame, however old (a panel says "no picture" only
before its camera's first frame; operator 2026-12-07: the wrist cameras, one frame every ~6 s, blinked "no picture"
between frames, "stop that and keep showing the previous picture"), with a small "last picture N s earlier" chip once
it is older than HELD_NOTE_S; when the agent made or looked at an analysis image, that image covers its
camera's panel for SHOW_S seconds of video with a yellow border; large check / cross stamps at events (while a
cross is up the video stands still on the moment it marks, operator 2026-12-06; a check plays on); a caption band
with the agent's latest message and tool call; a chapter bar along the bottom. A cover plays first (and is saved as
cover.png), Status / Next slides separate the chapters, a results slide closes. With only_moving, the video keeps the
stretches where the arm moves (padded by PAD_S), a few seconds around every event and analysis image and the first
CHAPTER_S seconds (of video) of every chapter, so that each chapter is seen in order; everything plays at `speed`
times real time.

Job (a JSON file or a dict). Times are unix seconds (ISO strings are accepted too; without a zone they are JST).
Relative paths in a job file are taken relative to the file.
    title, subtitle, summary[]            cover text (summary: one paragraph per item)
    agent                                 optional, e.g. "Codex"; names the caption band (default "Agent")
    start, end                            the stretch of the run to show
    cameras[]                             panel order; the first camera also takes images tied to no camera
    camera_names{cam: name}               optional display names (default "<cam> camera")
    sources{cam: [{mp4, frames}]}         recordings; frames: a .frames.json (a list of unix times, or a dict whose
                                          "unix_s" is that list) or the recorder's .frames.jsonl (one {"unix_s"} per
                                          line); default: next to the mp4. Files of one camera may overlap: the one
                                          with the latest frame at or before t is shown
    rotate_cw{cam: 0|90|180|270}          rotation applied to the recordings (default 0)
    chapters[{start, title, status, next}]  status: where things stand at the end of the chapter; next: what follows.
                                          Both show on the slide before the next chapter
    start_status, start_next              optional: the Status / Next of the slide before chapter 1
    phases[{start, text}]                 the large line in the title bar (default: the chapter title)
    messages[{t, text}]                   the agent's messages
    tools[{t, text, apis[]}]              the agent's tool calls and the APIs each one used
    images[{t, camera, path, label}]      analysis images; optional rotate_cw per image
    events[{t, kind, text}]               kind "success" (or ok / done / accepted / pass) gets a check, others a cross
    moving[[t0, t1], ...]                 when the arm moved: the status chip and the only_moving cut
    result[]                              lines of the results slide
    cover_t                               the cover moment (default: the last success event, else the end)
    cover_cameras[]                       optional: cameras for the cover, big one first (default: camera order)
    speed (1), only_moving (false), fps (8)

    python3 hub/taskvideo.py render <job.json> <out_dir> [--preview-s N]

writes <out_dir>/video.mp4 (H.264, yuv420p, faststart) and <out_dir>/cover.png. The encoder runs at nice 10 with two
threads, and the CLI lowers its own priority too: the same machine drives the robot arms.
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

JST = datetime.timezone(datetime.timedelta(hours=9))
W, H = 1920, 1080
TOP, CAP, TL, LABEL = 148, 160, 34, 30           # title bar, caption band, chapter bar, label row of a camera panel
GRID_H = H - TOP - CAP - TL                      # height of the camera grid
SLIDE_S, RESULT_S, COVER_S = 4.0, 6.0, 4.0       # seconds of video: chapter slide, results slide, cover
EVENT_S, SHOW_S = 2.6, 3.0                       # seconds of video a stamp / an analysis image stays up
STALE_S = 3.0                                    # real seconds: frames further apart than this (and than twice the
                                                 # camera's usual spacing) are a break in its recording
HELD_NOTE_S = 20.0                               # real seconds: a panel's picture this old gets a "last picture" chip
PAD_S, AROUND_S, MERGE_S = 3.0, 2.0, 4.0         # only_moving: pad moves, keep around events / images, merge gaps
CHAPTER_S = 3.0                                  # only_moving: seconds of video every chapter gets from its start
API_WINDOW_S = 60.0
SUCCESS_KINDS = {"success", "ok", "done", "accepted", "pass", "passed"}

# colours, RGB (cv2 drawing takes them reversed)
BG, PANEL, INK, MUTED = (22, 18, 16), (40, 33, 30), (236, 238, 242), (150, 156, 168)
ACCENT, NEW, GOOD, BAD = (98, 178, 255), (255, 196, 64), (46, 177, 87), (229, 83, 75)
STILL, DARK_INK = (110, 116, 128), (20, 20, 24)

FONT_DIR = Path("/usr/share/fonts/opentype/inter")
DEJAVU_DIR = Path("/usr/share/fonts/truetype/dejavu")
# when this interpreter has no imageio_ffmpeg: the one in the hub's own environment (wherever this bench keeps it)
FFMPEG_FALLBACK = next((str(p) for p in sorted(Path.home().glob(
    "miniforge3/envs/robot-test/lib/python3*/site-packages/imageio_ffmpeg/binaries/ffmpeg-linux-*"))), "")
NUMBER_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]


def bgr(c) -> tuple:
    return tuple(int(v) for v in c[::-1])


def rgba(c) -> tuple:
    return tuple(c) + (255,)


# ---------------------------------------------------------------- fonts and text
_FONTS: dict = {}


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    """Inter in the given weight; DejaVu Sans (bold for SemiBold / Bold) when Inter is not installed."""
    key = (weight, size)
    if key not in _FONTS:
        bold = weight in ("SemiBold", "Bold")
        for p in (FONT_DIR / f"Inter-{weight}.otf", DEJAVU_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")):
            if p.exists():
                _FONTS[key] = ImageFont.truetype(str(p), size)
                break
        else:
            _FONTS[key] = ImageFont.load_default(size)
    return _FONTS[key]


PIECE_CHARS = 280       # a piece longer than this is broken at word boundaries so no slide overflows


def _by_words(text: str, limit: int) -> list[str]:
    """`text` in chunks of at most `limit` characters, broken between words and losing none of them."""
    if len(text) <= limit:
        return [text]
    out, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > limit:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        out.append(line)
    return out


def oneline(text) -> str:
    return " ".join(str(text or "").split())


def _fit_chars(text: str, fnt, width: float, tail: str = "") -> int:
    """The longest prefix of text that, followed by tail, fits in width pixels."""
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fnt.getlength(text[:mid].rstrip() + tail) <= width:
            lo = mid
        else:
            hi = mid - 1
    return lo


def ellipsize(text: str, fnt, width: float) -> str:
    if fnt.getlength(text) <= width:
        return text
    return text[:_fit_chars(text, fnt, width, "…")].rstrip() + "…"


def wrap(text, fnt, width: float, max_lines: int = 0) -> list[str]:
    """Words of text in lines no wider than width pixels; a word wider than a line is split; with max_lines, the
    last line ends in an ellipsis when text was left out."""
    lines, cur = [], ""
    for word in oneline(text).split(" "):
        if not word:
            continue
        cand = f"{cur} {word}" if cur else word
        if fnt.getlength(cand) <= width:
            cur = cand
            continue
        if cur:
            lines.append(cur)
        while fnt.getlength(word) > width:
            k = max(1, _fit_chars(word, fnt, width))
            lines.append(word[:k])
            word = word[k:]
        cur = word
    if cur:
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = ellipsize(lines[-1] + " …", fnt, width)
    return lines


_STAMP_LAYOUTS: dict = {}


def stamp_layout(text: str, max_h: int) -> tuple:
    """(font size, lines, box width, box height) that show the whole text of an event stamp (the big check or cross).

    Never cut: on 2026-12-03 the operator found the crosses still ending in '...'. Two lines fit the usual box; a
    longer text widens the box, then takes smaller type, then a taller box."""
    key = (text, max_h)
    if key not in _STAMP_LAYOUTS:
        def fit(bw, size):
            lines = wrap(text, font("SemiBold", size), bw - 200) or [""]
            return size, lines, bw, max(150, round(size * 1.28) * len(lines) + 36)
        best = fit(900, 36)
        if best[3] > 150:
            for bw in (1300, W - 96):
                for size in (36, 32, 28, 24):
                    best = fit(bw, size)
                    if best[3] <= max_h:
                        break
                if best[3] <= max_h:
                    break
        _STAMP_LAYOUTS[key] = best
    return _STAMP_LAYOUTS[key]


def event_seconds(text) -> float:
    """Seconds of video a stamp stays up: long enough to read all of it (about three words a second)."""
    return max(EVENT_S, min(12.0, 1.0 + len(oneline(text).split()) / 3.0))


def is_cross(event: dict) -> bool:
    """An event that gets the cross: anything but a success. Operator, 2026-12-06: while the cross is up the video
    does not go on - at five times real speed the run was half a minute further by the time it was read."""
    return str(event.get("kind", "")).lower() not in SUCCESS_KINDS


def text_layer(w: int, h: int, draw_fn):
    """What draw_fn draws on a transparent w x h canvas, cropped to its ink and ready to blend:
    (premultiplied BGR, 255 - alpha, x, y), or None when nothing was drawn."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(im))
    box = im.getbbox()
    if box is None:
        return None
    a = np.asarray(im.crop(box))
    alpha = a[:, :, 3:4].astype(np.uint16)
    return a[:, :, 2::-1].astype(np.uint16) * alpha, 255 - alpha, box[0], box[1]


def paste(frame: np.ndarray, layer, x: int, y: int) -> None:
    if layer is None:
        return
    pre, inv, dx, dy = layer
    x, y = x + dx, y + dy
    h, w = pre.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, frame.shape[1]), min(y + h, frame.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    roi = frame[y0:y1, x0:x1]
    roi[:] = ((pre[y0 - y:y1 - y, x0 - x:x1 - x] + roi.astype(np.uint16) * inv[y0 - y:y1 - y, x0 - x:x1 - x] + 127)
              // 255).astype(np.uint8)


def chip(d: ImageDraw.ImageDraw, right: int, y: int, text: str, fill) -> int:
    f = font("Medium", 19)
    w = int(f.getlength(text)) + 28
    d.rounded_rectangle((right - w, y, right, y + 30), radius=15, fill=rgba(fill))
    d.text((right - w + 14, y + 5), text, font=f, fill=rgba(DARK_INK))
    return right - w - 10


def short_tool(text: str) -> str:
    """One line for a tool call, without the absolute checkout paths."""
    s = oneline(str(text).replace("\\n", " "))
    return re.sub(r"(?:/home|/Users)/[^\s'\"]*?/(?:wetrobo-hub|tree)/", "", s)


# ---------------------------------------------------------------- times
def to_unix(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    d = datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=JST)).timestamp()


def clock(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, JST).strftime("%H:%M:%S")


def elapsed(t: float, t0: float) -> str:
    e = int(round(t - t0))
    s = abs(e)
    body = f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
    return ("-" if e < 0 else "") + body


class Timeline:
    """Items sorted by time; latest(t) is the last one at or before t."""

    def __init__(self, items: list[dict]):
        self.items = sorted(items, key=lambda x: x["t"])
        self.ts = [x["t"] for x in self.items]

    def latest_index(self, t: float) -> int:
        return bisect.bisect_right(self.ts, t) - 1

    def latest(self, t: float) -> dict | None:
        i = self.latest_index(t)
        return self.items[i] if i >= 0 else None

    def between(self, t0: float, t1: float) -> list[dict]:
        return self.items[bisect.bisect_left(self.ts, t0):bisect.bisect_right(self.ts, t1)]


# ---------------------------------------------------------------- recordings
def frame_times(path) -> list[float]:
    """Unix times of the frames of one recording: a JSON list, a dict with "unix_s", or JSON lines with "unix_s"."""
    text = Path(path).read_text()
    try:
        d = json.loads(text)
    except ValueError:
        d = [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(d, dict):
        d = d["unix_s"]
    if isinstance(d, (int, float)):        # a recording of one frame: its .frames.jsonl is one line, one number
        d = [d]                            # (the recorder pausing on a full disk wrote such files, 2026-12-06)
    return [float(x["unix_s"] if isinstance(x, dict) else x) for x in d]


def rotate(img: np.ndarray, cw: int) -> np.ndarray:
    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(int(cw) % 360)
    return img if code is None else cv2.rotate(img, code)


def fit(img: np.ndarray, w: int, h: int) -> np.ndarray:
    s = min(w / img.shape[1], h / img.shape[0])
    size = (max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s)))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)


class Source:
    """One recording file, its frames decoded forward by index (going back reopens the file)."""

    def __init__(self, mp4, stamps: list[float]):
        self.mp4, self.stamps = str(mp4), np.asarray(stamps, float)
        self.cap, self.pos, self.frame, self.frame_idx, self.broken, self.eof = None, -1, None, -1, False, False

    def index_at(self, t: float) -> int:
        return int(np.searchsorted(self.stamps, t, side="right")) - 1

    def read(self, i: int) -> np.ndarray | None:
        if i == self.frame_idx or self.broken:
            return self.frame
        if self.cap is None or i < self.pos:
            if self.cap is not None:
                self.cap.release()
            self.cap = cv2.VideoCapture(self.mp4, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
            self.pos, self.frame, self.frame_idx, self.eof = -1, None, -1, False
            if not self.cap.isOpened():
                print(f"taskvideo: cannot open {self.mp4}", file=sys.stderr)
                self.broken = True
                return None
        while self.pos < i and not self.eof:
            if self.cap.grab():
                self.pos += 1
            else:
                self.eof = True                           # fewer frames than stamps: keep the last one
        if self.pos >= 0 and self.pos != self.frame_idx:
            ok, f = self.cap.retrieve()
            if ok:
                self.frame, self.frame_idx = f, self.pos
        return self.frame


class Camera:
    """One camera across its recording files, by wall-clock time."""

    def __init__(self, name: str, sources: list[Source], rotate_cw: int = 0):
        self.name, self.sources, self.rotate_cw = name, sources, rotate_cw
        self.key, self.img = None, None
        self.age_s = math.inf                          # how old the picture the last at() gave is, in real seconds

    def at(self, t: float):
        """(key, image) of the latest frame at or before t, however old (self.age_s says how old), or None before
        the camera's first frame. A camera that takes turns on a shared bus (the wrist modules, ~6 s a frame) keeps
        its last picture between frames instead of blinking "no picture" (operator 2026-12-07)."""
        best, bi, bt = None, -1, -math.inf
        for s in self.sources:
            i = s.index_at(t)
            if i >= 0 and s.stamps[i] > bt:
                best, bi, bt = s, i, s.stamps[i]
        if best is None:
            return None
        self.age_s = t - bt
        raw = best.read(bi)
        if raw is None:
            return None
        key = (id(best), best.frame_idx)
        if key != self.key:
            self.key, self.img = key, rotate(raw, self.rotate_cw)
        return self.key, self.img


# ---------------------------------------------------------------- the job
def load_job(path) -> dict:
    """A job file, with relative recording and image paths taken relative to the file."""
    path = Path(path)
    job = json.loads(path.read_text())
    base = path.resolve().parent
    absolute = lambda p: str(p if Path(p).is_absolute() else base / p)
    for cam, srcs in (job.get("sources") or {}).items():
        for s in srcs if isinstance(srcs, list) else [srcs]:
            for k in ("mp4", "frames"):
                if s.get(k):
                    s[k] = absolute(s[k])
    for im in job.get("images") or []:
        if im.get("path"):
            im["path"] = absolute(im["path"])
    return job


def normalize(job: dict) -> dict:
    """The job with defaults filled in, times as unix seconds and every list sorted by time."""
    for k in ("start", "end"):
        if k not in job:
            raise ValueError(f"job: '{k}' is required")
    if not job.get("sources"):
        raise ValueError("job: 'sources' is required (camera -> recordings)")
    j = dict(job)
    j["start"], j["end"] = to_unix(job["start"]), to_unix(job["end"])
    if j["end"] <= j["start"]:
        raise ValueError("job: 'end' must come after 'start'")
    j["cameras"] = [c for c in (job.get("cameras") or list(job["sources"])) if c]
    if not j["cameras"]:
        raise ValueError("job: no cameras")
    j["title"], j["subtitle"] = oneline(job.get("title") or "A robot task"), oneline(job.get("subtitle"))
    j["summary"] = [oneline(s) for s in job.get("summary") or [] if oneline(s)]
    j["result"] = [oneline(s) for s in job.get("result") or [] if oneline(s)]
    j["look_back"] = [{"point": oneline(x.get("point")), "change": oneline(x.get("change"))}
                      for x in job.get("look_back") or []
                      if isinstance(x, dict) and (oneline(x.get("point")) or oneline(x.get("change")))]
    j["agent"] = oneline(job.get("agent")) or "Agent"
    names = job.get("camera_names") or {}
    j["camera_names"] = {c: oneline(names.get(c)) or f"{c} camera" for c in j["cameras"]}
    rot = job.get("rotate_cw") or {}
    j["rotate_cw"] = {c: int(rot.get(c) or 0) for c in j["cameras"]}

    def timed(key, tkey="t"):
        out = []
        for x in job.get(key) or []:
            x = dict(x)
            if x.get(tkey, x.get("t")) is None:
                raise ValueError(f"job: an item of '{key}' has no '{tkey}'")
            x["t"] = to_unix(x.get(tkey, x.get("t")))
            out.append(x)
        return Timeline(out)

    chapters = timed("chapters", "start").items
    j["chapters"] = chapters or [{"t": j["start"], "title": j["title"], "status": "", "next": ""}]
    j["phases"] = timed("phases", "start")
    j["messages"], j["tools"], j["events"] = timed("messages"), timed("tools"), timed("events")
    imgs = timed("images")
    for im in imgs.items:
        if im.get("camera") not in j["cameras"]:
            im["camera"] = j["cameras"][0]                     # images tied to no camera go to the first one
    j["images"] = imgs
    moving = job.get("moving")
    j["moving"] = None if moving is None else sorted((to_unix(a), to_unix(b)) for a, b in moving)
    j["speed"] = float(job.get("speed") or 1.0)
    j["fps"] = float(job.get("fps") or 8.0)
    j["only_moving"] = bool(job.get("only_moving")) and j["moving"] is not None
    if job.get("only_moving") and j["moving"] is None:
        print("taskvideo: only_moving needs 'moving' intervals; showing everything", file=sys.stderr)
    if job.get("cover_t") is not None:
        j["cover_t"] = to_unix(job["cover_t"])
    else:
        ok = [e["t"] for e in j["events"].items if str(e.get("kind", "")).lower() in SUCCESS_KINDS]
        j["cover_t"] = ok[-1] if ok else j["end"] - 1.0
    j["cover_cameras"] = [c for c in (job.get("cover_cameras") or j["cameras"]) if c in j["cameras"]] or j["cameras"]
    box = job.get("cover_zoom")
    j["cover_zoom"] = None
    if box is not None:
        box = [float(v) for v in box]
        if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            raise ValueError("job: 'cover_zoom' is [x0, y0, x1, y1], fractions of the picture as shown")
        j["cover_zoom"] = box
    return j


def zoom(img: np.ndarray, box: list, aspect: float) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """The part of img around box (fractions of the picture as shown), widened to `aspect`, and that part's pixels."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    cx, cy, bw, bh = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, 8.0), max(y1 - y0, 8.0)
    if bw / bh < aspect:
        bw = bh * aspect
    else:
        bh = bw / aspect
    bw, bh = min(bw, w), min(bh, h)
    left, top = int(min(max(cx - bw / 2, 0), w - bw)), int(min(max(cy - bh / 2, 0), h - bh))
    return img[top:top + int(bh), left:left + int(bw)], (left, top, int(bw), int(bh))


def make_cameras(job: dict) -> dict[str, Camera]:
    cams = {}
    for c in job["cameras"]:
        srcs = job["sources"].get(c) or []
        sources = []
        for s in srcs if isinstance(srcs, list) else [srcs]:
            mp4 = Path(s["mp4"])
            frames = s.get("frames")
            if not frames:
                stem = str(mp4)[:-4] if str(mp4).endswith(".mp4") else str(mp4)
                frames = next((p for p in (stem + ".frames.json", stem + ".frames.jsonl") if os.path.exists(p)), None)
            if not frames or not mp4.exists():
                print(f"taskvideo: {c}: missing {mp4 if not mp4.exists() else 'frame times for ' + str(mp4)}",
                      file=sys.stderr)
                continue
            sources.append(Source(mp4, frame_times(frames)))
        cams[c] = Camera(c, sources, job["rotate_cw"].get(c, 0))
    return cams


def best_view(job: dict, samples: int = 24, wrists: frozenset | set = frozenset()) -> str | None:
    """The one camera that saw most of what happened: the one whose picture changed most over the window.

    Operator, 2026-12-15: besides the made video, post the raw footage of the single viewpoint where it is
    best seen. "Best seen" is not a thing a file knows, so this takes the nearest honest measure - where the
    most moved - which on this bench is the camera the hand worked in front of. It is a guess, so the choice
    is written into the manifest and can be overridden by name.

    Operator, 2026-12-16: no such clip had ever appeared. One reason: a hand's own camera changes most of all
    because it is carried about, and it was chosen while showing the ceiling. So the cameras named in `wrists`
    are chosen only when no other camera recorded the window."""
    cams = make_cameras(job)
    t0, t1 = float(job["start"]), float(job["end"])
    if t1 <= t0 or not cams:
        return None
    best, best_score = None, -1.0
    for name, cam in sorted(cams.items(), key=lambda kv: kv[0] in wrists):   # fixed views first
        if best is not None and name in wrists:
            break
        last, score, seen = None, 0.0, 0
        for k in range(samples):
            got = cam.at(t0 + (t1 - t0) * (k + 0.5) / samples)
            if got is None:
                continue
            small = cv2.cvtColor(cv2.resize(got[1], (160, 120)), cv2.COLOR_BGR2GRAY).astype(np.int16)
            seen += 1
            if last is not None:
                score += float(np.abs(small - last).mean())
            last = small
        if seen < samples // 3:                   # a camera that was mostly not recording is not the view
            continue
        if score > best_score:
            best, best_score = name, score
    return best


def crop_box(shape: tuple, box: list) -> tuple[int, int, int, int]:
    """(left, top, width, height) of box (fractions of the picture as shown) in a picture of `shape`, exactly the
    box - not widened like the cover's zoom - with even sides, as H.264 in yuv420p needs."""
    h, w = shape[:2]
    left, top = int(round(box[0] * w)), int(round(box[1] * h))
    bw, bh = max(2, int(round((box[2] - box[0]) * w))), max(2, int(round((box[3] - box[1]) * h)))
    bw, bh = min(bw, w - left) // 2 * 2, min(bh, h - top) // 2 * 2
    return left, top, max(bw, 2), max(bh, 2)


def raw_view(job: dict, camera: str, out: Path, fps: float = 8.0, speed: float | None = None,
             box: list | None = None) -> dict:
    """One camera's own frames over the window, written as they were: no panels, no text, no slides.

    The made video explains the run; this is for looking at the thing itself (operator, 2026-12-15: a raw
    video of the single viewpoint where it is best seen, no lettering).

    box: [x0, y0, x1, y1], fractions of the picture as shown (after rotate_cw) - only that part is written.
    Slack, 2026-12-17, under "Opening a bottle's cap while the other hand holds the bottle": 「Headカメラだけの
    映像もください 表紙で黄色く囲ってあるところだけでOK」 - the cover's yellow box is the job's cover_zoom on
    its first cover camera, so videos.post_raw_view passes exactly that."""
    cams = make_cameras(job)
    cam = cams.get(camera)
    if cam is None or not cam.sources:
        return {"made": False, "why": f"no recording of {camera} in this window"}
    t0, t1 = float(job["start"]), float(job["end"])
    speed = float(speed or job.get("speed") or 1.0)
    step = speed / fps
    first = cam.at(t0)
    if first is None:
        first = cam.at(t0 + (t1 - t0) / 2)
    if first is None:
        return {"made": False, "why": f"{camera} has no picture in this window"}
    full = first[1].shape[:2]
    left, top, w, h = crop_box(full, box) if box else (0, 0, full[1], full[0])
    tmp = out.with_name(out.stem + ".part.mp4")
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", "1",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-threads", "2",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", str(tmp)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, preexec_fn=_lower_priority)
    written, t = 0, t0
    try:
        while t <= t1:
            got = cam.at(t)
            if got is not None and got[1].shape[:2] == full:
                proc.stdin.write(np.ascontiguousarray(got[1][top:top + h, left:left + w]).data)
                written += 1
            t += step
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"taskvideo: ffmpeg exited with {proc.returncode}")
    except Exception:                                   # noqa: BLE001 - the made video is posted either way
        proc.kill()
        proc.wait()
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, out)
    return {"made": True, "camera": camera, "frames": written, "seconds": round(written / fps, 1),
            "speed": speed, "path": str(out), "box": list(box) if box else None}


def keep_spans(job: dict) -> list[tuple[float, float]]:
    """The stretches of real time the video shows."""
    t0, t1 = job["start"], job["end"]
    if not job["only_moving"]:
        return [(t0, t1)]
    sp = job["speed"]
    windows = [(a - PAD_S, b + PAD_S) for a, b in job["moving"]]
    windows += [(e["t"] - AROUND_S, e["t"] + (0 if is_cross(e) else event_seconds(e.get("text")) * sp) + AROUND_S)
                for e in job["events"].items]                  # a cross holds the video: nothing runs under it
    windows += [(i["t"] - AROUND_S, i["t"] + SHOW_S * sp + AROUND_S) for i in job["images"].items]
    # every chapter is seen, also one in which the arm stood still (looking, measuring, deciding): 2026-12-08, a
    # run that searched for a tube for six minutes and then folded the arm played chapter 1 and then chapter 6
    starts = [c["t"] for c in job["chapters"]]
    windows += [(a, min(a + CHAPTER_S * sp, b)) for a, b in zip(starts, starts[1:] + [t1])]
    spans = merge([(max(a, t0), min(b, t1)) for a, b in windows if min(b, t1) > max(a, t0)], MERGE_S)
    if not spans:
        print("taskvideo: nothing moves in [start, end]; showing everything", file=sys.stderr)
        return [(t0, t1)]
    return spans


def merge(intervals, gap: float = 0.0) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(intervals):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def recorded(cams: dict[str, Camera]) -> list[tuple[float, float]]:
    """When at least one camera is recording: its frames come no further apart than STALE_S, or than twice its
    usual spacing for a camera that takes turns (the wrist modules give a frame about every 6 s)."""
    iv = []
    for cam in cams.values():
        for s in cam.sources:
            st = s.stamps
            if len(st):
                step = np.diff(st)
                gap = max(STALE_S, 2.0 * float(np.median(step))) if len(step) else STALE_S
                cut = np.nonzero(step > gap)[0]
                iv += zip(np.r_[st[0], st[cut + 1]], np.r_[st[cut], st[-1]] + gap)
    return merge(iv)


def intersect(a: list, b: list) -> list[tuple[float, float]]:
    return [(max(a0, b0), min(a1, b1)) for a0, a1 in a for b0, b1 in b if min(a1, b1) - max(a0, b0) > 0.5]


# ---------------------------------------------------------------- the encoder
def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    for p in (FFMPEG_FALLBACK, shutil.which("ffmpeg")):
        if p and os.path.exists(p):
            return p
    raise RuntimeError("taskvideo: ffmpeg not found")


def _lower_priority() -> None:
    os.nice(10)


class _Full(Exception):
    """The preview has as many frames as it asked for."""


class Encoder:
    """Raw BGR frames piped to ffmpeg (libx264, two threads, nice 10), written to a temporary file until close()."""

    def __init__(self, path: Path, fps: float, max_frames: int | None):
        self.path, self.fps, self.max, self.frames = path, fps, max_frames, 0
        self.tmp = path.with_name(path.stem + ".part.mp4")
        cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", "1",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-",
               "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-threads", "2",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", str(self.tmp)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, preexec_fn=_lower_priority)

    def emit(self, frame: np.ndarray, seconds: float | None = None) -> None:
        n = max(1, int(round(seconds * self.fps))) if seconds else 1
        data = np.ascontiguousarray(frame).data
        for _ in range(n):
            if self.max is not None and self.frames >= self.max:
                raise _Full
            self.proc.stdin.write(data)
            self.frames += 1

    def close(self) -> None:
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError(f"taskvideo: ffmpeg exited with {self.proc.returncode}")
        os.replace(self.tmp, self.path)

    def abort(self) -> None:
        try:
            self.proc.kill()
            self.proc.wait()
        finally:
            self.tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- drawing
def draw_mark(frame: np.ndarray, cx: int, cy: int, r: int, ok: bool) -> None:
    cv2.circle(frame, (cx, cy), r, bgr(GOOD if ok else BAD), -1, cv2.LINE_AA)
    w = max(6, r // 5)
    if ok:
        pts = np.array([[cx - r * 0.5, cy + r * 0.02], [cx - r * 0.12, cy + r * 0.4], [cx + r * 0.52, cy - r * 0.38]],
                       np.int32)
        cv2.polylines(frame, [pts], False, (255, 255, 255), w, cv2.LINE_AA)
    else:
        d = int(r * 0.42)
        cv2.line(frame, (cx - d, cy - d), (cx + d, cy + d), (255, 255, 255), w, cv2.LINE_AA)
        cv2.line(frame, (cx - d, cy + d), (cx + d, cy - d), (255, 255, 255), w, cv2.LINE_AA)


def grid_cells(n: int) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of each camera's cell: 1 fills, 2 side by side, 3-4 in 2x2, more in 3 or 4 columns; a short
    last row is centred."""
    cols = 1 if n <= 1 else 2 if n <= 4 else 3 if n <= 9 else 4
    rows = math.ceil(n / cols)
    cw, ch = W // cols, GRID_H // rows
    cells = []
    for k in range(n):
        r, c = divmod(k, cols)
        x0 = (W - min(cols, n - r * cols) * cw) // 2
        cells.append((x0 + c * cw, TOP + r * ch, cw, ch))
    return cells


class Memo:
    """One cached value per slot, remade when its key changes (time only moves forward within a pass)."""

    def __init__(self):
        self.d: dict = {}

    def __call__(self, slot, key, make):
        k, v = self.d.get(slot, (None, None))
        if k != key or slot not in self.d:
            v = make()
            self.d[slot] = (key, v)
        return v


class Renderer:
    def __init__(self, job: dict):
        self.j = job
        self.cams = make_cameras(job)
        self.cells = grid_cells(len(job["cameras"]))
        wanted = keep_spans(job)
        self.spans = intersect(wanted, recorded(self.cams))   # stretches no camera recorded are left out
        if not self.spans:
            print("taskvideo: no recordings in the kept stretches", file=sys.stderr)
            self.spans = wanted
        gaps_cut = sum(b - a for a, b in wanted) - sum(b - a for a, b in self.spans) > 1.0
        self.memo = Memo()
        self.images: dict[str, Timeline] = {c: Timeline([i for i in job["images"].items if i["camera"] == c])
                                            for c in job["cameras"]}
        self.image_cache: dict = {}
        self.cover_last: dict = {}
        sp = job["speed"]
        self.speed_note = "real time" if sp == 1 else f"{sp:g}× speed"
        self.cover_note = ("Only the stretches where the arm moves" if job["only_moving"] else
                           "Only the stretches with recordings" if gaps_cut else "Nothing cut") + (
            ", real time" if sp == 1 else f", {sp:g}× speed")
        self.base = self._base()

    # ---- helpers
    def el(self, t: float) -> str:
        return elapsed(t, self.j["start"])

    def chapter_at(self, t: float) -> int:
        return max([k for k, c in enumerate(self.j["chapters"]) if c["t"] <= t], default=0)

    @staticmethod
    def slides_due(shown: int, now: int) -> list[int]:
        """The chapter slides to play on reaching chapter `now` when the last one played was `shown` (-1: none):
        every chapter in between too, in order. The count on screen never jumps (2026-12-08: "Chapter 1 of 6" was
        followed by "Chapter 6 of 6"; no camera recorded, or nothing was kept, in the four between)."""
        return list(range(shown + 1, now + 1))

    def moving_at(self, t: float) -> bool | None:
        if self.j["moving"] is None:
            return None
        return any(a <= t <= b for a, b in self.j["moving"])

    def times(self):
        step = self.j["speed"] / self.j["fps"]
        for a, b in self.spans:
            for i in range(int((b - a) / step)):
                yield a + i * step

    def n_frames(self) -> int:
        step = self.j["speed"] / self.j["fps"]
        held = sum(max(1, int(round(event_seconds(e.get("text")) * self.j["fps"])))
                   for a, b in self.spans for e in self.crosses(a - step, b))
        return sum(int((b - a) / step) for a, b in self.spans) + held

    def crosses(self, after: float, upto: float) -> list[dict]:
        """The events that get a cross with after < t <= upto: each is shown as a still of its own moment."""
        return [e for e in self.j["events"].between(after, upto) if is_cross(e) and after < e["t"] <= upto]

    @staticmethod
    def panel(cell):
        x, y, w, h = cell
        return x + 4, y + 4, w - 8, h - 8

    def analysis_image(self, im: dict, w: int, h: int) -> np.ndarray | None:
        key = (im["path"], w, h)
        if key not in self.image_cache:
            img = cv2.imread(str(im["path"]), cv2.IMREAD_COLOR)
            if img is None:
                print(f"taskvideo: cannot read analysis image {im['path']}", file=sys.stderr)
            self.image_cache[key] = None if img is None else fit(rotate(img, im.get("rotate_cw") or 0), w, h)
        return self.image_cache[key]

    # ---- static parts
    def _base(self) -> np.ndarray:
        frame = np.empty((H, W, 3), np.uint8)
        frame[:] = bgr(BG)
        f = font("Medium", 19)
        for cam, cell in zip(self.j["cameras"], self.cells):
            px, py, pw, ph = self.panel(cell)
            frame[py:py + ph, px:px + pw] = bgr(PANEL)
            name = self.j["camera_names"][cam].upper()
            paste(frame, text_layer(pw, LABEL, lambda d, name=name, pw=pw: d.text(
                (10, 5), ellipsize(name, f, pw - 20), font=f, fill=rgba(INK))), px, py)
        paste(frame, text_layer(W, 30, lambda d: d.text(
            (24, 2), f"{self.j['agent'].upper()} — latest message", font=f, fill=rgba(ACCENT))), 0, H - TL - CAP + 4)
        return frame

    def _title_layer(self, ch: int, phase: str, apis: tuple):
        chapters = self.j["chapters"]
        lw = W - 560
        f_lab, f_title, f_small = font("Medium", 19), font("SemiBold", 34), font("Regular", 20)
        if f_title.getlength(phase) > lw - 24:
            f_title = font("SemiBold", 28)
        head = f"CHAPTER {ch + 1} OF {len(chapters)} · {chapters[ch].get('title', '').upper()}"
        lines = self._api_lines(list(apis), f_small, lw - 24)
        return text_layer(lw, TOP, lambda d: [
            d.text((24, 8), ellipsize(head, f_lab, lw - 24), font=f_lab, fill=rgba(ACCENT)),
            d.text((24, 36 + (34 - f_title.size) // 2), ellipsize(phase, f_title, lw - 24), font=f_title,
                   fill=rgba(INK))] + [
            d.text((24, 86 + 26 * k), ln, font=f_small, fill=rgba(MUTED)) for k, ln in enumerate(lines)])

    def _api_lines(self, apis: list[str], fnt, width: float) -> list[str]:
        head = "APIs in use (last minute): "
        if not apis:
            who = "the agent" if self.j["agent"] == "Agent" else self.j["agent"]
            return [ellipsize(head + f"none ({who} is reading code and images, or thinking)", fnt, width)]
        lines = [head]
        for a in apis:
            a = ellipsize(a, fnt, width / 2)                     # no single item takes a whole line
            sep = "" if lines[-1] == head else " · "
            if fnt.getlength(lines[-1] + sep + a) <= width:
                lines[-1] += sep + a
            elif len(lines) < 2:
                lines.append(a)
            else:                                                # two full lines: cut at an item, say there is more
                while fnt.getlength(lines[-1] + " · …") > width and " · " in lines[-1]:
                    lines[-1] = lines[-1].rsplit(" · ", 1)[0]
                lines[-1] += " · …"
                break
        return lines

    def _clock_layer(self, sec: int, moving: bool | None):
        f_big, f_small = font("SemiBold", 34), font("Regular", 20)

        def draw(d):
            d.text((500, 4), f"elapsed {self.el(sec)}", font=f_big, fill=rgba(INK), anchor="ra")
            d.text((500, 48), self.speed_note, font=f_small, fill=rgba(MUTED), anchor="ra")    # elapsed only
            if moving is not None:
                chip(d, 500, 96, "ARM MOVING" if moving else "ARM STILL", ACCENT if moving else STILL)
        return text_layer(520, TOP, draw)

    def _chapter_bar(self, cur: int) -> np.ndarray:
        t0, t1, chapters = self.j["start"], self.j["end"], self.j["chapters"]
        X = lambda ts: int(24 + (min(max(ts, t0), t1) - t0) / (t1 - t0) * (W - 48))
        im = Image.new("RGB", (W, TL), BG)
        d = ImageDraw.Draw(im)
        f = font("Regular", 18)
        for k, c in enumerate(chapters):
            xa, xb = X(c["t"]), X(chapters[k + 1]["t"] if k + 1 < len(chapters) else t1)
            if xb - xa < 6:
                continue
            d.rectangle((xa + 2, 5, xb - 3, TL - 6), fill=ACCENT if k == cur else PANEL)
            room = xb - xa - 16
            if f.getlength(f"{k + 1} Ab…") <= room:              # the title, shortened if need be
                txt = ellipsize(f"{k + 1} {oneline(c.get('title'))}", f, room)
            else:                                                # only the number, if even that fits
                txt = f"{k + 1}" if f.getlength(f"{k + 1}") <= room else ""
            if txt:
                d.text((xa + 10, 7), txt, font=f, fill=DARK_INK if k == cur else MUTED)
        return np.asarray(im)[:, :, ::-1].copy()

    # ---- one frame of the run
    def frame(self, t: float, hold: dict | None = None) -> np.ndarray:
        """The picture at run time t. `hold`: the cross event this picture is the still of (its stamp is drawn);
        in the running video only checks are stamped."""
        j, memo = self.j, self.memo
        frame = self.base.copy()
        ch = self.chapter_at(t)
        ph = j["phases"].latest(t)
        phase = oneline(ph["text"]) if ph else oneline(j["chapters"][ch].get("title"))
        apis: list[str] = []
        for tc in reversed(j["tools"].between(t - API_WINDOW_S, t)):
            apis += [a for a in tc.get("apis") or [] if a not in apis]
        paste(frame, memo("title", (ch, phase, tuple(apis)), lambda: self._title_layer(ch, phase, tuple(apis))), 0, 0)
        moving = self.moving_at(t)
        paste(frame, memo("clock", (int(t), moving), lambda: self._clock_layer(int(t), moving)), W - 520, 0)

        for cam, cell in zip(j["cameras"], self.cells):
            self._panel(frame, cam, cell, t)

        ev = j["events"].latest(t)
        if hold is not None:
            self._stamp(frame, hold)
        elif ev and not is_cross(ev) and t - ev["t"] < event_seconds(ev.get("text")) * j["speed"]:
            self._stamp(frame, ev)

        mi = j["messages"].latest_index(t)
        if mi >= 0:
            paste(frame, memo("msg", mi, lambda: self._message_layer(j["messages"].items[mi])), 24, H - TL - CAP + 34)
        ti = j["tools"].latest_index(t)
        if ti >= 0:
            tc = j["tools"].items[ti]
            f = font("Regular", 18)
            paste(frame, memo("tool", ti, lambda: text_layer(W - 48, 26, lambda d: d.text(
                (0, 0), ellipsize(f"last tool call {self.el(tc['t'])}   {short_tool(tc.get('text', ''))}", f, W - 48),
                font=f, fill=rgba(MUTED)))), 24, H - TL - 28)
        frame[H - TL:H] = memo("bar", ch, lambda: self._chapter_bar(ch))
        t0, t1 = j["start"], j["end"]
        xp = int(24 + (min(max(t, t0), t1) - t0) / (t1 - t0) * (W - 48))
        cv2.line(frame, (xp, H - TL + 1), (xp, H - 1), (255, 255, 255), 3)
        return frame

    def _panel(self, frame: np.ndarray, cam: str, cell, t: float) -> None:
        px, py, pw, ph = self.panel(cell)
        ix, iy, iw, ih = px, py + LABEL, pw, ph - LABEL
        im = self.images[cam].latest(t)
        if im and t - im["t"] < SHOW_S * self.j["speed"]:
            aim = self.analysis_image(im, iw - 20, ih - 16)
            if aim is not None:
                ah, aw = aim.shape[:2]
                ax, ay = ix + (iw - aw) // 2, iy + (ih - ah) // 2
                frame[ay:ay + ah, ax:ax + aw] = aim
                cv2.rectangle(frame, (ax - 5, ay - 5), (ax + aw + 4, ay + ah + 4), bgr(NEW), 4)
                frame[py:py + LABEL, px:px + pw] = bgr(PANEL)
                f = font("SemiBold", 19)
                text = " · ".join(x for x in ("AGENT ANALYSIS IMAGE", self.el(im["t"]), oneline(im.get("label"))) if x)
                paste(frame, self.memo(("an", cam), (im["path"], im["t"], pw), lambda: text_layer(
                    pw, LABEL, lambda d: d.text((10, 5), ellipsize(text, f, pw - 20), font=f, fill=rgba(NEW)))), px, py)
                return
        got = self.cams[cam].at(t)
        if got is None:
            f = font("Medium", 26)
            paste(frame, self.memo(("nop", cam), (iw, ih), lambda: text_layer(iw, ih, lambda d: d.text(
                (iw // 2, ih // 2), "no picture", font=f, fill=rgba(MUTED), anchor="mm"))), ix, iy)
            return
        key, img = got
        age = self.cams[cam].age_s
        fitted = self.memo(("cam", cam), (key, iw, ih), lambda: fit(img, iw, ih))
        fh, fw = fitted.shape[:2]
        ox, oy = ix + (iw - fw) // 2, iy + (ih - fh) // 2
        frame[oy:oy + fh, ox:ox + fw] = fitted
        if age > HELD_NOTE_S:                             # held, not live: say how old it is
            shown = int(age // 10 * 10) if age < 120 else int(age // 60 * 60)
            text = f"last picture {shown} s earlier" if shown < 120 else f"last picture {shown // 60} min earlier"
            paste(frame, self.memo(("held", cam), (text, iw), lambda: text_layer(
                iw, 40, lambda d: chip(d, iw - 10, 5, text, STILL))), ix, iy + ih - 44)

    def _stamp(self, frame: np.ndarray, ev: dict) -> None:
        ok = str(ev.get("kind", "")).lower() in SUCCESS_KINDS
        text = oneline(ev.get("text"))
        size, lines, bw, bh = stamp_layout(text, GRID_H - 20)
        first_row_h = self.cells[0][3]
        if first_row_h == GRID_H or bh > first_row_h - 10:
            y0 = TOP + max(0, (GRID_H - bh) // 2)
        else:
            y0 = TOP + first_row_h - bh - 10                 # clear of the labels of the second row
        x0 = (W - bw) // 2
        roi = frame[y0:y0 + bh, x0:x0 + bw]
        roi[:] = (roi * 0.1 + np.array(bgr(BG)) * 0.9).astype(np.uint8)
        cv2.rectangle(frame, (x0, y0), (x0 + bw - 1, y0 + bh - 1), bgr(GOOD if ok else BAD), 4)
        draw_mark(frame, x0 + 85, y0 + bh // 2, 58, ok)

        def make():
            f, lh = font("SemiBold", size), round(size * 1.28)
            return text_layer(bw - 180, bh, lambda d: [
                d.text((0, (bh - lh * len(lines)) // 2 + lh * k), ln, font=f, fill=rgba(INK))
                for k, ln in enumerate(lines)])
        paste(frame, self.memo("stamp", (ok, text), make), x0 + 165, y0)

    def _message_layer(self, m: dict):
        f_b, f = font("SemiBold", 23), font("Regular", 23)
        lines = wrap(m.get("text", ""), f, W - 48 - 100, max_lines=3)
        when = self.el(m["t"])
        return text_layer(W - 48, 92, lambda d: [d.text((0, 0), when, font=f_b, fill=rgba(ACCENT))] + [
            d.text((100, k * 29), ln, font=f, fill=rgba(INK)) for k, ln in enumerate(lines)])

    # ---- slides
    def slide(self, head: str, sub: str, status: str = "", nxt: str = "", extra: list[str] | None = None) -> tuple[np.ndarray, bool]:
        """A slide, and whether every word of it fitted: what does not fit is shown on the next slide, never cut
        (operator, 2026-12-13, under a failed run whose Result slide ended in an ellipsis: do not abbreviate it)."""
        for scale in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):        # smaller body text until everything fits
            f_head, f_sub, f_key = font("Bold", 64), font("Bold", 40), font("SemiBold", 28)
            f_text, f_extra = font("Regular", int(36 * scale)), font("Regular", int(34 * scale))
            ops, y = [], 0                                  # (x, y, text, font, colour), y from the top of the block
            ops.append((160, y, head, f_head, INK)); y += 90
            for ln in wrap(sub, f_sub, W - 320, max_lines=2):
                ops.append((160, y, ln, f_sub, ACCENT)); y += 56
            y += 64
            for key, text, colour in (("STATUS", status, INK), ("NEXT", nxt, NEW)):
                if not oneline(text):
                    continue
                ops.append((160, y + 4, key, f_key, MUTED))
                for ln in wrap(text, f_text, W - 360 - 160, max_lines=4):
                    ops.append((360, y, ln, f_text, colour)); y += int(50 * scale)
                y += 20
            for item in extra or []:
                for ln in wrap(item, f_extra, W - 320):     # every word: a long one is split over slides, not cut
                    ops.append((160, y, ln, f_extra, INK)); y += int(46 * scale)
                y += int(12 * scale)
            if y <= H - 120:
                break
        fits = y <= H - 120
        top = 260 if 260 + y <= H - 120 else max(60, (H - y) // 2)
        frame = np.empty((H, W, 3), np.uint8)
        frame[:] = bgr(BG)
        paste(frame, text_layer(W, H, lambda d: [d.text((x, top + yy), s, font=f, fill=rgba(c))
                                                 for x, yy, s, f, c in ops if top + yy + f.size <= H - 30]), 0, 0)
        return frame, fits

    def chapter_slide(self, k: int) -> np.ndarray:
        chapters = self.j["chapters"]
        prev = chapters[k - 1] if k > 0 else {"status": self.j.get("start_status", ""),
                                              "next": self.j.get("start_next", "")}
        return self.slide(f"Chapter {k + 1} of {len(chapters)}", chapters[k].get("title", ""),
                          oneline(prev.get("status")), oneline(prev.get("next")))[0]

    def result_slides(self) -> list[tuple[np.ndarray, float]]:
        """The run's own words at the end, whole: one slide where they fit, several where they do not. Each page
        stays up long enough to read it. 2026-12-13 00:55: a run reported that it measured the tube three times,
        found the length outside the band the task gives and so never closed the gripper; the slide showed the
        first three lines and an ellipsis, and the reason it let the tube be was not in the video."""
        result = [r for r in (self.j["result"] or [oneline(self.j["chapters"][-1].get("status"))]) if oneline(r)]
        pieces = [p.strip() for item in result for p in re.split(r"(?<=[.;:])\s+", oneline(item)) if p.strip()]
        # A piece with no full stop in it - a long run-on line of numbers, which is what a run's own report
        # often is - can be taller than a slide even alone, and `slide` then drops the lines that fall off
        # the bottom without saying so. Break such a piece at word boundaries first, so every word has a
        # slide to land on (operator, 2026-12-13 and again 2026-12-15: do not abbreviate the Result).
        pieces = [chunk for piece in pieces for chunk in _by_words(piece, PIECE_CHARS)]
        if not pieces:
            return []
        for pages_n in range(1, len(pieces) + 1):       # as few slides as show every word: one, then two, then …
            per_page = -(-len(pieces) // pages_n)
            pages = [pieces[i:i + per_page] for i in range(0, len(pieces), per_page)]
            out = []
            for k, page in enumerate(pages):
                head = "Result" + (f" ({k + 1} of {len(pages)})" if len(pages) > 1 else "")
                frame, fits = self.slide(head, self.j["title"], extra=page)
                words = sum(len(p.split()) for p in page)
                out.append((frame, fits, max(RESULT_S, min(30.0, 2.0 + words / 3.0))))
            if all(f for _, f, _ in out) or per_page == 1:
                return [(frame, seconds) for frame, _, seconds in out]
        return []

    def keyed_slide(self, head: str, sub: str, rows: list) -> tuple[np.ndarray, bool]:
        """A slide of (KEY, text, colour) rows, every word shown: the type gets smaller until it fits.
        Returns the frame and whether it fitted."""
        for scale in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5):
            f_head, f_sub, f_key = font("Bold", 64), font("Bold", 40), font("SemiBold", int(26 * scale) + 2)
            f_text = font("Regular", int(36 * scale))
            ops, y = [(160, 0, head, f_head, INK)], 90
            for ln in wrap(sub, f_sub, W - 320):
                ops.append((160, y, ln, f_sub, ACCENT)); y += 56
            y += 48
            for key, text, colour in rows:
                ops.append((160, y + 4, key, f_key, MUTED))
                for ln in wrap(text, f_text, W - 400 - 160):
                    ops.append((400, y, ln, f_text, colour)); y += int(48 * scale)
                y += int((34 if key == "CHANGED" else 10) * scale)
            if y <= H - 100:
                break
        fits = y <= H - 100
        top = max(50, (H - y) // 2) if fits else 50
        frame = np.empty((H, W, 3), np.uint8)
        frame[:] = bgr(BG)
        paste(frame, text_layer(W, H, lambda d: [d.text((x, top + yy), s, font=f, fill=rgba(c))
                                                 for x, yy, s, f, c in ops]), 0, 0)
        return frame, fits

    def look_back_slides(self) -> list[tuple[np.ndarray, float]]:
        """The last page: what the run taught and what was changed because of it (operator, 2026-12-03), each as a
        LEARNED / CHANGED pair. As many pairs on a page as fit whole; each page stays up long enough to read."""
        items = self.j["look_back"]
        if not items:
            return []
        for per_page in range(len(items), 0, -1):
            pages = [items[i:i + per_page] for i in range(0, len(items), per_page)]
            out = []
            for k, page in enumerate(pages):
                rows = [r for it in page for r in (("LEARNED", it["point"], INK), ("CHANGED", it["change"], NEW))
                        if oneline(r[1])]
                head = "Looking back" + (f" ({k + 1} of {len(pages)})" if len(pages) > 1 else "")
                frame, fits = self.keyed_slide(head, "What the run taught, and what was changed because of it", rows)
                words = sum(len(r[1].split()) for r in rows)
                out.append((frame, fits, max(RESULT_S, min(30.0, 2.0 + words / 3.0))))
            if all(f for _, f, _ in out) or per_page == 1:
                return [(frame, secs) for frame, _, secs in out]
        return []

    # ---- cover
    def cover(self, t: float) -> np.ndarray:
        """The title and the cover cameras at t: the first big on the right, the second small at the bottom left."""
        j = self.j
        frame = np.empty((H, W, 3), np.uint8)
        frame[:] = bgr(BG)
        cams = j["cover_cameras"][:2]
        bx, by, bw, bh = W - 60 - 1000, 60, 1000, 750
        sx, sw, sh = 60, 520, 390
        zoomed = j.get("cover_zoom")
        if zoomed:                                  # the decisive moment, zoomed; the whole view small (2026-12-03)
            cams = [cams[0], cams[0]]
        small = len(cams) > 1
        ox, ybottom = bx, by + bh                           # where the caption under the big picture goes
        for k, cam in enumerate(cams):
            got = self.cams[cam].at(t)
            if got is not None:
                self.cover_last[cam] = got[1]
            img = self.cover_last.get(cam)                  # a short gap in a recording keeps the last picture
            x, y, w, h = (bx, by, bw, bh) if k == 0 else (sx, H - 60 - sh, sw, sh)
            if img is None:
                frame[y:y + h, x:x + w] = bgr(PANEL)
                continue
            part = None
            if zoomed and k == 0:
                img, _ = zoom(img, zoomed, w / h)
            elif zoomed:
                _, part = zoom(img, zoomed, bw / bh)
                scale = min(w / img.shape[1], h / img.shape[0])
            img = fit(img, w, h)
            ih, iw = img.shape[:2]
            px = x + (w - iw) // 2 if k == 0 else x
            py = y if k == 0 else y + h - ih
            frame[py:py + ih, px:px + iw] = img
            if part is not None:                    # where the big picture is, on the whole view
                l, t_, pw, ph = (int(v * scale) for v in part)
                cv2.rectangle(frame, (px + l, py + t_), (px + l + pw, py + t_ + ph), bgr(NEW), 3)
            if k == 0:
                ox, ybottom = px, py + ih
        paste(frame, self.memo("covertext", small, lambda: self._cover_text(bx - 60 - 60, small)), 60, 60)
        sec = int(t)
        f = font("Medium", 19)

        def caption():
            near = [e for e in j["events"].between(sec - 30, sec + 30)]
            what = oneline(min(near, key=lambda e: abs(e["t"] - sec))["text"]) if near else ""
            name = j["camera_names"][cams[0]]
            text = f"{self.el(sec)} — {what} ({name})" if what else f"{self.el(sec)} — {name}"
            lines = wrap(text, f, bw)                 # the whole caption, on as many lines as it takes
            return text_layer(bw, 8 + 26 * len(lines), lambda d: [d.text((0, 6 + 26 * k), ln, font=f, fill=rgba(NEW))
                                                                for k, ln in enumerate(lines)])
        paste(frame, self.memo("covercap", sec, caption), ox, ybottom + 6)
        if small:
            label = (f"{j['camera_names'][cams[1]]}, the whole view" if zoomed
                     else f"{j['camera_names'][cams[1]]}, same moment")
            paste(frame, self.memo("coversmall", None, lambda: text_layer(sw + 40, 34, lambda d: d.text(
                (0, 4), label, font=f, fill=rgba(MUTED)))), 60, H - 60 - sh - 34)
        return frame

    def _cover_text(self, width: int, small: bool):
        j = self.j
        n = len(j["cameras"])
        cams = (NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else str(n)) + (" camera" if n == 1 else " cameras")
        if j["images"].items:
            cams += " and every analysis image the agent made"
        minutes = max(1, round((j["end"] - j["start"]) / 60))
        meta = [x for x in (" · ".join(x for x in (j["subtitle"], f"a {minutes}-minute run") if x), cams,
                            self.cover_note) if x]
        limit = (H - 60 - 390 - 34 - 30 - 60) if small else (H - 120)
        for scale in (1.0, 0.9, 0.8, 0.7, 0.6):
            f_t, f_s, f_m = font("Bold", int(48 * scale)), font("Regular", int(28 * scale)), font("Regular",
                                                                                                    int(24 * scale))
            ops, y = [], 0
            for ln in wrap(j["title"], f_t, width, max_lines=3):
                ops.append((y, ln, f_t, INK)); y += int(60 * scale)
            y += int(40 * scale)
            for para in j["summary"]:
                for ln in wrap(para, f_s, width):
                    ops.append((y, ln, f_s, INK)); y += int(38 * scale)
                y += int(8 * scale)
            y += int(18 * scale)
            for item in meta:
                for ln in wrap(item, f_m, width):
                    ops.append((y, ln, f_m, MUTED)); y += int(34 * scale)
            if y <= limit:
                break
        ops = [o for o in ops if o[0] + o[2].size <= limit]
        return text_layer(width, limit + 10, lambda d: [d.text((0, yy), s, font=f, fill=rgba(c))
                                                        for yy, s, f, c in ops])


# ---------------------------------------------------------------- render
def render(job: dict, out_dir: Path, preview_s: float | None = None) -> dict:
    """Write out_dir/video.mp4 and out_dir/cover.png for one job (see the module docstring); with preview_s, only
    the first preview_s seconds of the video. Returns {"video", "cover", "duration_s", "frames"}."""
    job = normalize(job)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    video, cover_png = out_dir / "video.mp4", out_dir / "cover.png"
    fps, speed = job["fps"], job["speed"]
    threads = cv2.getNumThreads()
    cv2.setNumThreads(1)
    try:
        r = Renderer(job)
        print(json.dumps({"stretches": len(r.spans), "kept_s": round(sum(b - a for a, b in r.spans)),
                          "of_s": round(job["end"] - job["start"]), "run_video_s": round(r.n_frames() / fps)}),
              file=sys.stderr, flush=True)
        cv2.imwrite(str(cover_png), r.cover(job["cover_t"]))
        enc = Encoder(video, fps, None if preview_s is None else max(1, int(round(preview_s * fps))))
        try:
            try:
                n = int(round(COVER_S * fps))
                for k in range(n):
                    enc.emit(r.cover(job["cover_t"] + (k - n // 2) * speed / fps))
                shown, report, before = -1, time.monotonic(), None
                for i, t in enumerate(r.times()):
                    ch = r.chapter_at(t)
                    if ch != shown:
                        for k in r.slides_due(shown, ch):    # a chapter with nothing to show still has its slide
                            enc.emit(r.chapter_slide(k), SLIDE_S)
                        shown = ch
                    for event in r.crosses(t - speed / fps if before is None else before, t):
                        enc.emit(r.frame(event["t"], hold=event), event_seconds(event.get("text")))   # the video waits
                    before = t
                    enc.emit(r.frame(t))
                    if time.monotonic() - report > 30:
                        report = time.monotonic()
                        print(f"taskvideo: {r.el(t)}  frame {i}", file=sys.stderr, flush=True)
                for k in r.slides_due(shown, len(job["chapters"]) - 1):
                    enc.emit(r.chapter_slide(k), SLIDE_S)
                for page, seconds in r.result_slides():  # the run's own words, whole: one slide or several
                    enc.emit(page, seconds)
                for page, seconds in r.look_back_slides():   # the last page: lessons and what they changed
                    enc.emit(page, seconds)
            except _Full:
                pass
            enc.close()
        except BaseException:
            enc.abort()
            raise
    finally:
        cv2.setNumThreads(threads)
    return {"video": str(video), "cover": str(cover_png), "duration_s": round(enc.frames / fps, 3),
            "frames": enc.frames}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Chaptered video of one robot task from a job description.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("render", help="render a job into out_dir/video.mp4 and out_dir/cover.png")
    rp.add_argument("job", type=Path)
    rp.add_argument("out_dir", type=Path)
    rp.add_argument("--preview-s", type=float, default=None, help="render only the first N seconds of the video")
    a = ap.parse_args(argv)
    os.nice(10)                                           # the renderer itself must not starve the arms either
    t0 = time.monotonic()
    out = render(load_job(a.job), a.out_dir, a.preview_s)
    wall = time.monotonic() - t0
    out["wall_s"] = round(wall, 1)
    out["wall_s_per_video_s"] = round(wall / max(out["duration_s"], 1e-9), 2)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
