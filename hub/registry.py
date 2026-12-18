"""Resolve the lab's hardware by stable identity, never by enumeration order.

CAN interfaces come up as can0/can1 in kernel order and Record3D camera indices
move between sessions; USB port paths and camera UDIDs do not. Everything else in
the hub addresses devices through this module.
"""
from __future__ import annotations

import json
import time
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_DEVICES_PATH = ROOT / "site/registry/devices.json"
_devices_cache: tuple[float, dict] = (-1.0, {})


def devices() -> dict:
    """site/registry/devices.json, re-read whenever it changes: a camera added or replaced
    reaches every long-running process (monitor, MCP servers, scheduler) at once."""
    global _devices_cache
    mtime = _DEVICES_PATH.stat().st_mtime
    if mtime != _devices_cache[0]:
        _devices_cache = (mtime, json.loads(_DEVICES_PATH.read_text()))
    return _devices_cache[1]


def __getattr__(name: str):
    # `registry.DEVICES` everywhere stays valid, and is always the current file
    if name == "DEVICES":
        return devices()
    raise AttributeError(name)


def can_interfaces() -> dict[str, dict]:
    """usb port path -> {interface, state, present}, for every CAN netdev that exists."""
    out = {}
    for path in sorted(Path("/sys/class/net").glob("can*")):
        try:
            usb = os.path.realpath(path / "device").split("/usb1/", 1)[-1]
            usb = usb.split("/", 1)[-1] if "/" in usb else usb
            state = (path / "operstate").read_text().strip()
        except OSError:
            continue
        try:
            serial = (path / "device" / ".." / "serial").resolve().read_text().strip()
        except OSError:
            serial = None
        out[usb] = {"interface": path.name, "state": state, "present": True, "serial": serial}
    return out


CAN_RESTART_TOOL = "admin/site/restart_can_adapters.sh"     # restarts a hung adapter's chip without unplugging it


def can_rx_frames(interface: str | None, net: Path = Path("/sys/class/net")) -> int | None:
    """Frames the interface has received since it appeared; None when it is not there."""
    if not interface:
        return None
    try:
        return int((net / interface / "statistics" / "rx_packets").read_text())
    except (OSError, ValueError):
        return None


def can_heard(interface: str | None, seconds: float = 1.0, net: Path = Path("/sys/class/net")) -> float | None:
    """Frames per second heard on the interface over `seconds`; None when it is not there. An arm on its bus is heard
    thousands of times a second; 0 is a hung adapter or an arm without power (firstbench, 2026-12-11 19:12: three
    adapters stopped passing frames, every check said "up", and nothing said otherwise for 40 minutes)."""
    first = can_rx_frames(interface, net)
    if first is None:
        return None
    time.sleep(seconds)
    last = can_rx_frames(interface, net)
    return None if last is None else max(0, last - first) / seconds


def usb_device_path(usb_port: str | None) -> str | None:
    """The adapter's USB device path ('1-5.4/1-5.4.4/1-5.4.4.3/1-5.4.4.3:1.0' -> '1-5.4.4.3'), as
    CAN_RESTART_TOOL takes it."""
    return os.path.basename(usb_port).split(":")[0] if usb_port else None


def can_silent_hint(interface: str | None, usb_port: str | None) -> str:
    """What to do when nothing is heard on an arm's bus."""
    return (f"nothing is heard on {interface}: its USB-CAN adapter has hung (restart it without unplugging: "
            f"sudo bash {CAN_RESTART_TOOL} {usb_device_path(usb_port) or '<usb port>'}, from the hub folder) "
            f"or the arm has no power")


def arm_can(profile: dict) -> dict:
    """The CAN interface an arm is on, as it is right now.

    A profile with `can_serial` is found by its adapter's USB serial number, wherever it
    is plugged and whatever the kernel named it (can0..can3 follow plug order). That needs
    no root: nothing is renamed, the live name is handed to the arm server. (firstbench,
    2026-11-24: four Pipers, adapters moved between hubs all afternoon.) A profile without
    one keeps the old rule: the adapter on `can_usb_port`, renamed to the registry's name.
    """
    live = can_interfaces()
    serial = profile.get("can_serial")
    if serial:
        for usb, row in live.items():
            if row.get("serial") and row["serial"].upper().startswith(serial.upper()):
                return {"key": f"serial {serial}", "usb_port": usb, "interface": row["interface"],
                        "actual_interface": row["interface"], "present": True, "up": row["state"] == "up",
                        "named_correctly": True, "serial": row["serial"]}
        return {"key": f"serial {serial}", "usb_port": None, "interface": None, "actual_interface": None,
                "present": False, "up": False, "named_correctly": False, "serial": serial}
    port = profile.get("can_usb_port")
    cfg = devices()["can_adapters"].get(port, {})
    row = live.get(port)
    return {"key": f"port {port}", "usb_port": port, "interface": cfg.get("interface"),
            "present": bool(row), "up": bool(row and row["state"] == "up"),
            "named_correctly": bool(row and row["interface"] == cfg.get("interface")),
            "serial": row.get("serial") if row else None}


def can_status() -> list[dict]:
    """One row per configured adapter: is it plugged in, named and up?"""
    live = can_interfaces()
    rows = []
    for usb, cfg in devices()["can_adapters"].items():
        seen = live.get(usb)
        rows.append({
            "usb_port": usb,
            "expected_interface": cfg["interface"],
            "actual_interface": seen["interface"] if seen else None,
            "present": bool(seen),
            "up": bool(seen and seen["state"] == "up"),
            "named_correctly": bool(seen and seen["interface"] == cfg["interface"]),
            "bitrate": cfg["bitrate"],
        })
    return rows


def bringup_command(usb_port: str) -> str | None:
    """The exact command an operator must run after a reboot (needs root)."""
    cfg = devices()["can_adapters"].get(usb_port)
    live = can_interfaces().get(usb_port)
    if not cfg or not live:
        return None
    name = cfg["interface"]
    if live["interface"] != name:
        return (f"sudo ip link set {live['interface']} name {name} && "
                f"sudo ip link set {name} up type can bitrate {cfg['bitrate']}")
    if live["state"] != "up":
        return f"sudo ip link set {name} up type can bitrate {cfg['bitrate']}"
    return None


def site() -> dict:
    """This lab's own settings (site/registry/site.json), read now; {} where the file is missing or unreadable.

    Everything that belongs to one lab and not to the next lives under site/: this file (its name, where its
    records are archived, its Slack channels, its GPU cluster, who its operator is), devices.json (cameras, CAN
    adapters, which cameras a table is looked through), arms/<arm>.json (each arm's measured values) and
    calibration/. The code under hub/ names none of them: hub/tests/test_portable.py checks that, and that a
    bench set up by admin/site/new_site.sh inherits nothing of the lab it was copied from."""
    try:
        return json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    except (OSError, ValueError):
        return {}


def site_value(*keys, default=None):
    """site()[k1][k2]..., or `default` where any step is missing: site_value("archive", "offload")."""
    node = site()
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return default
        node = node[key]
    return node


# Where people see the bench: the live monitor, and what each agent looked at.
# The Tailscale address, which works from a laptop or a phone on the tailnet.
MONITOR_URL = site().get("monitor_url") or "http://localhost:8090"


def published_cameras() -> list[dict]:
    """What the brokers are publishing, read from their files.

    Enumerating the USB bus costs a subprocess and a quarter of a second, and
    `camd` already knows the answer. Anything asked often — a tool an agent calls
    before every action, a page that polls — belongs here, not in `cameras()`.
    """
    frames = ROOT / "state" / "frames"
    out = []
    for udid, cfg in devices()["cameras"].items():
        meta_path = frames / f"{cfg['name']}.json"
        meta = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text())
            except (OSError, json.JSONDecodeError):
                meta = {}
        age = time.time() - meta["unix_s"] if meta.get("unix_s") else None
        out.append({"udid": udid, "name": cfg["name"], "kind": cfg["kind"],
                    "present": bool(meta and not meta.get("error")),
                    "streaming": bool(meta and not meta.get("error")
                                      and age is not None and age < 15),
                    "age_s": round(age, 1) if age is not None else None,
                    "error": meta.get("error")})
    return out


LIVE_GRACE_S = 120.0


def live_camera_names(grace_s: float = LIVE_GRACE_S) -> set[str]:
    """Cameras that delivered a frame within grace_s: the only ones people and agents
    are shown. A camera with no feed is hidden from the live view and from every
    agent's instructions and tools, and comes back by itself when it streams again.
    The grace covers a broker's reconnect (up to 30 s) so a camera does not flicker."""
    frames = ROOT / "state" / "frames"
    now = time.time()
    live = set()
    for cfg in devices()["cameras"].values():
        jpg = frames / f"{cfg['name']}.jpg"
        try:
            if now - jpg.stat().st_mtime < grace_s:
                live.add(cfg["name"])
        except OSError:
            pass
    return live


def cameras(timeout_s: float = 20.0) -> list[dict]:
    """Configured cameras with their current enumeration index, or None when absent.

    Runs the Record3D query in a subprocess: the library holds the USB device for
    the lifetime of the process, and the hub must not keep cameras away from the
    sessions that need them.
    """
    script = (
        "import json\n"
        "from record3d import Record3DStream\n"
        "print(json.dumps([getattr(d,'udid','') for d in "
        "Record3DStream.get_connected_devices()]))\n"
    )
    found: list[str] = []
    try:
        proc = subprocess.run(["python3", "-c", script], capture_output=True,
                              text=True, timeout=timeout_s)
        if proc.returncode == 0:
            found = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        found = []
    rows = []
    for udid, cfg in devices()["cameras"].items():
        rows.append({
            "udid": udid,
            "name": cfg["name"],
            "kind": cfg["kind"],
            "index": found.index(udid) if udid in found else None,
            "present": udid in found,
        })
    return rows


def camera_tables() -> dict[str, set]:
    """{camera: tables its picture covers}: devices.json cameras[*].tables, plus the table of every arm a camera is
    calibrated for. Looking needs no calibration: recording, videos and snapshot_all(arm=...) use every camera
    that sees the table (2026-12-02: two of the four cameras on each table were never looked at)."""
    from hub import vision
    table_of = {a["name"]: a.get("table") or "" for a in arms()}
    out: dict[str, set] = {}
    for cam in devices().get("cameras", {}).values():
        name = cam.get("name")
        if not name:
            continue
        seen = set(cam.get("tables") or [])
        try:
            seen |= {table_of.get(a, "") for a in vision.calibrated_arms(name)} - {""}
        except Exception:                                # noqa: BLE001 - a broken record must not hide the camera
            pass
        out[name] = seen
    return out


def table_cameras(table: str) -> list[str] | None:
    """The cameras this table is looked through and filmed with by default (devices.json "table_cameras"; operator,
    2026-12-07, for the left table: front, side, orbbec and the two wrists), or None where none is set."""
    names = (devices().get("table_cameras") or {}).get(table)
    return list(names) if names else None


def cameras_seeing(tables) -> list[str]:
    """The cameras for these tables: each table's default set where one is set, else every camera whose picture
    covers it."""
    wanted, out = set(), set()
    for table in tables:
        chosen = table_cameras(table) if table else None
        if chosen:
            out |= set(chosen)
        else:
            wanted.add(table)
    if wanted:
        out |= {c for c, seen in camera_tables().items() if seen & wanted}
    return sorted(out)


def arms() -> list[dict]:
    """Load installed profiles, excluding templates; duplicate identities fail closed."""
    rows, sources = [], {}
    for path in sorted((ROOT / "site" / "arms").glob("*.json")):
        if path.name.endswith(".example.json"):
            continue
        profile = json.loads(path.read_text())
        name = profile["name"]
        if name in sources:
            raise ValueError(f"Duplicate arm name {name!r}: {sources[name]} and {path.name}")
        sources[name] = path.name
        # Cameras belong to the bench, not to a hand-kept list per arm: every camera in
        # site/registry/devices.json is the arm's unless the profile excludes it. A camera
        # that is added or swapped then reaches the live view and every agent at once.
        excluded = set(profile.get("cameras_exclude", []))
        profile["cameras"] = [u for u in devices()["cameras"] if u not in excluded]
        rows.append(profile)
    return rows



def tables() -> dict[str, list[str]]:
    """Table name -> the installed arms standing on it (site/arms/<name>.json "table"). A table is borrowed
    as a whole with acquire_table (hub/leases.acquire_table); an arm without "table" belongs to none."""
    out: dict[str, list[str]] = {}
    for profile in arms():
        if profile.get("table") and not profile.get("_status", "").startswith("placeholder"):
            out.setdefault(profile["table"], []).append(profile["name"])
    return out


if __name__ == "__main__":
    print(json.dumps({"can": can_status(), "cameras": cameras(),
                      "arms": [a["name"] for a in arms()]}, indent=2))
