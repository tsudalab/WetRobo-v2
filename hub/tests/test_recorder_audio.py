"""The wrist microphones (hub/recorder.py): which card is whose, what is kept (only around the arm's own moves and
grips), and that a lease starts and ends its recording. No microphone, no arm: a fake recorder command and a fake
sysfs tree."""
import json
import os
import sys
import time

import numpy as np

from hub import recorder


def test_the_microphone_is_the_card_on_the_same_usb_device_as_the_camera_the_broker_opened(tmp_path, monkeypatch):
    usb = tmp_path / "devices" / "usb1" / "1-1" / "1-1.4"
    for iface in ("1-1.4:1.0", "1-1.4:1.2"):
        (usb / iface).mkdir(parents=True)
    other = tmp_path / "devices" / "usb1" / "1-1" / "1-1.1" / "1-1.1:1.2"
    other.mkdir(parents=True)
    sysfs = tmp_path / "sys"
    (sysfs / "class" / "video4linux" / "video9").mkdir(parents=True)
    os.symlink(usb / "1-1.4:1.0", sysfs / "class" / "video4linux" / "video9" / "device")
    for card, target in (("card3", other), ("card7", usb / "1-1.4:1.2")):
        (sysfs / "class" / "sound" / card).mkdir(parents=True)
        os.symlink(target, sysfs / "class" / "sound" / card / "device")
    asound = tmp_path / "asound"
    for card, cid in (("card3", "Webcam_1"), ("card7", "Webcam_3")):
        (asound / card).mkdir(parents=True)
        (asound / card / "id").write_text(cid + "\n")
    frames = tmp_path / "frames"
    frames.mkdir()
    (frames / "modx.json").write_text(json.dumps({"device": "/dev/video9"}))
    from hub import registry
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {"uvc:x": {"name": "modx", "wrist_of": "armx"},
                                                                  "uvc:y": {"name": "front"}}})
    assert recorder.mic_for("armx", frames, sysfs, asound) == "plughw:CARD=Webcam_3,DEV=0"
    assert recorder.mic_for("army", frames, sysfs, asound) is None              # no wrist camera


def _motion(dir_, name, first_s, last_s):
    path = dir_ / name
    path.write_text(json.dumps({"phase": "step", "unix_s": first_s}) + "\n" + json.dumps({"unix_s": last_s}) + "\n")
    os.utime(path, (last_s, last_s))


def test_only_the_arms_own_moves_and_grips_are_kept_widened_and_merged(tmp_path):
    motion = tmp_path / "motion"
    motion.mkdir()
    _motion(motion, "armx-100.0", 100.0, 105.0)
    _motion(motion, "armx-contact-123.jsonl", 200.0, 203.0)
    _motion(motion, "armx-50.0", 50.0, 60.0)                                     # before the recording
    _motion(motion, "army-100.0", 100.0, 150.0)                                 # another arm
    grips = tmp_path / "grips.jsonl"
    grips.write_text("\n".join(json.dumps(g) for g in (
        {"arm": "armx", "began_s": 204.5, "unix_s": 206.0},                    # joins the move before it
        {"arm": "armx", "began_s": 300.0, "unix_s": 301.0},
        {"arm": "army", "began_s": 350.0, "unix_s": 351.0})) + "\n")
    got = recorder.event_windows("armx", 90.0, 400.0, motion, grips)
    assert got == [(99.0, 107.0), (199.0, 208.0), (299.0, 303.0)]
    samples = np.ones(48000 * 10, np.int16)
    kept, kept_s = recorder.keep_only(samples, 48000, 0.0, [(1.0, 2.5), (8.0, 20.0)])
    assert kept_s == 3.5 and kept[:48000].sum() == 0 and kept[48000:120000].all()          # 1-2.5 s kept
    assert kept[120000:384000].sum() == 0 and kept[384000:].all()                          # 2.5-8 s silent, 8-10 s kept


def test_a_lease_records_the_wrist_microphone_and_keeps_only_its_moves_as_flac(tmp_path, monkeypatch):
    motion = tmp_path / "motion"
    motion.mkdir()
    start = time.time() - 10.0                    # the lease began 10 s ago; its one move was 1-2 s into it
    _motion(motion, "armx-1.0", start + 1.0, start + 2.0)
    monkeypatch.setattr(recorder, "MOTION", motion)
    monkeypatch.setattr(recorder, "GRIPS", tmp_path / "no-grips.jsonl")
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    out = tmp_path / "recordings"
    day = time.strftime("%Y%m%d", time.localtime(start))
    raw = out / day / f".{time.strftime('%H%M%S', time.localtime(start))}-armx-mic.raw"
    write = ("import sys, time\nopen(sys.argv[1], 'wb').write(b'\\x10\\x00' * 48000 * 6)\ntime.sleep(30)\n")
    mic = recorder.MicSegment("armx", "fake", start, out, command=[sys.executable, "-c", write, str(raw)])
    for _ in range(50):
        if raw.is_file() and raw.stat().st_size >= 48000 * 12:
            break
        time.sleep(0.1)
    rec = mic.close(wait=True)
    assert rec["mic"] == "armx" and rec["windows"] == 1 and abs(rec["kept_s"] - 4.0) < 0.05   # 1-1 s .. 2+2 s
    assert (tmp_path / rec["audio"]).is_file() and not raw.exists()
    assert json.loads((out / "index.jsonl").read_text().splitlines()[-1])["audio"] == rec["audio"]


def test_the_recorder_starts_a_microphone_with_a_lease_and_stops_it_when_the_lease_ends(tmp_path):
    started, closed = [], []

    class FakeMic:
        def __init__(self, arm, device, start_s, out):
            self.arm, self.start_s = arm, start_s
            started.append((arm, device))

        def note(self, leases):
            pass

        def close(self, wait=False):
            closed.append(self.arm)

    leases = [{"arm": "arm1", "holder": "a", "purpose": "p"}, {"arm": "arm9", "holder": "a", "purpose": "p"}]
    rec = recorder.Recorder(frames=tmp_path, out=tmp_path, cameras=lambda: [], leased=lambda: leases,
                            free_gb=lambda: 100.0, audio=True, bench=False,
                            mic_device=lambda arm: "plughw:CARD=X,DEV=0" if arm == "arm1" else None)
    original = recorder.MicSegment
    recorder.MicSegment = FakeMic
    try:
        rec.tick(now=1000.0)
        assert started == [("arm1", "plughw:CARD=X,DEV=0")] and set(rec.mics) == {"arm1"}   # arm9 has no microphone
        rec.tick(now=1001.0)
        assert len(started) == 1                                                      # one recording per lease
        leases.clear()
        rec.tick(now=1002.0)
        assert closed == ["arm1"] and not rec.mics
    finally:
        recorder.MicSegment = original


def test_a_bench_microphone_records_once_while_any_arm_is_leased_and_no_wrist_microphone_is_opened(tmp_path):
    """firstbench, 2026-12-11: the wrist modules have no microphone; the PC's own records for the whole bench."""
    started, closed, asked = [], [], []

    class FakeMic:
        def __init__(self, arm, device, start_s, out, arms=None):
            self.arm, self.start_s, self.arms = arm, start_s, arms
            started.append((arm, device, arms is not None))

        def note(self, leases):
            self.arms.update(l["arm"] for l in leases)

        def close(self, wait=False):
            closed.append((self.arm, sorted(self.arms)))

    leases = [{"arm": "arm1", "holder": "a", "purpose": "p"}, {"arm": "arm4", "holder": "b", "purpose": "q"}]
    rec = recorder.Recorder(frames=tmp_path, out=tmp_path, cameras=lambda: [], leased=lambda: leases,
                            free_gb=lambda: 100.0, audio=True, bench={"name": "pc", "device": "plughw:CARD=pc,DEV=6"},
                            mic_device=lambda arm: asked.append(arm))
    original = recorder.MicSegment
    recorder.MicSegment = FakeMic
    try:
        rec.tick(now=1000.0)
        assert started == [("pc", "plughw:CARD=pc,DEV=6", True)] and asked == []       # one, and no wrist mic
        assert rec.mics["pc"].arms == {"arm1", "arm4"}
        del leases[0]
        rec.tick(now=1001.0)
        assert len(started) == 1 and not closed                                         # one arm still leased
        leases.clear()
        rec.tick(now=1002.0)
        assert closed == [("pc", ["arm1", "arm4"])] and not rec.mics
    finally:
        recorder.MicSegment = original


def test_a_bench_microphone_keeps_the_moves_of_every_arm_leased_while_it_recorded(tmp_path, monkeypatch):
    motion = tmp_path / "motion"
    motion.mkdir()
    start = time.time() - 12.0
    _motion(motion, "armx-1.0", start + 1.0, start + 2.0)                        # kept 0-4 s
    _motion(motion, "army-6.0", start + 6.0, start + 6.5)                        # kept 5-8.5 s
    _motion(motion, "armz-3.0", start + 3.0, start + 3.5)                        # never leased: not kept
    monkeypatch.setattr(recorder, "MOTION", motion)
    monkeypatch.setattr(recorder, "GRIPS", tmp_path / "no-grips.jsonl")
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    out = tmp_path / "recordings"
    day = time.strftime("%Y%m%d", time.localtime(start))
    raw = out / day / f".{time.strftime('%H%M%S', time.localtime(start))}-pc-mic.raw"
    write = ("import sys, time\nopen(sys.argv[1], 'wb').write(b'\\x10\\x00' * 48000 * 10)\ntime.sleep(30)\n")
    mic = recorder.MicSegment("pc", "fake", start, out, command=[sys.executable, "-c", write, str(raw)], arms=set())
    mic.note([{"arm": "armx", "holder": "a", "purpose": "p"}])
    mic.note([{"arm": "army", "holder": "b", "purpose": "q"}])
    for _ in range(50):
        if raw.is_file() and raw.stat().st_size >= 48000 * 20:
            break
        time.sleep(0.1)
    rec = mic.close(wait=True)
    assert rec["mic"] == "pc" and rec["arms"] == ["armx", "army"] and rec["windows"] == 2
    assert abs(rec["kept_s"] - 7.5) < 0.05 and (tmp_path / rec["audio"]).name.endswith("-pc-mic.flac")
