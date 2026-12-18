# Existing arm backend recovery

Diagnosed on 2026-10-24 during the ten-second microscope/flask transfer task.
`find_api("coned existing server port adopt")` identified `hub/coned.py` as the
existing startup manager; the shared module was extended, not duplicated.

## Evidence

An existing `robot.cone_e` process (PID 237741, started 2026-10-02) owned backend
port 18081. `coned` repeatedly spawned `hub.rt.cone_e` processes which constructed
their CAN interfaces before failing the RPC bind with `Address already in use`.
Their exit logged `Set to damping before exit`. Across these repeated starts,
uncommanded joint changes were visible in public arm status. The operator had
confirmed they were not touching the arm. This is a demonstrated duplicate
startup/control interaction; it does not establish every earlier fault's cause.

The correction reads and adopts an already listening backend without CAN mode
changes, `init`, or hold commands. Unresponsive occupied ports are reported
without launching another hardware client. A free port uses original bring-up.
No motion limit, gain, collision policy, lease rule or task threshold changes.

Six robot-free tests pass. After restarting only the faulty startup manager,
the supervisor's new coned process (PID 4179580) logged `adopted=true` twice;
the latest status timestamp was unix 1792813698.877. Public status at 1792813704.552 matched all
six joint values from 1792813670.782, with gripper ratio 0.4671. No transfer
command was issued. This proves adoption and an initial stable observation
interval; it is not payload transfer or ten-second performance certification.

The live backend is still the existing server. Migrating it to the hub-native
server needs its own controlled handover after supported release; do not run
two hardware clients at once.

## Reuse

The hub implementation is `hub/coned.py`; `coned.patch` preserves this change
for review. The normal supervisor loads it. No run's poses or backend port are
hard-coded; the arm registry provides the port.

Run regression tests with the hub importable:

```bash
PYTHONPATH=/path/to/hub python -m pytest -q experiments/hub_controller_recovery/test_coned_existing.py
```

The calibration watcher was restarted during its earlier run. Its lease
acquired at 1792813445.309 remained, and its last motion file ended mid-baseline
at 1792813492.875. Its replacement watcher started afterward. The agent queued
normally and requested operator authorization to release that remaining lease.
No other owner's lease was changed.
