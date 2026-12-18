# WetRobo v2

A harness that lets AI coding agents (Codex, Claude Code, or a local model) operate robot arms on a lab bench,
and keeps what they learn so the next agent starts ahead.

It was built on one bench with four AgileX Piper arms. It is published so that you can run it on **your own
robot**: nothing in `hub/` names a lab, and everything about one bench lives in `site/`.

## What it gives an agent

- **Leases.** An arm (or a whole table) moves only for the agent that holds its lease; anyone can stop it.
- **A motion API** (`hub.motion.Arm`): Cartesian moves in metres, pointing, wrist roll, timed gripper closes,
  descents that stop on contact. Torque and tracking are watched during every move.
- **Cameras** through one broker: snapshots of every view, depth, segmentation, camera-to-arm calibration that
  the hub measures and re-checks itself.
- **Tools over MCP** (`hub/mcp_server.py`): the same tools for every agent, listed in the agent's instructions.
- **Workspaces.** Each member's agent works in its own git worktree of `api/`; what works is shared with everyone.
- **Records.** Every run is recorded (cameras, arm states, the agent's session), can be replayed, and can be made
  into a video.

## What is in this repository

| folder | what it is |
|---|---|
| `hub/` | the harness: leases, motion, cameras, calibration, the MCP server, the monitor page, tests |
| `api/` | skills and tools agents built on the first bench, by function (`grasp/`, `cap/`, `carry/`, `see/`, ...) |
| `site/` | **your bench**: arms, cameras, calibration. Here it holds an example only |
| `admin/` | set-up scripts (hardware detection, measuring an arm, adding members) |
| `vendor/` | arm drivers and models (Piper, SO-101), and the robot kit's modules that older skills import (`vendor/kit`) |
| `benchmark/` | tasks for comparing models on the same bench |
| `docs/` | how to deploy and run it |

Run records, pictures and this lab's own settings are not included.

## Using it on your robot

Cloning this repository is all you need; nothing else is fetched from the lab that wrote it.

```bash
git clone https://github.com/tsudalab/WetRobo-v2 wetrobo
bash wetrobo/admin/site/new_site.sh <your-site> --robot piper     # or --robot so101
```

The script (Ubuntu 22.04) installs the Python environment, writes your bench's own `site/`, builds the index of
skills, opens a workspace for your agent and registers the hub as a service. It moves nothing. Then:

1. Plug in the arm and cameras: `python3 admin/site/detect_hardware.py --write`.
2. Start it: `systemctl --user enable --now wetrobo-hub`. The monitor page is on port 8090.
3. With a person watching, bring the arm up and calibrate each camera to it
   (`python3 hub/calibrate.py --arm arm1`): [docs/DEPLOY.md](docs/DEPLOY.md), "A new bench".
4. Start your agent in the workspace the script printed. It reads `AGENTS.md` there and reaches the hub's
   tools over MCP (`hub/mcp_server.py`).

Without the script, `python3 hub/newsite.py <your-site> --robot piper|so101 --replace` writes `site/` alone.

Another kind of arm needs a driver that answers the same calls as `vendor/so101_control` does, and a profile in
`site/arms/` (templates: `piper.example.json`, `so101.example.json`).

## Tests

```bash
python -m pytest -q hub/tests
```

## More

- [docs/OPERATIONS.md](docs/OPERATIONS.md): how the hub runs, joining as a member, sharing an arm.
- [docs/FIND_API.md](docs/FIND_API.md): how agents find an existing skill before writing a new one.
- [hub/agent/WORKING.md](hub/agent/WORKING.md): what the agents are told.
