"""A bench with one robot may run without leases (partnerlab, 2026-11-07)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import leases, so101  # noqa: E402


def test_required_follows_site_json(monkeypatch, tmp_path):
    (tmp_path / "site" / "registry").mkdir(parents=True)
    monkeypatch.setattr(leases, "ROOT", tmp_path)
    (tmp_path / "site" / "registry" / "site.json").write_text(json.dumps({"name": "x"}))
    assert leases.required() is True
    (tmp_path / "site" / "registry" / "site.json").write_text(json.dumps({"name": "x", "leases": False}))
    assert leases.required() is False
    assert leases.check("arm1", "") is True


def test_so101_moves_without_a_lease_when_none_is_required(monkeypatch):
    a = so101.SO101Arm("arm1", {"api_url": "http://fake", "gripper_open_percent": 40.0})
    monkeypatch.setattr(leases, "required", lambda: False)
    monkeypatch.setattr(leases, "active", lambda *a, **k: (_ for _ in ()).throw(AssertionError("looked up a lease")))
    a._check_lease()


def test_arm_tools_answer_at_once_without_leases(monkeypatch):
    from hub import mcp_server
    monkeypatch.setattr(leases, "required", lambda: False)
    monkeypatch.setattr(leases, "acquire", lambda *a, **k: (_ for _ in ()).throw(AssertionError("leased")))
    assert mcp_server.tool_acquire_arm({"arm": "arm1"})["leases_used"] is False
    assert mcp_server.tool_renew_arm({"arm": "arm1", "token": ""})["leases_used"] is False
    assert mcp_server.tool_release_arm({"arm": "arm1"})["leases_used"] is False
