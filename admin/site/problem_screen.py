"""Firstbench's external monitor shows only what is going wrong right now.

Operator, 2026-11-26: "can every ordinary screen stay on the firstbench PC, and the monitor show only the problems
happening now?"

    python admin/site/problem_screen.py --arrange    # laptop screen primary, windows moved onto it, then the board
    python admin/site/problem_screen.py              # the board only

The board is a borderless full-screen window on the connected output that is not the laptop's own
panel (eDP). It reads the hub page's /status.json and the arms' gripper feedback (CAN 0x2A8; reading
only, nothing is sent) every 20 s and lists only what is wrong, in Japanese on the left half and in English
on the right half, light on a black ground (operator, 2026-12-01: "make this black, Japanese on the left and English
on the right", to save power):
  - a stopped arm program (site/arms/<arm>.json "_status": "placeholder ..."), an arm that does not answer,
    a CAN adapter that is missing or down;
  - a gripper whose feedback is all zeros (nothing heard from it);
  - a camera that is not plugged in or whose picture stopped;
  - a camera that has moved, fallen over or been covered (hub/camview.py: two checks in a row, minutes apart);
  - something that has fallen, been dropped or knocked over, until it is put back (hub/fallen.py: an arm's hand
    that lost what it held, or what an agent or a person reported; operator, 2026-12-07: "not only cameras and
    such, but also things that have fallen");
  - disk space below the hub's warning level;
  - the hub page not answering.
Each line says since when it has been seen. With nothing wrong it says so. Display only: it changes
nothing on the robot or the hub.

The pages turn every PAGE_S: the problems, every camera, then one page per Codex session of this account at work
(operator, 2026-12-15: "each Codex's actual chat, in real time, about 10 s each") - what it says, what it was told,
what it asks, and below that the code it runs and what came back, newest at the bottom; at the right the newest
picture it was shown.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATUS_URL = "http://127.0.0.1:8090/status.json"
CAMS_URL = "http://127.0.0.1:8090/cams.json"
FRAME_URL = "http://127.0.0.1:8090/frame/{}.jpg"
# Operator, 2026-12-15: the monitor alternates, the whole screen at a time - what is going wrong for PAGE_S,
# scrolling slowly so that every problem is shown, then every camera at once for PAGE_S - and again. 57 problems
# were open that afternoon, more than any readable scroll gets through in 10 s, so the list scrolls at a pace that
# can be read and the next turn carries on where the last one stopped, back to the top after the end.
PAGE_S = 10.0
SCROLL_PX_S = 150             # at a 1440-pixel-high monitor; scaled to the one plugged in
SCROLL_PAUSE_S = 1.0          # a still moment at the top before scrolling, so the first lines can be read
GRID_COLS = 3                 # per table: each table's six cameras are 3 x 2
# Operator, 2026-12-15: on the camera page, the left table's cameras on the left and the right table's on the
# right. Which table a camera sees is the hub's own record (site devices: hub.registry.camera_tables). Two
# cameras are on neither list: laptop sees both tables and goes with the left; microscope sees none in the
# record but hangs on the right table's microscope, and goes with the right.
SIDES = (("left", "左テーブル  left table"), ("right", "右テーブル  right table"))
HOME_OF = {"laptop": "left", "microscope": "right"}
CAM_REFRESH_MS = 900
# Operator, 2026-12-15: "each Codex's actual chat, in real time, about 10 s each". After the cameras, one page per
# Codex session of this account that wrote in the last CHAT_LIVE_S: what it says, the code it runs and what came
# back, read from its own record (~/.codex/sessions/.../rollout-*.jsonl, appended as it goes). Members' sessions run
# under their own accounts and are not readable here.
CODEX_SESSIONS = Path.home() / ".codex" / "sessions"
CHAT_LIVE_S = 300
CHAT_TAIL_BYTES = 6_000_000
CHAT_REFRESH_S = 2.0
CHAT_KEEP = 80                # entries kept per session; the newest fill the page from the bottom
PERIOD_S = 20
FONT = "Noto Sans Mono CJK JP"
COLORS = {"bg": "#000000", "ink": "#e8e9ea", "muted": "#8f959c", "bad": "#ff5f56", "ok": "#4ec08a",
          "rule": "#2a2e33", "told": "#7cc4ff", "ask": "#ffb454", "dim": "#666c73"}   # a black ground; the light version is in git history
WORDS = {"ja": {"title": "いま起きている問題", "checked": "確認 {}", "checking": "確認中…", "none": "問題なし",
                "since": "{} から"},
         "en": {"title": "Problems right now", "checked": "checked {}", "checking": "checking…",
                "none": "No problems", "since": "since {}"}}


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("text"))


def _one_line(text: str, limit: int) -> str:
    # The page hangs on a wall: a lease token or key in a command or its output is not shown (long hex or base64
    # runs, and whatever follows token= / key= / Bearer).
    text = re.sub(r"(?i)\b(token|key|secret|password|bearer)(\W{1,4})[A-Za-z0-9_\-\.]{8,}", r"\1\2<hidden>", str(text))
    text = re.sub(r"\b[0-9a-fA-F]{24,}\b", "<hidden>", text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _plain(text: str) -> str:
    """Markdown as read on a wall: a link is its words (the monitor is in the room; no addresses on it), no ** or `."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", str(text))
    text = re.sub(r"https?://\S+", "", text)
    for curly, straight in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"')):   # full width in the CJK font
        text = text.replace(curly, straight)
    return text.replace("**", "").replace("`", "")


def _result_lines(text: str, lines: int = 2, limit: int = 160) -> str:
    """What came back from a call, without the code runner's own preamble."""
    body = text.split("Output:", 1)[1] if "Output:" in text else text
    kept = [ln.strip() for ln in body.splitlines() if ln.strip() and ln.strip() not in "{}[]"]
    return " | ".join(_one_line(ln, limit) for ln in kept[:lines])


class ChatTail:
    """One Codex session's chat, read from its record as it grows: entries [(kind, text)], kind codex (what it
    says), user (what it was told), ask (a question it asks), act (the code or call it runs), out (what came back).

    A record holds every picture the session looked at and runs to tens of MB (61 MB for one demo session,
    2026-12-15), so it is read once from CHAT_TAIL_BYTES before its end and then only what is appended."""

    def __init__(self, path: Path):
        self.path, self.offset, self.rest = path, 0, b""
        self.codes: list[str] = []
        self.chat = {"path": str(path), "id": path.stem.split("-", 6)[-1], "entries": [], "model": "", "tier": "",
                     "arm": "", "task": "", "updated": 0.0}

    def update(self) -> dict:
        st = self.path.stat()
        if st.st_size < self.offset:                       # rewritten: start again
            self.__init__(self.path)
        if self.offset == 0 and st.st_size > CHAT_TAIL_BYTES:
            self._settings_from_start()
            self.offset, self.rest = st.st_size - CHAT_TAIL_BYTES, b""
            skip_partial = True
        else:
            skip_partial = False
        with self.path.open("rb") as f:
            f.seek(self.offset)
            data = f.read(st.st_size - self.offset)
        self.offset += len(data)
        lines = (self.rest + data).split(b"\n")
        self.rest = lines.pop()                            # an unfinished last line waits for the rest of it
        if skip_partial and lines:
            lines = lines[1:]
        for line in lines:
            try:
                self._take(json.loads(line))
            except ValueError:
                continue
        self.chat["entries"] = self.chat["entries"][-CHAT_KEEP:]
        self.codes = self.codes[-40:]
        arms = re.findall(r"""\barm["']?\s*[:=]\s*["'](arm\d)""", " ".join(self.codes))
        if arms:
            self.chat["arm"] = arms[-1]                    # the arm of its newest call: a session can change arm
        elif not self.chat["arm"]:
            told = " ".join(t for k, t in self.chat["entries"] if k == "user")
            found = re.findall(r"\b(arm\d) only\b|\bwith (arm\d)\b", told, re.I)
            if found:
                self.chat["arm"] = next(a or b for a, b in reversed(found))
        self.chat["updated"] = st.st_mtime
        return self.chat

    def _settings_from_start(self):
        with self.path.open("rb") as f:
            for line in f:
                if b'"thread_settings_applied"' in line:
                    try:
                        self._take(json.loads(line))
                    except ValueError:
                        pass

    def _take(self, d: dict):
        p = d.get("payload") or {}
        kind, chat, entries = p.get("type"), self.chat, self.chat["entries"]
        if d.get("type") == "event_msg" and kind == "thread_settings_applied":
            settings = p.get("thread_settings") or {}
            chat["model"] = settings.get("model") or chat["model"]
            tier = settings.get("service_tier")
            chat["tier"] = "Fast" if tier == "priority" else (tier or "")
            return
        if d.get("type") != "response_item":
            return
        if kind == "message" and p.get("role") in ("user", "assistant"):
            text = _text_of(p.get("content")).strip()
            if not text or text.startswith("<"):            # the harness's own context blocks
                return
            if p.get("role") == "user":
                chat["task"] = _one_line(_plain(text), 220)
                entries.append(("user", _one_line(_plain(text), 600)))
            else:
                entries.append(("codex", _plain(text)))
        elif kind == "function_call":
            name, args = p.get("name") or "", p.get("arguments") or ""
            try:
                a = json.loads(args)
            except ValueError:
                a = {}
            if name == "send_message_to_user_async":
                entries.append(("codex", _plain(a.get("message", ""))))
            elif name == "request_user_input_async":
                for q in a.get("questions") or []:
                    entries.append(("ask", _plain(f"{q.get('title', '')}  [{' / '.join(q.get('options') or [])}]")))
            elif name != "wait":
                self.codes.append(args)
                entries.append(("act", f"{name} {_one_line(args, 140)}"))
        elif kind == "custom_tool_call":
            code = p.get("input") or ""
            self.codes.append(code)
            entries.append(("act", _one_line(code, 170)))
        elif kind in ("function_call_output", "custom_tool_call_output"):
            out = _result_lines(_text_of(p.get("output")))
            if out:
                entries.append(("out", out))
            # the newest picture the session was shown (operator, 2026-12-15: "can it show the images too?")
            for item in p.get("output") if isinstance(p.get("output"), list) else []:
                url = item.get("image_url") if isinstance(item, dict) else None
                if isinstance(url, str) and url.startswith("data:image/") and ";base64," in url:
                    chat["image"] = url.split(";base64,", 1)[1]
                    chat["image_n"] = chat.get("image_n", 0) + 1


def live_chats(now: float | None = None, base: Path | None = None, cache: dict | None = None) -> list[dict]:
    """The Codex sessions of this account that wrote in the last CHAT_LIVE_S, oldest first. Pass the same
    `cache` every time and each record is read only where it grew."""
    now = time.time() if now is None else now
    base = CODEX_SESSIONS if base is None else base
    cache = {} if cache is None else cache
    found = []
    for day in (time.localtime(now), time.localtime(now - 86400)):
        folder = base / time.strftime("%Y/%m/%d", day)
        for path in folder.glob("rollout-*.jsonl") if folder.is_dir() else []:
            try:
                if now - path.stat().st_mtime <= CHAT_LIVE_S:
                    found.append(cache.setdefault(str(path), ChatTail(path)).update())
            except OSError:
                continue
    for gone in set(cache) - {c["path"] for c in found}:
        del cache[gone]
    return sorted(found, key=lambda c: c["path"])


def outputs() -> list[dict]:
    """Connected outputs with their geometry, from xrandr."""
    text = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, timeout=10).stdout
    found = []
    for m in re.finditer(r"^(\S+) connected (primary )?(\d+)x(\d+)\+(\d+)\+(\d+)", text, re.M):
        found.append({"name": m.group(1), "primary": bool(m.group(2)), "w": int(m.group(3)), "h": int(m.group(4)),
                      "x": int(m.group(5)), "y": int(m.group(6))})
    return found


def external(outs: list[dict]) -> dict | None:
    return next((o for o in outs if not o["name"].startswith("eDP")), None)


def arrange() -> None:
    """Laptop panel primary at the left, the external monitor to its right, every window on the panel."""
    outs = outputs()
    panel, ext = next((o for o in outs if o["name"].startswith("eDP")), None), external(outs)
    if not panel or not ext:
        return
    subprocess.run(["xrandr", "--output", panel["name"], "--auto", "--primary", "--pos", "0x0",
                    "--output", ext["name"], "--auto", "--right-of", panel["name"]], timeout=15)
    time.sleep(1.5)
    outs = outputs()
    panel = next(o for o in outs if o["name"].startswith("eDP"))
    try:
        from Xlib import X, display
        d = display.Display()
        root = d.screen().root
        net_list = d.intern_atom("_NET_CLIENT_LIST")
        wm_state = d.intern_atom("_NET_WM_STATE")
        hidden = {d.intern_atom(a) for a in ("_NET_WM_STATE_FULLSCREEN",)}
        for wid in root.get_full_property(net_list, X.AnyPropertyType).value:
            win = d.create_resource_object("window", wid)
            states = win.get_full_property(wm_state, X.AnyPropertyType)
            if states and hidden & set(states.value):
                continue
            geo = win.query_tree().parent.get_geometry() if win.query_tree().parent else win.get_geometry()
            pos = win.translate_coords(root, 0, 0)
            x, y = -pos.x, -pos.y
            if x >= panel["w"] or x + geo.width > panel["w"]:
                w = min(geo.width, panel["w"] - 40)
                h = min(geo.height, panel["h"] - 80)
                win.configure(x=max(0, min(x, panel["w"] - w - 20)), y=max(30, min(y, panel["h"] - h - 40)),
                              width=w, height=h)
        d.sync()
    except Exception as exc:                               # noqa: BLE001  (arranging is a convenience)
        print(f"windows not moved: {exc}", flush=True)


def arm_profiles() -> dict:
    found = {}
    for path in sorted((ROOT / "site" / "arms").glob("*.json")):
        if path.name.endswith(".example.json"):
            continue
        try:
            d = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        found[d.get("name", path.stem)] = d
    return found


def gripper_silent(iface: str) -> bool | None:
    """True when the arm's gripper feedback (0x2A8) is all zeros: nothing is heard from the gripper."""
    try:
        import can
        bus = can.Bus(interface="socketcan", channel=iface, can_filters=[{"can_id": 0x2A8, "can_mask": 0x7FF}])
    except Exception:                                      # noqa: BLE001
        return None
    try:
        frames, end = [], time.monotonic() + 1.0
        while time.monotonic() < end and len(frames) < 3:
            msg = bus.recv(0.3)
            if msg is not None:
                frames.append(bytes(msg.data))
        return None if not frames else not any(any(f) for f in frames)
    finally:
        bus.shutdown()


def find_problems() -> list[tuple[str, tuple[str, str], tuple[str, str]]]:
    """(key, (what, detail) in Japanese, (what, detail) in English) for everything wrong now."""
    found = []

    def add(key, ja, ja_detail, en, en_detail):
        found.append((key, (ja, ja_detail), (en, en_detail)))

    try:
        with urllib.request.urlopen(STATUS_URL, timeout=45) as r:
            status = json.loads(r.read())
    except Exception as exc:                               # noqa: BLE001
        why = f"{STATUS_URL}：{type(exc).__name__}"
        return [("hub", ("hub の状態ページが答えない", why), ("The hub's status page does not answer", why))]

    free, warn = status.get("disk_free_gb"), status.get("disk_warn_gb")
    if isinstance(free, (int, float)) and isinstance(warn, (int, float)) and free < warn:
        add("disk", "ディスクの空きが少ない", f"空き {free:.1f} GB（目安 {warn:.0f} GB）",
            "Disk space is low", f"{free:.1f} GB free (warning level {warn:.0f} GB)")

    profiles = arm_profiles()
    arms = {a.get("arm"): a for a in status.get("arms", [])}
    for name in sorted(set(profiles) | set(arms)):
        prof, arm = profiles.get(name, {}), arms.get(name, {})
        if str(prof.get("_status", "")).startswith("placeholder"):
            add(f"{name}:stopped", f"{name}：プログラム停止中",
                f"腕は保持されていない。戻すときは site/arms/{name}.json の _status の行を消す",
                f"{name}: programs stopped",
                f"The arm is not held. To bring it back, delete the _status line in site/arms/{name}.json")
            stopped = True
        else:
            stopped = False
            if arm and (arm.get("reachable") is False or arm.get("error")):
                why = str(arm.get("error") or "")[:90]
                add(f"{name}:rpc", f"{name}：応答なし", why, f"{name}: no answer", why)
        can_info = arm.get("can") or {}
        if can_info and not can_info.get("present"):
            key = str(can_info.get("key", ""))
            add(f"{name}:can", f"{name}：CAN アダプタが見つからない", key, f"{name}: CAN adapter not found", key)
        elif can_info and not can_info.get("up"):
            port = str(can_info.get("interface", ""))
            add(f"{name}:can", f"{name}：CAN が止まっている", port, f"{name}: CAN is down", port)
        iface = can_info.get("actual_interface") or can_info.get("interface")
        if can_info.get("silent") and not stopped:
            # 2026-12-11 19:12: three adapters hung; "up" and no gripper reading said nothing for 40 minutes
            hint = str(can_info.get("silent_hint") or "")
            port = can_info.get("usb_device") or "<usb port>"
            add(f"{name}:silent", f"{name}：CAN から何も届かない",
                f"{iface} が 0 フレーム/秒。アダプタが固まったか、腕の電源が切れている。抜かずに再起動："
                f"sudo bash admin/site/restart_can_adapters.sh {port}（hub のフォルダで）",
                f"{name}: nothing is heard on CAN", hint)
        elif iface and can_info.get("present") and can_info.get("up"):
            silent = gripper_silent(iface)
            if silent:
                add(f"{name}:gripper", f"{name}：グリッパーが応答しない",
                    f"{iface} の 0x2A8 が全部 0" + ("（プログラム停止中）" if stopped else ""),
                    f"{name}: the gripper does not answer",
                    f"0x2A8 on {iface} is all zeros" + (" (programs stopped)" if stopped else ""))

    for cam in status.get("cameras", []):
        name = cam.get("name", "?")
        if not cam.get("present"):
            add(f"cam:{name}", f"カメラ {name}：つながっていない", "", f"Camera {name}: not connected", "")
        elif not cam.get("streaming") or (cam.get("age_s") or 0) > 10 or cam.get("error"):
            error = str(cam.get("error") or "")
            add(f"cam:{name}", f"カメラ {name}：映像が止まっている", error or f"最後の画像 {cam.get('age_s')} 秒前",
                f"Camera {name}: the picture has stopped", error or f"last picture {cam.get('age_s')} s ago")
        elif (cam.get("view") or {}).get("reported"):
            view = cam["view"]
            fix = f"戻せば消える。今の向きでよければ python3 hub/camview.py keep {name} --by <名前>"
            fix_en = f"Clears when it is put back; if this view is right: python3 hub/camview.py keep {name} --by <name>"
            if view.get("state") == "moved":
                add(f"view:{name}", f"カメラ {name}：向きがずれた", f"{view.get('off_since')} に検出。{fix}",
                    f"Camera {name}: it has moved", f"noticed {view.get('off_since')}. {fix_en}")
            else:
                add(f"view:{name}", f"カメラ {name}：違うところを写している（倒れた・覆われた）", f"{view.get('off_since')} に検出。{fix}",
                    f"Camera {name}: it shows something else (fallen over or covered)", f"noticed {view.get('off_since')}. {fix_en}")

    for loop in status.get("crash_loops", []):
        child, error = loop.get("child", "?"), str(loop.get("last_error") or "")[:120]
        add(f"loop:{child}", f"サービスが落ち続けている：{child}",
            f"10 分で {loop.get('starts')} 回起動し直した。最後のエラー：{error}（ログ：{loop.get('log')}）",
            f"A service keeps stopping: {child}",
            f"started {loop.get('starts')} times in 10 min. Last error: {error} (log: {loop.get('log')})")

    tables_ja = {"left": "左テーブル", "right": "右テーブル"}
    for item in status.get("fallen", []):
        where = item.get("where") or ""
        table = item.get("table") or ""
        place_ja = "・".join(x for x in (tables_ja.get(table) or (f"テーブル {table}" if table else ""), where) if x)
        place_en = ", ".join(x for x in (f"{table} table" if table else "", where) if x)
        by = item.get("by") or "?"
        clear_ja = f"戻したら python3 hub/fallen.py clear {item.get('id')} --by <名前>"
        clear_en = f"once it is back: python3 hub/fallen.py clear {item.get('id')} --by <name>"
        add(f"fallen:{item.get('id')}", f"人の手が要る：{item.get('what')}",
            f"{place_ja}。{item.get('since')} に {by} が報告。{clear_ja}",
            f"Needs a person: {item.get('what')}", f"{place_en}. Reported {item.get('since')} by {by}; {clear_en}")
    return found


class Board:
    def __init__(self):
        self.root = tk.Tk()
        self.root.configure(bg=COLORS["bg"])
        self.root.overrideredirect(True)
        self.first_seen: dict[str, float] = {}
        self.problems: list | None = None
        self.checked = 0.0
        bg = COLORS["bg"]
        # page 1: the problems - a fixed header, and the rows on a canvas that scrolls
        self.problems_page = tk.Frame(self.root, bg=bg)
        self.header = tk.Frame(self.problems_page, bg=bg)
        self.header.pack(side="top", fill="x")
        # The rows slide up inside a frame that clips them. Not a Canvas: an embedded window moved every 50 ms made
        # Tk redraw all ~230 labels each time, and only the one-glyph dots ever finished - every line of text was
        # blank on the monitor (2026-12-15). Moving a placed frame lets the X server shift what is already drawn.
        self.viewport = tk.Frame(self.problems_page, bg=bg)
        self.viewport.pack(side="top", fill="both", expand=True)
        self.inner = tk.Frame(self.viewport, bg=bg)
        self.inner.place(x=0, y=0, relwidth=1.0)
        self.scroll_px, self.paused_until = 0.0, 0.0
        # page 2: every camera at once
        self.cams_page = tk.Frame(self.root, bg=bg)
        self.tiles: dict[str, tuple[tk.Label, tk.Label]] = {}
        self.frames: dict[str, bytes] = {}
        self.photos: dict[str, object] = {}
        self.cams: list[str] = []
        # pages 3...: one per Codex session at work (a page is named by the session's record path)
        self.chat_page = tk.Frame(self.root, bg=bg)
        self.chat_cache: dict = {}
        self.chats: list[dict] = []
        self.chat_sig = None
        self.page, self.page_since, self.last_tick = "problems", time.time(), time.time()
        self.problems_page.pack(fill="both", expand=True)
        self.place()
        self.root.after(500, self.render)
        self.root.after(100, self.tick)
        self.root.after(CAM_REFRESH_MS, self.draw_cameras)
        self.root.after(int(CHAT_REFRESH_S * 1000), self.draw_chat)
        threading.Thread(target=self.poll, daemon=True).start()
        threading.Thread(target=self.fetch_frames, daemon=True).start()
        threading.Thread(target=self.poll_chats, daemon=True).start()

    def place(self):
        ext = external(outputs())
        if ext:                       # on the external monitor only; hidden while none is plugged in
            self.w, self.h = ext["w"], ext["h"]
            self.root.geometry(f"{ext['w']}x{ext['h']}+{ext['x']}+{ext['y']}")
            self.root.deiconify()
        else:
            self.w, self.h = 1280, 720
            self.root.withdraw()
        self.root.after(60_000, self.place)

    def poll(self):
        while True:
            found = find_problems()
            now = time.time()
            keys = {k for k, _, _ in found}
            for k in keys:
                self.first_seen.setdefault(k, now)
            for k in list(self.first_seen):
                if k not in keys:
                    del self.first_seen[k]
            self.problems, self.checked = found, now
            time.sleep(PERIOD_S)

    # ---- turning the pages, and scrolling the problems
    def tick(self):
        now = time.time()
        dt, self.last_tick = now - self.last_tick, now
        if now - self.page_since >= PAGE_S:
            self.page_since = now
            self._turn_page(now)
        if self.page == "problems" and now >= self.paused_until:
            content = self.inner.winfo_reqheight()
            view = max(1, self.viewport.winfo_height())
            if content > view:
                self.scroll_px += SCROLL_PX_S * max(0.6, self.h / 1440) * dt
                if self.scroll_px > content - view:           # the end has been shown: from the top next time
                    self.scroll_px = 0.0
                    self.paused_until = now + SCROLL_PAUSE_S
            else:
                self.scroll_px = 0.0
            self.inner.place_configure(y=-int(self.scroll_px))
        self.root.after(50, self.tick)

    def _turn_page(self, now: float):
        """problems -> cameras -> each Codex session at work -> problems ..."""
        pages = ["problems", "cameras"] + [c["path"] for c in self.chats]
        i = pages.index(self.page) if self.page in pages else len(pages) - 1   # a session gone quiet: on
        self.page = pages[(i + 1) % len(pages)]
        for frame in (self.problems_page, self.cams_page, self.chat_page):
            frame.pack_forget()
        if self.page == "problems":
            self.problems_page.pack(fill="both", expand=True)
            self.paused_until = now + SCROLL_PAUSE_S
        elif self.page == "cameras":
            self.cams_page.pack(fill="both", expand=True)
            self.cams_page.update_idletasks()
            self._draw_tiles()                             # the frames fetched just before: no empty tiles
        else:
            self.chat_page.pack(fill="both", expand=True)
            self.chat_sig = None
            self._draw_chat()

    # ---- each Codex session at work, as it talks
    def poll_chats(self):
        while True:
            try:
                self.chats = live_chats(cache=self.chat_cache)
            except Exception:                              # noqa: BLE001 - a record being written must not stop the board
                pass
            time.sleep(CHAT_REFRESH_S)

    def draw_chat(self):
        if self.page not in ("problems", "cameras"):
            self._draw_chat()
        self.root.after(int(CHAT_REFRESH_S * 1000), self.draw_chat)

    def _draw_chat(self):
        chat = next((c for c in self.chats if c["path"] == self.page), None)
        if chat is None:
            return
        entries = chat["entries"]
        ago = max(0, int(time.time() - chat["updated"]))
        stamp = f"更新 {time.strftime('%H:%M:%S', time.localtime(chat['updated']))}（{ago} 秒前）  updated {ago} s ago"
        sig = (chat["path"], len(entries), entries[-1] if entries else None, chat["arm"], chat["tier"],
               chat.get("image_n"), self.w, self.h)
        if sig == self.chat_sig:
            try:
                self._chat_stamp.configure(text=stamp)
            except (AttributeError, tk.TclError):
                pass
            return
        self.chat_sig = sig
        for child in self.chat_page.winfo_children():
            child.destroy()
        bg = COLORS["bg"]
        s = max(0.6, self.h / 1440)
        pad = int(60 * s)
        number = next((i for i, c in enumerate(self.chats, 1) if c["path"] == chat["path"]), 1)
        head = tk.Frame(self.chat_page, bg=bg)
        head.pack(side="top", fill="x", padx=pad, pady=(int(40 * s), 0))
        who = "  ·  ".join(x for x in (chat["arm"], " ".join(x for x in (chat["model"], chat["tier"]) if x)) if x)
        tk.Label(head, text=f"Codex のやりとり  Codex chat  {number}/{len(self.chats)}", font=(FONT, int(54 * s), "bold"),
                 fg=COLORS["ink"], bg=bg).pack(side="left")
        tk.Label(head, text=who, font=(FONT, int(44 * s), "bold"), fg=COLORS["told"], bg=bg).pack(side="right")
        under = tk.Frame(self.chat_page, bg=bg)             # the second line: the newest instruction, and how fresh
        under.pack(side="top", fill="x", padx=pad)
        self._chat_stamp = tk.Label(under, text=stamp, font=(FONT, int(24 * s)), fg=COLORS["muted"], bg=bg)
        self._chat_stamp.pack(side="right", anchor="n")
        if chat["task"]:
            tk.Label(under, text="指示  " + chat["task"], font=(FONT, int(24 * s)), fg=COLORS["told"], bg=bg,
                     anchor="w", justify="left", wraplength=int(self.w * 0.62)).pack(side="left", anchor="n")
        tk.Frame(self.chat_page, bg=COLORS["rule"], height=3).pack(fill="x", padx=pad, pady=(int(10 * s), int(14 * s)))
        body = tk.Frame(self.chat_page, bg=bg)
        body.pack(side="top", fill="both", expand=True)
        if chat.get("image"):                               # the newest picture it was shown, on the right
            try:
                import base64
                from PIL import Image, ImageTk
                img = Image.open(io.BytesIO(base64.b64decode(chat["image"])))
                box_w, box_h = int(self.w * 0.38), int(self.h * 0.72)
                scale = min(box_w / img.width, box_h / img.height)
                img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
                self._chat_photo = ImageTk.PhotoImage(img)  # kept, or tk drops the picture
                side = tk.Frame(body, bg=bg)
                side.pack(side="right", fill="y", padx=(0, pad))
                tk.Label(side, text="Codex が見た最新の画像  the newest picture it looked at", font=(FONT, int(22 * s)),
                         fg=COLORS["muted"], bg=bg).pack(side="top", anchor="w")
                tk.Label(side, image=self._chat_photo, bg=bg).pack(side="top", anchor="n", pady=(int(8 * s), 0))
            except Exception:                              # noqa: BLE001 - a picture that does not decode: text only
                pass
        text = tk.Text(body, bg=bg, fg=COLORS["ink"], wrap="word", borderwidth=0, highlightthickness=0,
                       font=(FONT, int(30 * s)), padx=pad, pady=int(10 * s), cursor="arrow")
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("codex", font=(FONT, int(32 * s)), foreground=COLORS["ink"], spacing1=int(18 * s),
                           spacing3=int(6 * s))
        text.tag_configure("user", font=(FONT, int(24 * s)), foreground=COLORS["told"], spacing1=int(18 * s))
        text.tag_configure("ask", font=(FONT, int(30 * s), "bold"), foreground=COLORS["ask"], spacing1=int(14 * s))
        text.tag_configure("act", font=(FONT, int(20 * s)), foreground=COLORS["muted"], lmargin1=int(30 * s),
                           lmargin2=int(60 * s))
        text.tag_configure("out", font=(FONT, int(20 * s)), foreground=COLORS["dim"], lmargin1=int(60 * s),
                           lmargin2=int(90 * s))
        marks = {"user": "指示  ", "ask": "？ ", "act": "> ", "out": "→ ", "codex": ""}   # glyphs the font has
        for kind, line in entries:
            text.insert("end", marks.get(kind, "") + line.strip() + "\n", kind)
        text.configure(state="disabled")
        text.see("end")

    # ---- every camera at once
    def fetch_frames(self):
        """The camera list now and then, and every camera's newest frame while (or just before) they are shown."""
        listed_at = 0.0
        while True:
            now = time.time()
            if now - listed_at > 30 or not self.cams:
                try:
                    with urllib.request.urlopen(CAMS_URL, timeout=5) as r:
                        listed = json.loads(r.read()).get("cameras") or []
                    self.cams = [c["name"] for c in listed if c.get("streaming") and not c.get("error")]
                except Exception:                      # noqa: BLE001 - the problem page says the hub is not answering
                    pass
                listed_at = now
            soon = self.page == "cameras" or (self.page == "problems" and PAGE_S - (now - self.page_since) < 2.0)
            if soon:
                for name in list(self.cams):
                    try:
                        with urllib.request.urlopen(FRAME_URL.format(name), timeout=4) as r:
                            self.frames[name] = r.read()
                    except Exception:                  # noqa: BLE001 - keep the last picture of that camera
                        pass
            time.sleep(CAM_REFRESH_MS / 1000 if soon else 0.5)

    def draw_cameras(self):
        if self.page == "cameras":
            self._draw_tiles()
        self.root.after(CAM_REFRESH_MS, self.draw_cameras)

    def _draw_tiles(self):
        try:
            if self.cams:
                self._layout_tiles()
                from PIL import Image, ImageTk
                for name, (pic, _) in self.tiles.items():
                    data = self.frames.get(name)
                    if not data:
                        continue
                    img = Image.open(io.BytesIO(data))
                    w, h = max(1, pic.winfo_width()), max(1, pic.winfo_height())
                    scale = min(w / img.width, h / img.height)
                    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
                    self.photos[name] = ImageTk.PhotoImage(img)     # kept, or tk drops the picture
                    pic.configure(image=self.photos[name])
        except Exception:                              # noqa: BLE001 - a bad frame must not stop the board
            pass

    def _table_of(self, name: str) -> str:
        if not hasattr(self, "_seeing"):
            try:
                if str(ROOT) not in sys.path:
                    sys.path.insert(0, str(ROOT))
                from hub import registry
                self._seeing = {cam: sorted(t) for cam, t in registry.camera_tables().items()}
            except Exception:                          # noqa: BLE001 - without the record, every camera on the left
                self._seeing = {}
        tables = self._seeing.get(name) or []
        return tables[0] if len(tables) == 1 else HOME_OF.get(name, "left")

    def _layout_tiles(self):
        if set(self.tiles) == set(self.cams):
            return
        for child in self.cams_page.winfo_children():
            child.destroy()
        self.tiles, self.photos = {}, {}
        bg = COLORS["bg"]
        s = max(0.6, self.h / 1440)
        self.cams_page.columnconfigure(0, weight=1, uniform="side")
        self.cams_page.columnconfigure(2, weight=1, uniform="side")
        self.cams_page.rowconfigure(0, weight=1)
        tk.Frame(self.cams_page, bg=COLORS["rule"], width=3).grid(row=0, column=1, sticky="ns", pady=int(30 * s))
        for col, (table, title) in zip((0, 2), SIDES):
            names = [n for n in self.cams if self._table_of(n) == table]
            half = tk.Frame(self.cams_page, bg=bg)
            half.grid(row=0, column=col, sticky="nsew", padx=int(16 * s), pady=int(16 * s))
            tk.Label(half, text=title, font=(FONT, int(40 * s), "bold"), fg=COLORS["ink"], bg=bg,
                     anchor="w").pack(side="top", fill="x", pady=(0, int(10 * s)))
            grid = tk.Frame(half, bg=bg)
            grid.pack(side="top", fill="both", expand=True)
            rows = max(1, -(-len(names) // GRID_COLS))
            for c in range(GRID_COLS):
                grid.columnconfigure(c, weight=1, uniform="col")
            for r in range(rows):
                grid.rowconfigure(r, weight=1, uniform="row")
            for i, name in enumerate(names):
                cell = tk.Frame(grid, bg=bg)
                cell.grid(row=i // GRID_COLS, column=i % GRID_COLS, sticky="nsew", padx=6, pady=6)
                cell.grid_propagate(False)
                caption = tk.Label(cell, text=name, bg=bg, fg=COLORS["muted"], font=(FONT, int(22 * s)))
                caption.pack(side="bottom")
                pic = tk.Label(cell, bg=bg)
                pic.pack(side="top", fill="both", expand=True)
                self.tiles[name] = (pic, caption)
        self.cams_page.update_idletasks()

    # ---- the problem page's content: a fixed header and every problem, newest first
    def render(self):
        # Only a change in the problems rebuilds the page. The time of the last check changes every PERIOD_S and
        # used to be part of this signature, so all ~230 labels were torn down and drawn again every 20 s and the
        # scroll jumped; now the checked time is updated in place (2026-12-15).
        sig = (None if self.problems is None else tuple(self.problems), self.w, self.h)
        when_now = time.strftime("%H:%M:%S", time.localtime(self.checked)) if self.checked else None
        if sig == getattr(self, "_sig", None):
            for lang, label in getattr(self, "_checked_labels", {}).items():
                try:
                    label.configure(text=WORDS[lang]["checked"].format(when_now) if when_now else WORDS[lang]["checking"])
                except tk.TclError:
                    pass
            self.root.after(3000, self.render)
            return
        self._sig = sig
        for frame in (self.header, self.inner):
            for child in frame.winfo_children():
                child.destroy()
        bg = COLORS["bg"]
        s = max(0.6, self.h / 1440)
        big, mid, small = int(54 * s), int(38 * s), int(24 * s)
        pad, gap = int(60 * s), int(36 * s)
        half = (self.w - 2 * pad - 2 * gap) // 2            # the width of one language's half
        when = time.strftime("%H:%M:%S", time.localtime(self.checked)) if self.checked else None
        order = sorted(self.problems or [], key=lambda p: -self.first_seen.get(p[0], 0))   # newest first
        # the header, which does not scroll: Japanese on the left half, English on the right half
        head = tk.Frame(self.header, bg=bg)
        head.pack(fill="x", padx=pad, pady=(int(40 * s), 0))
        head.columnconfigure(0, weight=1, uniform="half")
        head.columnconfigure(2, weight=1, uniform="half")
        for lang, col, padx in (("ja", 0, (0, gap)), ("en", 2, (gap, 0))):
            words = WORDS[lang]
            title = tk.Frame(head, bg=bg)
            title.grid(row=0, column=col, sticky="ew", padx=padx)
            count = f"  {len(order)}" if order else ""
            tk.Label(title, text=words["title"] + count, font=(FONT, big, "bold"), fg=COLORS["ink"],
                     bg=bg).pack(side="left")
            checked = tk.Label(title, text=words["checked"].format(when) if when else words["checking"],
                               font=(FONT, small), fg=COLORS["muted"], bg=bg)
            checked.pack(side="right", anchor="s")
            self._checked_labels = {**getattr(self, "_checked_labels", {}), lang: checked}
        tk.Frame(self.header, bg=COLORS["rule"], height=3).pack(fill="x", padx=pad, pady=(int(10 * s), int(14 * s)))
        # the rows, on the scrolling canvas
        grid = tk.Frame(self.inner, bg=bg)
        grid.pack(fill="x", padx=pad, pady=(0, int(40 * s)))
        grid.columnconfigure(0, weight=1, uniform="half")
        grid.columnconfigure(2, weight=1, uniform="half")
        halves = (("ja", 0, (0, gap)), ("en", 2, (gap, 0)))
        if order:
            tk.Frame(grid, bg=COLORS["rule"], width=2).grid(row=0, column=1, rowspan=len(order), sticky="ns")
        for lang, col, padx in halves:
            words = WORDS[lang]
            if self.problems is None:
                tk.Label(grid, text=words["checking"], font=(FONT, mid), fg=COLORS["muted"], bg=bg).grid(
                    row=0, column=col, sticky="w", padx=padx)
                continue
            if not order:
                tk.Label(grid, text=words["none"], font=(FONT, int(120 * s), "bold"), fg=COLORS["ok"], bg=bg).grid(
                    row=0, column=col, padx=padx, pady=int(120 * s))
                continue
            for i, problem in enumerate(order):
                key, (what, detail) = problem[0], problem[1 if lang == "ja" else 2]
                row = tk.Frame(grid, bg=bg)
                row.grid(row=i, column=col, sticky="new", padx=padx, pady=int(10 * s))
                since = time.strftime("%H:%M", time.localtime(self.first_seen.get(key, time.time())))
                tk.Label(row, text="●", font=(FONT, mid), fg=COLORS["bad"], bg=bg).pack(side="left", anchor="n")
                text = tk.Frame(row, bg=bg)
                text.pack(side="left", fill="x", expand=True, padx=(int(16 * s), 0))
                room = half - int(80 * s)                   # the half less the dot
                tk.Label(text, text=what, font=(FONT, mid, "bold"), fg=COLORS["ink"], bg=bg, anchor="w",
                         wraplength=room, justify="left").pack(fill="x")
                under = tk.Frame(text, bg=bg)               # the detail, and at the right since when
                under.pack(fill="x")
                tk.Label(under, text=words["since"].format(since), font=(FONT, small), fg=COLORS["muted"],
                         bg=bg).pack(side="right", anchor="n")
                if detail:
                    tk.Label(under, text=detail, font=(FONT, small), fg=COLORS["muted"], bg=bg, anchor="w",
                             wraplength=room - int(230 * s), justify="left").pack(side="left", anchor="n")
        self.root.after(3000, self.render)

    def run(self):
        self.root.mainloop()


def use_site_display() -> None:
    """Started by the supervisor there is no DISPLAY: take it from the site's setting (site.json "problem_screen":
    {"display": ":0", "xauthority": "..."}), so the board lands on the monitor it was set up for."""
    import os
    try:
        conf = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("problem_screen") or {}
    except (OSError, ValueError):
        conf = {}
    if isinstance(conf, dict):
        if conf.get("display"):
            os.environ.setdefault("DISPLAY", conf["display"])
        if conf.get("xauthority"):
            os.environ.setdefault("XAUTHORITY", conf["xauthority"])


if __name__ == "__main__":
    use_site_display()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arrange", action="store_true", help="laptop panel primary, windows moved onto it")
    ap.add_argument("--once", action="store_true", help="print the problems found and exit")
    args = ap.parse_args()
    if args.once:
        for _, (what, detail), (what_en, detail_en) in find_problems():
            print(f"{what}  {detail}\n    {what_en}  {detail_en}")
        raise SystemExit(0)
    if args.arrange:
        arrange()
    Board().run()
