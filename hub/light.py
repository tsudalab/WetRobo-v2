"""The bench light (a Smart Life / Tuya device), controlled over the LAN only.

No cloud account: only the device's own ID and local key, which live in
state/secrets/light.json (mode 600, never committed, never printed). The rest —
LAN address, protocol version, kind, thresholds — is in site/registry/light.json.

    tuya-env/bin/python hub/light.py status
    tuya-env/bin/python hub/light.py on | off
    tuya-env/bin/python hub/light.py brightness 600        # bulbs: 10..1000
    tuya-env/bin/python hub/light.py set-key               # asks for the local key, stores it
    tuya-env/bin/python hub/light.py --auto [--dry-run]    # what the supervisor runs
    python3 hub/light.py request 10 "too dark to see the flask"   # agents: light for 10 min

--auto: when the bench is dark (camera frames, mean grey below dark_below) and someone
starts or resumes a coding-agent session (hub/agent_sessions.py), switch the light on;
when nothing has happened for idle_off_min (no agent writing, no arm motion), switch
it off — but only a light this program switched on, so a person's choice stands.
At morning_off (06:00 by default) a light that is still on is switched off, whoever
turned it on: the night light never burns through the day (operator, 2026-10-23).

An agent that finds the bench too dark to see asks for the light for a while
(`request(minutes, why)`, MCP tool light_on): it writes state/light_request.json,
which needs no key; this loop switches the light on and, when the time is up,
off again — unless a person switched it on themselves (operator, 2026-10-24).

When the last arm lease ends (released or run out, hub/leases.py) the work is over:
a light that is on goes off, whoever switched it on, and a running light request is
dropped with it (operator, 2026-10-25). Whoever works next asks again.

If the device was removed and re-added in Smart Life its local key changes and every
call fails to decrypt: the controller stops and says so instead of retrying forever.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CONFIG = ROOT / "site" / "registry" / "light.json"
SECRET = ROOT / "state" / "secrets" / "light.json"
STATUS = ROOT / "state" / "light.json"
LOG = ROOT / "state" / "light.jsonl"
FRAMES = ROOT / "state" / "frames"
MOTION = ROOT / "state" / "motion"
REQUEST = ROOT / "state" / "light_request.json"
REQUEST_MAX_MIN = 30.0


class KeyProblem(RuntimeError):
    pass


def config() -> dict:
    return json.loads(CONFIG.read_text())


def secret() -> dict:
    try:
        return json.loads(SECRET.read_text())
    except (OSError, ValueError):
        return {}


def local_key() -> str | None:
    return secret().get("local_key") or None


def _write_secret(data: dict) -> None:
    SECRET.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(SECRET.parent, 0o700)
    fd = os.open(SECRET, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)


def set_key(key: str, device_id: str | None = None) -> None:
    data = secret()
    data["local_key"] = key.strip()
    if device_id:
        data["device_id"] = device_id.strip()
    _write_secret(data)


def device():
    import tinytuya
    cfg, key = config(), local_key()
    if not key:
        raise KeyProblem("no local key yet: run  tuya-env/bin/python hub/light.py set-key")
    cls = {"bulb": tinytuya.BulbDevice, "plug": tinytuya.OutletDevice}.get(cfg.get("kind"), tinytuya.Device)
    d = cls(secret()["device_id"], cfg["ip"], key, version=float(cfg.get("version", 3.3)))
    d.set_socketTimeout(4)
    d.set_socketRetryLimit(2)
    return d


def _check(result) -> dict:
    """tinytuya returns errors as dicts; a decrypt failure means the key is wrong."""
    if isinstance(result, dict) and result.get("Error"):
        err = str(result.get("Error")) + " " + str(result.get("Payload", ""))
        if result.get("Err") in ("914", "904") or "decrypt" in err.lower() or "key" in err.lower():
            raise KeyProblem(f"the device rejected the local key ({err.strip()[:120]}). If it was removed and "
                             f"re-added in Smart Life the key changed: get the new one and run set-key")
        raise RuntimeError(err.strip()[:200])
    return result or {}


def power_dp(dps: dict) -> str:
    cfg = config()
    if cfg.get("power_dp"):
        return str(cfg["power_dp"])
    return "20" if "20" in dps else "1"


def status() -> dict:
    dps = _check(device().status()).get("dps", {})
    out = {"dps": dps, "on": bool(dps.get(power_dp(dps)))}
    if "22" in dps:
        out["brightness"] = dps["22"]
    if "23" in dps:
        out["colour_temp"] = dps["23"]
    return out


def switch(on: bool) -> dict:
    d = device()
    dps = _check(d.status()).get("dps", {})
    _check(d.set_value(power_dp(dps), bool(on)))
    return status()


def brightness(value: int) -> dict:
    d = device()
    dps = _check(d.status()).get("dps", {})
    if "22" not in dps:
        raise RuntimeError(f"this device has no brightness point (dps {sorted(dps)})")
    _check(d.set_value("22", int(max(10, min(1000, value)))))
    return status()


# ---- automation ---------------------------------------------------------------------
def request(minutes: float = 10.0, why: str = "", who: str = "") -> dict:
    """Ask for the light for `minutes` (at most REQUEST_MAX_MIN); asking again extends it.

    Needs no key: the --auto loop, which holds it, acts on the request within seconds.
    """
    minutes = float(max(1.0, min(REQUEST_MAX_MIN, minutes)))
    now = time.time()
    entry = {"unix_s": round(now), "until_s": round(now + minutes * 60), "minutes": minutes,
             "who": who, "why": why}
    tmp = REQUEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(entry, ensure_ascii=False))
    os.chmod(tmp, 0o664)
    tmp.replace(REQUEST)
    return entry


def active_request(now: float | None = None) -> dict | None:
    try:
        entry = json.loads(REQUEST.read_text())
    except (OSError, ValueError):
        return None
    return entry if entry.get("until_s", 0) > (now or time.time()) else None


def clear_request(why: str = "") -> None:
    """End a running light request now (the file stays, so the next asker overwrites it)."""
    try:
        entry = json.loads(REQUEST.read_text())
    except (OSError, ValueError):
        return
    if entry.get("until_s", 0) > time.time():
        entry.update(until_s=int(time.time()), ended=why)   # floor: over as of now
        tmp = REQUEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False))
        os.chmod(tmp, 0o664)
        tmp.replace(REQUEST)


def leased() -> bool:
    """Whether anyone holds an arm right now (hub/leases.py)."""
    from hub import leases
    try:
        return bool(leases.all_leases())
    except Exception:                                   # noqa: BLE001 - the hub db may be busy
        return None                                     # unknown: the caller keeps its last answer


def bench_grey() -> float | None:
    """Median over fresh camera frames of the mean grey level (0..255)."""
    import numpy as np
    from PIL import Image
    values = []
    for meta in FRAMES.glob("*.json"):
        try:
            m = json.loads(meta.read_text())
            if m.get("error") or time.time() - m.get("unix_s", 0) > 60:
                continue
            img = FRAMES / f"{meta.stem}.analysis.jpg"
            values.append(float(np.asarray(Image.open(img).convert("L").reduce(4)).mean()))
        except Exception:                               # noqa: BLE001
            continue
    return float(np.median(values)) if values else None


def last_activity() -> float:
    """Newest sign of someone working: a person's agent session writing, or arm motion."""
    from hub import agent_sessions
    times = [s["last_s"] for s in agent_sessions.current() if not s.get("by_hub")]
    try:
        times += [max(p.stat().st_mtime for p in MOTION.iterdir())]
    except (OSError, ValueError):
        pass
    return max(times) if times else 0.0


def _log(event: dict) -> None:
    event = {"unix_s": round(time.time()), **event}
    with LOG.open("a") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(json.dumps(event, ensure_ascii=False), flush=True)


def crossed(clock: str, before: float, now: float) -> bool:
    """Whether local time clock ("HH:MM") fell in (before, now]."""
    h, m = (int(x) for x in clock.split(":"))
    t = time.localtime(now)
    mark = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
    return before < mark <= now or before < mark - 86400 <= now


def auto(dry_run: bool = False, poll_s: float = 20.0, loops: int | None = None) -> int:
    from hub import agent_sessions
    cfg = config()
    dark_below = float(cfg.get("dark_below", 60))
    idle_off_s = float(cfg.get("idle_off_min", 15)) * 60
    since = time.time()
    on_by_hub = False
    on_by_request = False
    key_warned = False
    was_leased = bool(leased())
    while loops is None or loops > 0:
        loops = None if loops is None else loops - 1
        cfg = config()
        dark_below = float(cfg.get("dark_below", dark_below))
        idle_off_s = float(cfg.get("idle_off_min", idle_off_s / 60)) * 60
        now = time.time()
        started = agent_sessions.started_since(since)
        morning = crossed(cfg.get("morning_off", "06:00"), since, now)
        since = now
        grey = bench_grey()
        idle_s = now - last_activity()
        held = leased()
        held = was_leased if held is None else held
        lease_ended = was_leased and not held
        was_leased = held
        state = {"unix_s": round(now), "grey": None if grey is None else round(grey, 1), "dark_below": dark_below,
                 "idle_s": round(idle_s), "idle_off_s": idle_off_s, "on_by_hub": on_by_hub, "dry_run": dry_run,
                 "leased": held}
        try:
            light = None if dry_run and not local_key() else status()
            state["on"] = None if light is None else light["on"]
            key_warned = False
            if light is not None and not light["on"]:
                on_by_hub = on_by_request = False       # off by hand or by us: nothing of ours to undo
            dark = grey is not None and grey < dark_below
            if lease_ended:
                clear_request("the arm lease ended")   # or the request would switch it back on
            asked = active_request(now)
            state["request"] = asked
            if lease_ended and light and light["on"]:
                if not dry_run:
                    switch(False)
                on_by_hub = on_by_request = False
                _log({"event": "off" if not dry_run else "would turn off",
                      "why": "the last arm lease ended: the work is over"})
            elif asked and light is not None and not light["on"]:
                if not dry_run:
                    switch(True)
                    on_by_request = True
                _log({"event": "on" if not dry_run else "would turn on",
                      "why": f"asked by {asked.get('who') or 'an agent'} for {asked.get('minutes')} min: "
                             f"{asked.get('why', '')}"[:200]})
            elif on_by_request and not asked and light and light["on"]:
                if not dry_run:
                    switch(False)
                on_by_request = False
                _log({"event": "off", "why": "the agent's light request ran out"})
            elif asked:
                pass                                    # on and asked for: leave it
            elif morning and light and light["on"]:
                if not dry_run:
                    switch(False)
                on_by_hub = False
                _log({"event": "off" if not dry_run else "would turn off",
                      "why": f"morning ({cfg.get('morning_off', '06:00')})"})
            elif started and dark and (light is None or not light["on"]):
                who = ", ".join(sorted({f"{s['member']} ({s.get('model') or s['agent']})" for s in started}))
                if not dry_run:
                    switch(True)
                    on_by_hub = True
                _log({"event": "on" if not dry_run else "would turn on", "why": f"dark (grey {grey:.0f}) and "
                      f"an agent session started: {who}"})
            elif on_by_hub and light and light["on"] and idle_s > idle_off_s:
                if not dry_run:
                    switch(False)
                on_by_hub = False
                _log({"event": "off" if not dry_run else "would turn off",
                      "why": f"nothing happened for {idle_s / 60:.0f} min"})
        except KeyProblem as exc:
            state["error"] = str(exc)
            if not key_warned:
                _log({"event": "waiting for key", "why": str(exc)})
                key_warned = True
        except Exception as exc:                        # noqa: BLE001 - the bulb may be unplugged
            state["error"] = str(exc)[:200]
        state["on_by_hub"] = on_by_hub
        state["on_by_request"] = on_by_request
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(STATUS)
        try:
            seen = REQUEST.stat().st_mtime
        except OSError:
            seen = 0.0
        deadline = time.time() + poll_s
        while time.time() < deadline:                   # a new request is acted on within a second
            time.sleep(1.0)
            try:
                if REQUEST.stat().st_mtime != seen:
                    break
            except OSError:
                pass


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", nargs="?", choices=["status", "on", "off", "brightness", "set-key", "request"])
    p.add_argument("value", nargs="?", type=int)
    p.add_argument("why", nargs="?", default="")
    p.add_argument("--auto", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.auto:
        return auto(a.dry_run)
    if a.command == "request":
        from hub import identity
        print(json.dumps(request(a.value or 10, a.why, identity.current_member()), ensure_ascii=False))
        return 0
    try:
        if a.command == "set-key":
            set_key(getpass.getpass("local key (not shown): "),
                    None if secret().get("device_id") else getpass.getpass("device ID (not shown): "))
            print("stored in state/secrets/light.json (mode 600)")
            print(json.dumps(status(), ensure_ascii=False))
        elif a.command == "on":
            print(json.dumps(switch(True)))
        elif a.command == "off":
            print(json.dumps(switch(False)))
        elif a.command == "brightness":
            print(json.dumps(brightness(a.value or 500)))
        else:
            print(json.dumps(status()))
    except KeyProblem as exc:
        print(f"key problem: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
