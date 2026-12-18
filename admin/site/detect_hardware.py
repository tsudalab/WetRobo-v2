"""List this machine's robot hardware by stable identity, and optionally write it down.

CAN adapters by USB port path (`ip -details link show type can`, parentdev), iPhones
by UDID (`idevice_id -l`). Never by enumeration order (can0/can1, camera index).

    python3 admin/site/detect_hardware.py            # show
    python3 admin/site/detect_hardware.py --write    # site/registry/devices.json + site/arms/arm1.json
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def can_adapters() -> list[dict]:
    out = subprocess.run(["ip", "-details", "link", "show", "type", "can"], capture_output=True, text=True).stdout
    found, current = [], None
    for line in out.splitlines():
        m = re.match(r"^\d+:\s+([^:@]+)", line)
        if m:
            current = {"interface": m.group(1)}
            found.append(current)
        m = re.search(r"parentdev\s+(\S+)", line)
        if m and current is not None:
            current["usb_port"] = m.group(1)
    return found


def iphones() -> list[dict]:
    ids = subprocess.run(["idevice_id", "-l"], capture_output=True, text=True).stdout.split()
    out = []
    for udid in ids:
        name = subprocess.run(["ideviceinfo", "-u", udid, "-k", "DeviceName"], capture_output=True, text=True).stdout.strip()
        model = subprocess.run(["ideviceinfo", "-u", udid, "-k", "ProductType"], capture_output=True, text=True).stdout.strip()
        out.append({"udid": udid, "device_name": name, "model": model})
    return out


def main() -> int:
    cans, phones = can_adapters(), iphones()
    print(json.dumps({"can": cans, "iphones": phones}, indent=2, ensure_ascii=False))
    if "--write" not in sys.argv:
        return 0
    devices = json.loads((ROOT / "site" / "registry" / "devices.json").read_text())
    for i, c in enumerate(cans):
        if c.get("usb_port"):
            devices["can_adapters"][c["usb_port"]] = {"interface": "can_right" if i == 0 else f"can_{i}",
                                                      "bitrate": 1000000}
    names = ["side", "overhead", "head"]
    for i, p in enumerate(phones):
        devices["cameras"].setdefault(p["udid"], {"name": names[i] if i < len(names) else f"camera{i}",
                                                  "kind": "lidar" if "Pro" in p.get("model", "") else "truedepth",
                                                  "note": f"{p['device_name']} ({p['model']}); check the name and kind"})
    (ROOT / "site" / "registry" / "devices.json").write_text(json.dumps(devices, indent=2, ensure_ascii=False) + "\n")
    arm_path = ROOT / "site" / "arms" / "arm1.json"
    arm = json.loads(arm_path.read_text())
    if cans and cans[0].get("usb_port"):
        arm["can_usb_port"] = cans[0]["usb_port"]
    arm["cameras"] = [p["udid"] for p in phones]
    arm_path.write_text(json.dumps(arm, indent=2, ensure_ascii=False) + "\n")
    print("written: site/registry/devices.json, site/arms/arm1.json — check the camera names (side/overhead) by looking")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
