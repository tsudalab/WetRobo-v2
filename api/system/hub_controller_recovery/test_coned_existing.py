"""Robot-free ownership regression tests for coned; added 2026-10-24.

Exercise the shared module, not a copy. Existing RPC listeners must never
trigger CAN setup, init, or a second backend process.
"""
import errno
from pathlib import Path
import sys
from unittest.mock import Mock, MagicMock

import pytest

# The promotion runner starts in a workspace without PYTHONPATH. Find the
# containing hub checkout instead of embedding this site's absolute path.
for parent in Path(__file__).resolve().parents:
    if (parent / "hub" / "coned.py").is_file():
        sys.path.insert(0, str(parent))
        break
from hub import coned
from hub.rt import rpc


PROFILE = {"name": "test_arm", "backend_port": 12345, "can_usb_port": "test_usb"}


@pytest.mark.parametrize("feedback", [[0.] * 6, [float("nan")] * 6, [0.] * 5])
def test_existing_listener_never_commands_or_starts(monkeypatch, feedback):
    monkeypatch.setattr(coned.socket, "create_connection", Mock(return_value=MagicMock()))
    client = Mock()
    client.get_right_joint_positions.return_value = feedback
    monkeypatch.setattr(rpc, "RPCClient", Mock(return_value=client))
    setup, start, init = Mock(), Mock(), Mock()
    monkeypatch.setattr(coned, "set_can_control_mode", setup)
    monkeypatch.setattr(coned, "start_server", start)
    monkeypatch.setattr(coned, "initialise", init)
    proc, report = coned.start_or_adopt(PROFILE)
    assert proc is None and report["adopted"]
    setup.assert_not_called()
    start.assert_not_called()
    init.assert_not_called()
    client.init.assert_not_called()
    client.socket.close.assert_called_once_with(linger=0)
    client.context.term.assert_called_once()


def test_unresponsive_listener_keeps_ownership(monkeypatch):
    monkeypatch.setattr(coned.socket, "create_connection", Mock(return_value=MagicMock()))
    client = Mock()
    client.get_right_joint_positions.side_effect = TimeoutError("busy")
    monkeypatch.setattr(rpc, "RPCClient", Mock(return_value=client))
    setup = Mock(side_effect=AssertionError("must not touch CAN"))
    monkeypatch.setattr(coned, "set_can_control_mode", setup)
    _, report = coned.start_or_adopt(PROFILE)
    assert report["adopted"] and not report["running"]
    assert "busy" in report["error"]


def test_free_port_uses_original_bringup(monkeypatch):
    monkeypatch.setattr(coned.socket, "create_connection",
                        Mock(side_effect=ConnectionRefusedError(errno.ECONNREFUSED, "refused")))
    monkeypatch.setattr(coned.registry, "DEVICES", {"can_adapters": {"test_usb": {"interface": "test_can"}}})
    setup, start, init = Mock(return_value="ready"), Mock(return_value=Mock(pid=123)), Mock(return_value={"initialised": True})
    monkeypatch.setattr(coned, "set_can_control_mode", setup)
    monkeypatch.setattr(coned, "start_server", start)
    monkeypatch.setattr(coned, "initialise", init)
    monkeypatch.setattr(coned.time, "sleep", Mock())
    proc, report = coned.start_or_adopt(PROFILE)
    assert proc.pid == 123 and report["initialised"]
    setup.assert_called_once_with("test_can")
    start.assert_called_once_with(PROFILE)
    init.assert_called_once_with(PROFILE)


def test_indeterminate_connect_does_not_start_backend(monkeypatch):
    monkeypatch.setattr(coned.socket, "create_connection", Mock(side_effect=TimeoutError("uncertain")))
    setup = Mock(side_effect=AssertionError("must not touch CAN"))
    monkeypatch.setattr(coned, "set_can_control_mode", setup)
    _, report = coned.start_or_adopt(PROFILE)
    assert report["adopted"] and not report["running"]
