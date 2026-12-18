"""A member who has not signed in to Codex is told how, on every login (2026-11-09)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import join


def test_reminder_until_signed_in(tmp_path):
    assert "codex login --device-auth" in join.signin_reminder(tmp_path)
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "auth.json").write_text("{}")
    assert join.signin_reminder(tmp_path) == ""
