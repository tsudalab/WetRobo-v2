"""Say something to a running Codex session as a user message, the way a person would.

A tool result is data to a model; what a person types is an instruction. The hub's
nudges (hub/chains.py) were read and acknowledged but not acted on, while the same
words typed by the operator were acted on at once (2026-10-22). Codex runs here as an
app-server (`codex app-server --remote-control`, socket under ~/.codex/app-server-control)
whose protocol has `turn/steer`: add user input to the turn in progress. When no turn
is running, `turn/start` begins one. Every message is marked as the hub's, so the log
never passes the hub off as the person.

    python3 hub/codex_say.py --list                         # loaded threads (read-only)
    (sending is only for hub/chains.py's automatic nudge; see ALLOWED)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOCK = Path.home() / ".codex" / "app-server-control" / "app-server-control.sock"
LOG = ROOT / "state" / "codex_say.jsonl"
MARK = "[hub auto] "


class _Socket:
    """JSON-RPC over the app-server's WebSocket on a Unix socket (stdlib only)."""

    def __init__(self, path: Path = SOCK, timeout_s: float = 20.0):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(timeout_s)
        self.s.connect(str(path))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        head, self.buf = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError(head[:200])
        self.next_id = 0

    def _send(self, obj: dict) -> None:
        data = json.dumps(obj).encode()
        n, mask = len(data), os.urandom(4)
        if n < 126:
            head = bytes([0x81, 0x80 | n])
        elif n < 65536:
            head = bytes([0x81, 0x80 | 126]) + struct.pack(">H", n)
        else:
            head = bytes([0x81, 0x80 | 127]) + struct.pack(">Q", n)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise ConnectionError("closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv(self):
        msg = b""
        while True:
            b0, b1 = self._take(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._take(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._take(8))[0]
            payload = self._take(n)
            if b0 & 0x0F == 8:
                raise ConnectionError("closed by server")
            if b0 & 0x0F in (9, 10):
                continue
            msg += payload
            if b0 & 0x80:
                return json.loads(msg)

    def call(self, method: str, params: dict, timeout_s: float = 20.0) -> dict:
        self.next_id += 1
        mid = self.next_id
        self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        end = time.time() + timeout_s
        while time.time() < end:
            m = self._recv()
            if isinstance(m, dict) and m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result") or {}
        raise TimeoutError(method)

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})


def connect() -> _Socket:
    s = _Socket()
    s.call("initialize", {"clientInfo": {"name": "wetrobo-hub", "title": "WetRobo hub", "version": "1"}})
    s.notify("initialized")
    return s


def threads() -> list[dict]:
    s = connect()
    out = []
    for tid in s.call("thread/loaded/list", {}).get("data", []):
        th = s.call("thread/read", {"threadId": tid, "includeTurns": False}).get("thread", {})
        out.append({"id": tid, "status": (th.get("status") or {}).get("type"), "cwd": th.get("cwd"),
                    "path": th.get("path"), "name": th.get("name")})
    return out


# Only the hub's automatic nudges speak into a session: "fold this into an API"
# (hub/chains.py) and, since 2026-10-24 (operator's choice), "this already exists"
# (hub/duplicates.py). Operator, 2026-10-23: no other request is sent this way, by the
# hub or by an agent relaying a decision; those go into code, config and WORKING.md.
ALLOWED = {"chains.escalate", "duplicates.nudge"}


def say(thread_id: str, text: str, why: str = "") -> dict:
    """Steer the running turn with this text, or start a turn if none is running."""
    if why not in ALLOWED:
        raise PermissionError(f"codex_say is only for the automatic API-folding nudge ({sorted(ALLOWED)}); "
                              f"refused why={why!r}")
    s = connect()
    text = text if text.startswith(MARK) else MARK + text
    item = [{"type": "text", "text": text}]
    turns = s.call("thread/turns/list", {"threadId": thread_id, "limit": 1}).get("data", [])
    active = turns[0] if turns and turns[0].get("status") == "inProgress" else None
    if active:
        s.call("turn/steer", {"threadId": thread_id, "expectedTurnId": active["id"], "input": item})
        how = "steer"
    else:
        s.call("turn/start", {"threadId": thread_id, "input": item})
        how = "start"
    rec = {"unix_s": round(time.time(), 1), "thread": thread_id, "how": how, "why": why, "text": text}
    with LOG.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def thread_for_session(session_file: str) -> str | None:
    """A Codex rollout file's thread: the loaded thread whose path is that file."""
    for t in threads():
        if t.get("path") and Path(t["path"]).resolve() == Path(session_file).resolve():
            return t["id"]
    return None


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", action="store_true")
    p.add_argument("--thread")
    p.add_argument("--text")
    a = p.parse_args()
    if a.list:
        print(json.dumps(threads(), ensure_ascii=False, indent=1))
    elif a.thread and a.text:
        print("refused: only the automatic API-folding nudge speaks into a Codex session "
              "(hub/chains.py). Type it yourself in the session instead.", file=sys.stderr)
        return 2
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
