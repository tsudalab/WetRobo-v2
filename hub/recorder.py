"""Record every live camera while an arm is leased, so a whole session can be shown later.

clips.py keeps only the last few minutes before an event; a sample cycle on the microscope can
take longer than that, and a success worth showing needs its beginning too (operator, partnerlab,
2026-11-07: "record on this PC too, so successful runs can be used as video later"). On a bench whose
site/registry/site.json says "record_sessions": true, the supervisor runs this: while any arm is
leased (and for IDLE_TAIL_S after) — or all the time with "record_sessions": "always", for a
bench with one robot where leases say little (partnerlab, operator 2026-11-07) — each camera's newest frame is appended
to an mp4 at the broker's rate, in segments of SEGMENT_S. The frame is the display frame (state/frames/<name>.jpg,
turned for people and shrunk for the monitor page), or, for the cameras the site names in "record_full_frames", the
camera's own full picture (state/frames/<name>.analysis.jpg) turned the same way. Operator, firstbench, 2026-12-17, under
a video cut from the head camera: "can the picture not be better?" - it could not: the recording held the 640 x 480
display frame of a camera that gives 960 x 720, and a part of it the size of a tray was 192 x 144 pixels. Full
pictures about double a recording, so the site says which cameras are worth it (the ones task videos are cut from).

    state/recordings/<date>/<HHMMSS>-<camera>.mp4    + .frames.jsonl (unix_s of every frame)
    state/recordings/index.jsonl                      one line per segment: camera, start, end,
                                                      frames, and the leases seen (holder, purpose)

Only the cameras that see a leased arm are recorded — those with a calibration for it (hub/vision.py
calibrated_arms); an arm no camera is calibrated for has every camera recorded, and so does "always". firstbench,
2026-12-02: twelve cameras on one machine, and a video of a task needs the two that watch its table.

Sound (site.json "record_audio": true; operator, firstbench, 2026-12-11: 「2も取ってよい」): while an arm is leased,
the microphone in its wrist camera (the same USB device as the camera its broker opened) is recorded to a
temporary raw file. When the segment closes, only the stretches around that arm's own moves and grips are kept
(state/motion, state/grips.jsonl; AUDIO_BEFORE_S before, AUDIO_AFTER_S after); everything else is silenced, so
what people say near the bench between moves is not kept, and the file still lines up with the videos:

    state/recordings/<date>/<HHMMSS>-<arm>-mic.flac   + a line in index.jsonl with "mic", start, end, kept_s

The raw recording is deleted once the FLAC is written. Contact sounds (a tap, a tube seating, a thread letting go)
are what this is for; nothing here judges them.

A bench microphone instead (site.json "audio_mic": {"name", "device"}): one microphone for the whole bench, recorded
while any arm is leased, keeping the stretches around every leased arm's moves and grips; the wrist cameras' are then
not opened. firstbench, 2026-12-11: its wrist camera modules have a sound card but no microphone (arm4's own fingers
closing next to it did not register; only the camera's electrical click every turn), while the PC's built-in one
heard every finger open and close, 20 dB over the room in 3-12 kHz; the operator agreed to record it although it
also hears the room (「はい」):

    state/recordings/<date>/<HHMMSS>-<name>-mic.flac   + a line with "mic": <name>, "arms": [the leased arms]

Successes are found afterwards from state/outcomes.jsonl and the session transcripts by time; hub/videos.py makes
the videos. Recording pauses below MIN_FREE_GB free (site.json "record_min_free_gb" overrides it: firstbench has a
small disk, and hub/offload.py moves recordings to the archive after a day); nothing is deleted here.

    python3 hub/recorder.py --watch
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FRAMES = ROOT / "state" / "frames"
OUT = ROOT / "state" / "recordings"
HZ = 4.0
SEGMENT_S = 1800.0
IDLE_TAIL_S = 60.0
MIN_FREE_GB = 20.0
FRESH_S = 2.0
MOTION = ROOT / "state" / "motion"
GRIPS = ROOT / "state" / "grips.jsonl"
AUDIO_RATE = 48000
AUDIO_BEFORE_S = 1.0      # kept before a move or a grip of the arm ...
AUDIO_AFTER_S = 2.0       # ... and after it (a tube settling, a cap letting go)
AUDIO_CHECK_S = 30.0      # site.json "record_audio" is read again this often: turning it on or off needs no restart


def camera_names() -> list[str]:
    from hub import registry
    return sorted({cfg["name"] for cfg in registry.devices()["cameras"].values()})


def _tables() -> dict[str, str]:
    out = {}
    for path in (ROOT / "site" / "arms").glob("*.json"):
        try:
            out[path.stem] = json.loads(path.read_text()).get("table") or ""
        except (OSError, ValueError):
            pass
    return out


def full_frames():
    """site.json "record_full_frames": the cameras recorded at their own full size - a list of names, or true for
    every camera. Without it none: the display frame, as before."""
    try:
        value = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("record_full_frames")
    except (OSError, ValueError):
        return set()
    return True if value is True else set(value) if isinstance(value, list) else set()


def full_frame(frames: Path, meta: dict):
    """The camera's own full picture, turned the way the display frame is (None when there is none to read)."""
    import cv2
    import numpy as np
    name = meta.get("analysis_frame")
    if not name:
        return None
    try:
        image = cv2.imdecode(np.frombuffer((frames / name).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None
    turn = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(
        int(meta.get("display_rotated_cw_deg") or 0) % 360)
    if image is not None and turn is not None:
        image = cv2.rotate(image, turn)
    if image is not None and (image.shape[0] % 2 or image.shape[1] % 2):     # the encoder wants even sides
        image = image[:image.shape[0] // 2 * 2, :image.shape[1] // 2 * 2]
    return image


def cameras_for(leases: list[dict]) -> list[str]:
    """The cameras that see the leased arms: those calibrated for one of them; for an arm none is calibrated for,
    those calibrated for another arm on its table (site/arms/<arm>.json "table"); all of them only when neither
    helps (firstbench, 2026-12-02: arm2 has no calibrated camera, and recording all twelve cameras for it would load
    the machine while another table works)."""
    from hub import vision
    every = camera_names()
    calibrated: dict[str, set] = {}
    for cam in every:
        for arm in vision.calibrated_arms(cam):
            calibrated.setdefault(arm, set()).add(cam)
    tables = _tables()
    from hub import registry
    seeing = registry.camera_tables()
    chosen: set = set()
    for arm in {l["arm"] for l in leases}:
        cams = set(calibrated.get(arm, set()))
        if not cams and tables.get(arm):
            cams = set().union(*(calibrated.get(a, set()) for a, t in tables.items() if t == tables[arm] and a != arm))
        # and every other camera whose picture covers the arm's table: looking needs no calibration (2026-12-02);
        # where the table has a default set (devices.json "table_cameras"), that set instead (2026-12-07)
        default = registry.table_cameras(tables.get(arm)) if tables.get(arm) else None
        if default:
            cams = {c for c in cams if c in default} | {c for c in default if c in every}
        else:
            cams |= {c for c, seen in seeing.items() if tables.get(arm) in seen and c in every}
        if not cams:
            return every
        chosen |= cams
    return sorted(chosen)


def min_free_gb() -> float:
    try:
        return float(json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("record_min_free_gb", MIN_FREE_GB))
    except (OSError, ValueError, TypeError):
        return MIN_FREE_GB


def leases_now() -> list[dict]:
    from hub import leases
    try:
        return [{"arm": arm, "holder": l.get("holder"), "purpose": l.get("purpose")}
                for arm, l in leases.all_leases().items()]                  # {arm: lease}
    except Exception:                                   # noqa: BLE001 - unknown is not leased
        return []


def _site() -> dict:
    try:
        return json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    except (OSError, ValueError):
        return {}


def record_audio() -> bool:
    return bool(_site().get("record_audio"))


def bench_mic() -> dict | None:
    """site.json "audio_mic": the one microphone recorded for the whole bench ({"name", "device"}), or None for the
    wrist cameras' own."""
    mic = _site().get("audio_mic")
    return mic if isinstance(mic, dict) and mic.get("name") and mic.get("device") else None


def _usb_device(sys_path) -> str:
    """The USB device a sysfs path belongs to: an interface (.../1-1.4.2.1/1-1.4.2.1:1.0) gives its device."""
    p = Path(os.path.realpath(str(sys_path)))
    return str(p.parent if ":" in p.name else p)


def mic_for(arm: str, frames: Path = FRAMES, sysfs: Path = Path("/sys"), asound: Path = Path("/proc/asound")) -> str | None:
    """The ALSA device of the microphone in this arm's wrist camera: the sound card on the same USB device as the
    camera its broker opened (state/frames/<camera>.json "device"). None when the arm has no wrist camera or the
    camera has no microphone. firstbench's four wrist cameras are one model without a serial number, so the camera's
    own device, not a by-id name, says which microphone is whose."""
    from hub import registry
    names = [cfg["name"] for cfg in registry.devices()["cameras"].values() if cfg.get("wrist_of") == arm]
    for name in names:
        try:
            device = json.loads((frames / f"{name}.json").read_text()).get("device")
        except (OSError, ValueError):
            device = None
        if not device:
            continue
        video = Path(os.path.realpath(device)).name                  # videoN
        usb = _usb_device(sysfs / "class" / "video4linux" / video / "device")
        for card in sorted((sysfs / "class" / "sound").glob("card*")):
            if (card / "device").exists() and _usb_device(card / "device") == usb:
                try:
                    return f"plughw:CARD={(asound / card.name / 'id').read_text().strip()},DEV=0"
                except OSError:
                    return None
    return None


def event_windows(arm: str, start_s: float, end_s: float, motion: Path = MOTION, grips: Path = GRIPS) -> list:
    """When this arm moved or closed/opened its gripper between start_s and end_s, widened by AUDIO_BEFORE_S and
    AUDIO_AFTER_S and merged: [(from_s, to_s), ...]. A move is its motion record's first line to the file's last write."""
    spans = []
    try:
        records = list(motion.glob(f"{arm}-*"))
    except OSError:
        records = []
    for path in records:
        try:
            last = path.stat().st_mtime
            if last < start_s - AUDIO_AFTER_S:
                continue
            with path.open() as f:
                first = float(json.loads(f.readline()).get("unix_s"))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if first <= end_s + AUDIO_BEFORE_S:
            spans.append((first, last))
    try:
        for line in grips.read_text().splitlines()[-400:]:
            try:
                g = json.loads(line)
            except ValueError:
                continue
            if g.get("arm") == arm and g.get("unix_s") is not None:
                spans.append((float(g.get("began_s") or g["unix_s"]), float(g["unix_s"])))
    except OSError:
        pass
    merged = []
    for a, b in sorted((a - AUDIO_BEFORE_S, b + AUDIO_AFTER_S) for a, b in spans):
        a, b = max(a, start_s), min(b, end_s)
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def windows_for(arms, start_s: float, end_s: float, motion: Path = MOTION, grips: Path = GRIPS) -> list:
    """event_windows of several arms, merged: what a bench microphone keeps."""
    merged = []
    for a, b in sorted(w for arm in arms for w in event_windows(arm, start_s, end_s, motion, grips)):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def keep_only(samples, rate: int, start_s: float, windows: list):
    """The samples with everything outside the windows set to silence, and how many seconds were kept."""
    import numpy as np
    keep = np.zeros(len(samples), bool)
    for a, b in windows:
        i0, i1 = max(0, int((a - start_s) * rate)), min(len(samples), int((b - start_s) * rate))
        if i1 > i0:
            keep[i0:i1] = True
    out = samples.copy()
    out[~keep] = 0
    return out, float(keep.sum()) / rate


class MicSegment:
    """One leased arm's wrist microphone: recorded whole to a temporary raw file, kept only around the arm's own moves and
    grips (the rest silenced) as FLAC when the segment closes. With `arms` (a set, filled by note()), a bench
    microphone named `arm`: it keeps the moves and grips of every arm leased while it records."""

    def __init__(self, arm: str, device: str, start_s: float, out: Path, command: list | None = None,
                 arms: set | None = None):
        self.arm, self.device, self.start_s, self.out = arm, device, start_s, out
        self.bench = arms is not None
        self.arms = set(arms) if self.bench else {arm}
        day = time.strftime("%Y%m%d", time.localtime(start_s))
        stem = f"{time.strftime('%H%M%S', time.localtime(start_s))}-{arm}-mic"
        (out / day).mkdir(parents=True, exist_ok=True)
        self.flac = out / day / f"{stem}.flac"
        self.raw = out / day / f".{stem}.raw"                        # the whole lease, 16-bit PCM: deleted at close
        self.leases: dict[tuple, dict] = {}
        self.proc = subprocess.Popen(command or ["arecord", "-q", "-D", device, "-f", "S16_LE", "-r", str(AUDIO_RATE),
                                                 "-c", "1", "-t", "raw", str(self.raw)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def note(self, leases: list[dict]) -> None:
        for l in leases:
            if self.bench or l["arm"] == self.arm:
                self.leases[(l["arm"], l["holder"], l["purpose"])] = l
                self.arms.add(l["arm"])

    def stop(self) -> float:
        end_s = time.time()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return end_s

    def finish(self, end_s: float, motion: Path | None = None, grips: Path | None = None) -> dict | None:
        """Silence all but the arm's moves and grips, write the FLAC, index it, delete the raw recording."""
        import numpy as np
        from hub import videotools
        motion, grips = motion or MOTION, grips or GRIPS
        try:
            data = self.raw.read_bytes()
            samples = np.frombuffer(data[:len(data) // 2 * 2], np.int16)
        except OSError:
            return None
        windows = windows_for(sorted(self.arms), self.start_s, end_s, motion, grips)
        kept, kept_s = keep_only(samples, AUDIO_RATE, self.start_s, windows)
        rec = None
        if kept_s > 0:
            run = subprocess.run([videotools.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(AUDIO_RATE),
                                  "-ac", "1", "-i", "-", "-c:a", "flac", str(self.flac)],
                                 input=kept.tobytes(), capture_output=True, timeout=600)
            if run.returncode != 0 or not self.flac.is_file():
                return None                                          # the raw recording stays for a second try
            audio = self.flac.relative_to(ROOT) if self.flac.is_relative_to(ROOT) else self.flac
            rec = {"mic": self.arm, "device": self.device, "audio": str(audio), "start_s": round(self.start_s, 3),
                   "end_s": round(end_s, 3), "rate": AUDIO_RATE, "kept_s": round(kept_s, 1), "windows": len(windows),
                   **({"arms": sorted(self.arms)} if self.bench else {}), "leases": list(self.leases.values())}
            with (self.out / "index.jsonl").open("a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.raw.unlink(missing_ok=True)
        return rec

    def close(self, wait: bool = False):
        end_s = self.stop()
        if wait:
            return self.finish(end_s)
        threading.Thread(target=self.finish, args=(end_s,), name=f"mic-{self.arm}").start()
        return None


class Segment:
    def __init__(self, camera: str, start_s: float, out: Path):
        self.camera, self.start_s, self.out = camera, start_s, out
        day = time.strftime("%Y%m%d", time.localtime(start_s))
        stem = f"{time.strftime('%H%M%S', time.localtime(start_s))}-{camera}"
        (out / day).mkdir(parents=True, exist_ok=True)
        self.video = out / day / f"{stem}.mp4"
        self.times = out / day / f"{stem}.frames.jsonl"
        self.writer = None
        self.size = None
        self.frames = 0
        self.last_frame_s = 0.0
        self.leases: dict[tuple, dict] = {}

    def add(self, image, frame_s: float, leases: list[dict]) -> bool:
        import cv2
        h, w = image.shape[:2]
        if self.writer is None:
            self.size = (w, h)
            self.writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*"mp4v"), HZ, self.size)
        if (w, h) != self.size:
            return False                               # a new size starts a new segment
        self.writer.write(image)
        with self.times.open("a") as f:
            f.write(json.dumps({"unix_s": round(frame_s, 3)}) + "\n")
        self.frames += 1
        self.last_frame_s = frame_s
        for l in leases:
            self.leases[(l["arm"], l["holder"], l["purpose"])] = l
        return True

    def close(self) -> dict | None:
        if self.writer is None:
            return None
        self.writer.release()
        video = self.video.relative_to(ROOT) if self.video.is_relative_to(ROOT) else self.video
        rec = {"camera": self.camera, "video": str(video), "start_s": round(self.start_s, 3),
               "end_s": round(self.last_frame_s, 3), "frames": self.frames, "leases": list(self.leases.values())}
        with (self.out / "index.jsonl").open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec


class Recorder:
    def __init__(self, frames: Path = FRAMES, out: Path = OUT, cameras=None, leased=None, free_gb=None,
                 always: bool = False, audio: bool | None = None, mic_device=None, bench=None, full=None):
        self.frames, self.out, self.always = frames, out, always
        self.cameras = cameras                          # None: the cameras that see the leased arms (cameras_for)
        self.leased = leased or leases_now
        self.free_gb = free_gb or (lambda: shutil.disk_usage(str(out.parent)).free / 1e9)
        self.segments: dict[str, Segment] = {}
        self.seen: dict[str, float] = {}
        self.active_until = 0.0
        self.audio_fixed = audio                         # None: follow site.json, read again every AUDIO_CHECK_S
        self.audio = record_audio() if audio is None else audio
        self.audio_checked = time.time()
        self.mic_device = mic_device or mic_for
        self.bench_fixed = bench                         # None: site.json "audio_mic"; False: the wrist cameras'
        self.bench = bench_mic() if bench is None else (bench or None)
        self.mics: dict[str, MicSegment] = {}
        self.full_fixed = full                           # None: site.json "record_full_frames", read again likewise
        self.full = full_frames() if full is None else full

    def tick(self, now: float | None = None) -> int:
        """One pass: add each live camera's new frame while recording; returns frames written."""
        import cv2
        import numpy as np
        now = time.time() if now is None else now
        leases = self.leased()
        if leases or self.always:
            self.active_until = now + IDLE_TAIL_S
        if now > self.active_until or self.free_gb() < min_free_gb():
            self.close_all()
            return 0
        if now - self.audio_checked > AUDIO_CHECK_S:
            if self.audio_fixed is None:
                self.audio = record_audio()
            if self.bench_fixed is None:
                self.bench = bench_mic()
            if self.full_fixed is None:
                self.full = full_frames()
            self.audio_checked = now
        if self.audio:
            self.tick_mics(leases, now)
        elif self.mics:
            for mic in self.mics.values():
                mic.close()
            self.mics.clear()
        written = 0
        if self.cameras is not None:
            cams = self.cameras()
        elif self.always or not leases:
            cams = camera_names()
        else:
            cams = cameras_for(leases)
        for cam in cams:
            meta_p, jpg = self.frames / f"{cam}.json", self.frames / f"{cam}.jpg"
            try:
                meta = json.loads(meta_p.read_text())
                frame_s = float(meta["unix_s"])
            except (OSError, ValueError, KeyError):
                continue
            if meta.get("error") or now - frame_s > FRESH_S or frame_s <= self.seen.get(cam, 0.0):
                continue
            image = full_frame(self.frames, meta) if self.full is True or cam in self.full else None
            if image is None:
                image = cv2.imdecode(np.frombuffer(jpg.read_bytes(), np.uint8), cv2.IMREAD_COLOR) if jpg.is_file() else None
            if image is None:
                continue
            seg = self.segments.get(cam)
            if seg is not None and (now - seg.start_s > SEGMENT_S):
                seg.close(); seg = None
            if seg is None:
                seg = self.segments[cam] = Segment(cam, now, self.out)
            if not seg.add(image, frame_s, leases):
                seg.close()
                seg = self.segments[cam] = Segment(cam, now, self.out)
                seg.add(image, frame_s, leases)
            self.seen[cam] = frame_s
            written += 1
        return written

    def tick_mics(self, leases: list[dict], now: float) -> None:
        """A leased arm's wrist microphone records from the lease's first tick to its end (or SEGMENT_S); with a bench
        microphone, that one records while any arm is leased, and no wrist microphone is opened."""
        leased = {l["arm"] for l in leases}
        bench = self.bench
        wanted = ({bench["name"]} if leased else set()) if bench else leased
        for key, mic in list(self.mics.items()):
            if key not in wanted or now - mic.start_s > SEGMENT_S:
                mic.close()
                del self.mics[key]
        for key in sorted(wanted - set(self.mics)):
            device = bench["device"] if bench else self.mic_device(key)
            if device:
                try:
                    self.mics[key] = MicSegment(key, device, now, self.out, **({"arms": set()} if bench else {}))
                except OSError:
                    continue
        for mic in self.mics.values():
            mic.note(leases)

    def close_all(self) -> None:
        for seg in self.segments.values():
            seg.close()
        self.segments.clear()
        for mic in self.mics.values():
            mic.close()
        self.mics.clear()


def watch() -> None:
    try:
        mode = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("record_sessions")
    except (OSError, ValueError):
        mode = None
    rec = Recorder(always=(mode == "always"))
    import signal
    # the supervisor stops children with SIGTERM: close the open videos (an mp4 without its end
    # cannot be played) and index them, as on any other exit
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    try:
        while True:
            rec.tick()
            time.sleep(1.0 / HZ / 2)
    finally:
        rec.close_all()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", action="store_true")
    if ap.parse_args().watch:
        watch()
