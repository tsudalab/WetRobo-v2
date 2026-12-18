"""The daily digest is Japanese (operator, 2026-11-11) and survives a missing translator."""
import subprocess
import sys
import json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import digest


def test_headings_are_japanese():
    text = digest.build(24, remote=False)
    assert text.startswith("# WetRobo 日次まとめ")


def test_translation_failure_keeps_the_text():
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("codex", 1)
    with patch.object(digest.subprocess, "run", boom):
        assert digest.translate_ja("# x\n\n- y\n") == "# x\n\n- y\n"


def test_promotions_are_listed():
    log = "11/11 15:29\tPromote from labowner: skills/a/SKILL.md, experiments/b.py\n"
    with patch.object(digest.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, log, "")):
        assert digest._promotions(0) == ["11/11 15:29 labowner → shared: skills/a/SKILL.md, experiments/b.py"]


def test_the_digest_says_nothing_about_the_paper():
    quiet = lambda *a, **k: []
    with patch.object(digest, "_pending_approvals", lambda: ["カメラ `side` を校正してよいか", "昇格申請 `p-9`（labowner）: figures for the paper"]), \
         patch.object(digest, "_promotions", quiet), patch.object(digest, "_new_skills", quiet), \
         patch.object(digest, "_trials", quiet), patch.object(digest, "_contradictions", quiet), \
         patch.object(digest, "_notes", quiet), \
         patch.object(digest, "_knowledge", lambda s: (["[7] Only the successful sealed run is published"], ["[8] Close slower after a guard stop"])), \
         patch.object(digest, "_remote", lambda h: ["（決定）", "論文用の E3g を保管", "（校正）", "side を校正"]):
        text = digest.build(24)
    assert "カメラ `side`" in text and "[8] Close slower" in text and "side を校正" in text and "（校正）" in text
    for gone in ("paper", "論文", "sealed run", "記録された決定", "（決定）"):
        assert gone not in text


def _publish(tmp_path, site: dict):
    """digest.publish() with a site.json of the test's own (the bench's real one decides whether it posts)."""
    (tmp_path / "site" / "registry").mkdir(parents=True)
    (tmp_path / "site" / "registry" / "site.json").write_text(json.dumps(site))
    posted = []
    with patch.object(digest, "build", lambda hours: "# d\n\n## a\n\n- keep\n"), \
         patch.object(digest, "translate_ja", lambda t: t + "\n## b\n\n- 論文の話\n"), \
         patch.object(digest, "OUT", tmp_path / "out"), patch.object(digest, "ROOT", tmp_path), \
         patch("hub.slackpost.post_text", lambda t: posted.append(t) or {"posted": True}):
        out = digest.publish()
    return out, posted


def test_what_is_written_and_posted_is_the_same_text(tmp_path):
    out, posted = _publish(tmp_path, {"digest_post": True})
    written = Path(out["written"]).read_text()
    assert written == posted[0] == "# d\n\n## a\n\n- keep\n"


def test_the_digest_is_written_but_not_posted_unless_the_site_says_so(tmp_path):
    out, posted = _publish(tmp_path, {})                   # operator 2026-11-25: the raw digest stays a file
    assert posted == [] and out["slack"]["posted"] is False
    assert Path(out["written"]).read_text() == "# d\n\n## a\n\n- keep\n"
