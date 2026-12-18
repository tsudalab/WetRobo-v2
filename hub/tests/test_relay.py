"""hub/relay.py: never hammers the jump host (it blocks addresses after failed logins)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import relay


def test_auth_failure_waits_hours():
    assert relay.classify("user@cluster: Permission denied (publickey).") == "auth"
    assert relay.next_wait("auth", 1, 60) == relay.AUTH_WAIT_S >= 3600


def test_backoff_grows_and_caps():
    w = relay.MIN_WAIT_S
    for _ in range(10):
        w = relay.next_wait("other", 5, w)
    assert w == relay.MAX_WAIT_S


def test_long_connection_reconnects_soon():
    assert relay.next_wait("other", 3600, relay.MAX_WAIT_S) == relay.MIN_WAIT_S


def test_port_taken_is_its_own_kind():
    assert relay.classify("Error: remote port forwarding failed for listen port 22022") == "port"


def test_tunnel_binds_loopback_only():
    cmd = relay.command({"host": "cluster-login", "remote_port": 22022})
    assert "127.0.0.1:22022:localhost:22" in cmd and "BatchMode=yes" in cmd and "ControlPath=none" in cmd
