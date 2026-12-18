# site/ — this bench (yourbench)

This folder is **this bench's own description**. Everything in it is true of this bench and of no other; the
code under `hub/` and `admin/` names no lab and reads what it needs from here.

Written by `hub/newsite.py` when the bench was set up: nothing in it was taken from the lab the hub was cloned
from. It starts nearly empty and fills as the bench is brought up (docs/DEPLOY.md, "A new bench").

| path | what it holds |
|---|---|
| `registry/site.json` | the bench's name and role, where its monitor is reached; later its archive, GPU cluster, Slack channels, operator (docs/DEPLOY.md, "What belongs to a lab, and where it lives") |
| `registry/devices.json` | CAN adapters and cameras by USB path / UDID: `python3 admin/site/detect_hardware.py --write` |
| `registry/calibration/` | each camera's transform to the arm: `python3 hub/calibrate.py --arm arm1` |
| `arms/arm1.json` | the arm (Piper): model values and start values now; each `*_note` says how to measure what is missing |
| `arms/*.example.json` | templates, the same at every lab |
| `registry/relevance.json`, `registry/capabilities/` | the lab's shared knowledge; they follow the home site with the code |

Rules: a value that is this bench's own goes here, never into `hub/` or `admin/`; no secrets (they are in
`state/secrets/`); measured values are written by the tool that measured them; what the bench produces is in
`state/`, not here.
