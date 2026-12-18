"""A new lab's own files, written from nothing but its name: site/registry/site.json, devices.json, site/arms/arm1.json.

    python3 hub/newsite.py <site> --robot piper|so101          (admin/site/new_site.sh, step 3)

One clone of this repository is all a bench needs: the arm runs on the hub's own code (hub/rt/), and the robot
kit's modules that older scripts under api/ import by the kit's names come with it (vendor/kit/), so the arm
profile's "checkout" points there. --kit <path> is still taken, for a lab that keeps its own kit beside the hub.

A hub is cloned with the files of the lab it came from under site/: that lab's archive and its hosts, its Slack
channels, its cameras and their calibration, each of its arms' measured values. None of that is true of another
lab. This writes the new lab's own instead and takes the other lab's away:

- site.json: written new, key by key (never the old file with keys removed: a key added later at the first lab
  would travel silently - on 2026-12-07 a copy still held the first lab's relay host, its archive path and
  another bench's address). What a lab adds for itself afterwards is listed in docs/DEPLOY.md, "What belongs
  to a lab".
- devices.json: empty; admin/site/detect_hardware.py fills it.
- calibration/: emptied; light.json: removed (the first lab's bench light).
- arms: one arm, arm1, from the template for its kind (site/arms/piper.example.json, so101.example.json): the
  model's values and start values, without anything measured on a particular arm or saying where one stands -
  no CAN adapter serial (with another bench's, the new arm would never be found), no table, wrist reach, table
  height, gripper mount angle, torque model, and none of the notes that tell one arm's history. Each value left
  out has a note saying how to measure it here. new_piper_profile() made the Piper template from the first
  lab's arm1.
- README.md: the new lab's own, in place of the first lab's.
- the links the units under api/ still reach the old layout by (registry -> site/registry, arms -> site/arms,
  ...): made if missing. They exist on the first lab's machine only, outside git.

Run again on a bench that already has its own files, it changes nothing. hub/tests/test_portable.py checks that
what it writes names nothing of the lab it was copied from.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# old top-level names -> where they live since the layout of 2026-12-01 (admin/layout_20261201/README.md)
COMPAT_LINKS = {"registry": "site/registry", "arms": "site/arms", "bin": "admin/bin", "printer": "admin/printer",
                "sam3": "admin/sam3", "examples": "admin/examples", "tasks": "api/tasks", "proven": "api/tasks/proven",
                "designs": "api/parts"}

# what a Piper's profile keeps from the arm it is copied from: the model's own values and start values that the
# hub corrects by itself. Everything else is that arm's own and is left out.
PIPER_KEEP = ("rpc_port", "backend_port", "conda_env", "server_args", "side", "home_q_rad", "zero_q_rad",
              "pose_preserve_joints", "home_preserve_joints", "zero_preserve_joints", "driven_joints",
              "achieved_fraction", "torque_headroom")
PIPER_NOTES = {
    "home_note": "copied as a start from the lab this bench was set up from; check it with a person watching "
                 "(admin/site/home_check.py) and re-measure on this arm",
    "zero_note": "the folded pose; check it on this arm before the first move (docs/DEPLOY.md, 'A new bench')",
    "reach_note": "measure on this arm: python3 admin/site/measure_wrist_reach.py arm1 --write",
    "achieved_fraction_note": "start values copied from another arm; move_to corrects them online after every move",
    "torque_headroom_note": "copied from another arm as a start: the normal peaks and rises are that arm's, not "
                            "this one's; python3 hub/selftest.py measures them here",
    "torque_model_note": "none yet: fit on this arm's own motion logs with admin/site/fit_torque_model.py; until "
                         "then moves are watched without the gravity share taken off (hub/motion.py)",
}


README = """# site/ — this bench ({site})

This folder is **this bench's own description**. Everything in it is true of this bench and of no other; the
code under `hub/` and `admin/` names no lab and reads what it needs from here.

Written by `hub/newsite.py` when the bench was set up: nothing in it was taken from the lab the hub was cloned
from. It starts nearly empty and fills as the bench is brought up (docs/DEPLOY.md, "A new bench").

| path | what it holds |
|---|---|
| `registry/site.json` | the bench's name and role, where its monitor is reached; later its archive, GPU cluster, Slack channels, operator (docs/DEPLOY.md, "What belongs to a lab, and where it lives") |
| `registry/devices.json` | CAN adapters and cameras by USB path / UDID: `python3 admin/site/detect_hardware.py --write` |
| `registry/calibration/` | each camera's transform to the arm: `python3 hub/calibrate.py --arm arm1` |
| `arms/arm1.json` | the arm ({robot}): model values and start values now; each `*_note` says how to measure what is missing |
| `arms/*.example.json` | templates, the same at every lab |
| `registry/relevance.json`, `registry/capabilities/` | the lab's shared knowledge; they follow the home site with the code |

Rules: a value that is this bench's own goes here, never into `hub/` or `admin/`; no secrets (they are in
`state/secrets/`); measured values are written by the tool that measured them; what the bench produces is in
`state/`, not here.
"""


def ensure_links(root: Path = ROOT) -> list[str]:
    """Make the old layout's top-level names that are missing; returns the ones made."""
    made = []
    for name, target in COMPAT_LINKS.items():
        link = root / name
        if link.exists() or link.is_symlink() or not (root / target).exists():
            continue
        link.symlink_to(target)
        made.append(name)
    exclude = root / ".git" / "info" / "exclude"
    if made and exclude.parent.is_dir():                 # the links are this checkout's own, never committed
        have = exclude.read_text().splitlines() if exclude.is_file() else []
        with exclude.open("a") as fh:
            fh.writelines(f"/{name}\n" for name in made if f"/{name}" not in have)
    return made


def new_site_json(site: str, kit: str = "", source: dict | None = None) -> dict:
    """The new lab's site.json, written key by key: nothing of `source` (the lab it was copied from) but its name."""
    out = {
        "_comment": "Values for this site only. Every other site has its own copy; the agent's working agreement "
                    "(hub/agent/WORKING.md) never names any of them. What may be set here: docs/DEPLOY.md, "
                    "'What belongs to a lab'.",
        "name": site,
        "location": f"Robot bench ({site})",
        "monitor_url": "http://localhost:8090",
        "role": "member",
        **({"kit": kit} if kit else {}),
        "path_check": False,
        "path_check_note": "false: a touch stops the arm (torque and tracking guards) and nothing is checked "
                           "beforehand; set true when something fragile stands on the bench",
    }
    source = source or {}
    if source.get("name") and source.get("name") != site:
        out["home_name"] = source["name"]
    return out


def new_piper_profile(source_arm: dict, site: str, kit: str = "") -> dict:
    """arm1 for a new bench's Piper: the model's values and start values of `source_arm`, nothing measured on it."""
    arm = {"name": "arm1", "label": f"Piper ({site})", "can_usb_port": "<admin/site/detect_hardware.py --write>",
           **({"checkout": kit} if kit else {}), "cameras": []}
    arm.update({k: source_arm[k] for k in PIPER_KEEP if k in source_arm})
    limits = source_arm.get("limits") or {}
    arm["limits"] = {k: limits[k] for k in ("torque_Nm", "torque_strikes", "max_segment_rad", "max_step_m") if k in limits}
    arm["limits"]["tool_roll_note"] = ("no tool_roll_joint_rad yet: the roll tools plan with the model's range, which "
                                       "is wider than any real wrist turns; measure it before cap work "
                                       "(admin/site/measure_wrist_reach.py arm1 --write)")
    gripper = source_arm.get("gripper") or {}
    arm["gripper"] = {k: gripper[k] for k in ("empty_closed_ratio", "open_ratio", "max_opening_m") if k in gripper}
    arm["gripper"]["max_opening_note"] = ("copied as a start: set the full opening of the gripper on this arm (the "
                                          "stock Piper gripper opens 0.07 m, the wider one 0.10 m) and the closed "
                                          "and open ratios it reports when empty")
    tool = source_arm.get("tool") or {}
    arm["tool"] = {k: tool[k] for k in ("gripper", "jaw_point_link6_m", "jaw_tip_link6_m", "source", "redo_when")
                   if k in tool}
    arm["tool"]["gripper"] = "stock Piper parallel gripper (assumed: confirm on this arm)"
    arm["tool"]["mount_rotation_note"] = "measure on this arm: python3 hub/calibrate.py --mount --record"
    frame = source_arm.get("frame") or {}
    arm["frame"] = {k: frame[k] for k in ("vertical_m",) if k in frame}
    arm["frame"]["note"] = ("the kit's model mounts the arm as on a humanoid's shoulder, so the robot frame is tilted "
                            "45 degrees: true up is vertical_m, not +z")
    arm["frame"]["table_up_note"] = "measure on this bench: python3 admin/site/measure_table_height.py arm1 --write"
    arm.update(PIPER_NOTES)
    return arm


def kit_of(root: Path, kit: str = "") -> str:
    """The folder whose robot/, rollout/ and src/ older scripts import (their arm profile's "checkout"): the one
    given, or the kit's modules that come with this repository (vendor/kit/README.md)."""
    own = root / "vendor" / "kit"
    return kit or (str(own.resolve()) if own.is_dir() else "")


def write(root: Path, site: str, robot: str, kit: str = "", replace: bool = False) -> dict:
    """Write the new lab's files under root/site; returns what was done. A registry already named `site` is left;
    one of a hub that has already run under another name (state/supervisor.json is there) is replaced only with
    `replace`, since that would take a working bench's own cameras, calibration and arms away."""
    reg, arms = root / "site" / "registry", root / "site" / "arms"
    kit = kit_of(root, kit)
    try:
        source = json.loads((reg / "site.json").read_text())
    except (OSError, ValueError):
        source = {}
    links = ensure_links(root)
    if source.get("name") == site:
        return {"site": site, "written": False, "why": f"the registry already belongs to {site}: left as it is",
                "links_made": links}
    if (root / "state" / "supervisor.json").is_file() and not replace:
        raise SystemExit(f"this hub has already run as {source.get('name')!r}: its site/ files are that bench's own "
                         f"(cameras, calibration, arms). To set up {site!r}, clone the hub afresh; to really replace "
                         f"them here, add --replace.")
    reg.mkdir(parents=True, exist_ok=True)
    arms.mkdir(parents=True, exist_ok=True)
    if robot == "so101":
        arm = json.loads((arms / "so101.example.json").read_text())
    elif (arms / "piper.example.json").is_file():
        arm = json.loads((arms / "piper.example.json").read_text())
        arm.pop("_comment", None)
        arm.update(label=f"Piper ({site})", **({"checkout": kit} if kit else {}))
        if not kit:
            arm.pop("checkout", None)
    else:                                               # an older clone without the template
        first = sorted(p for p in arms.glob("arm*.json"))
        if not first:
            raise SystemExit("no Piper profile to start from under site/arms/ (piper.example.json)")
        arm = new_piper_profile(json.loads(first[0].read_text()), site, kit)
    arm["name"] = "arm1"
    (reg / "site.json").write_text(json.dumps(new_site_json(site, kit, source), indent=2, ensure_ascii=False) + "\n")
    (reg / "devices.json").write_text(json.dumps(
        {"_comment": "this bench's hardware by USB path and camera UDID; python3 admin/site/detect_hardware.py --write",
         "can_adapters": {}, "cameras": {}}, indent=2) + "\n")
    removed = []
    for path in sorted((reg / "calibration").rglob("*")) if (reg / "calibration").is_dir() else []:
        if path.is_file():                              # another lab's cameras, not this bench's
            path.unlink()
            removed.append(str(path.relative_to(root)))
    for name in ("light.json",):                        # another lab's bench light
        if (reg / name).is_file():
            (reg / name).unlink()
            removed.append(f"site/registry/{name}")
    for path in arms.glob("arm*.json"):
        path.unlink()
    (arms / "arm1.json").write_text(json.dumps(arm, indent=2, ensure_ascii=False) + "\n")
    (root / "site" / "README.md").write_text(README.format(site=site, robot="Piper" if robot == "piper" else "SO-101"))
    return {"site": site, "robot": robot, "written": True, "set_up_from": source.get("name"),
            "removed": len(removed), "links_made": links}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("site")
    p.add_argument("--robot", required=True, choices=["piper", "so101"])
    p.add_argument("--kit", default="", help="a kit checkout of the lab's own; default: vendor/kit of this clone")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--replace", action="store_true", help="replace the site/ files of a hub that has already run "
                                                           "under another name")
    a = p.parse_args(argv)
    print(json.dumps(write(a.root, a.site, a.robot, a.kit, a.replace), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
