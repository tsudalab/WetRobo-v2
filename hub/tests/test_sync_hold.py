"""A bench can hold its code while experiments run (site.json "hold_code_updates")."""
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import sync


def test_github_bench_holds_code():
    with patch.object(sync, "site", return_value={"name": "partnerlab", "hold_code_updates": "until told"}), \
         patch.object(sync, "code_from_branch", side_effect=AssertionError("must not pull")):
        out = sync.round_member()
    assert out["code"] == "held" and out["reason"] == "until told"


def test_no_hold_pulls_as_before():
    with patch.object(sync, "site", return_value={"name": "partnerlab"}), \
         patch.object(sync, "code_from_branch", return_value={"code": "updated"}) as pull:
        out = sync.round_member()
    assert pull.called and out["code"] == "updated"
