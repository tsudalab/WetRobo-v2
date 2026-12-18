"""benchmark/speed.py: what a model server gives, measured against a small stand-in server."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmark"))
import speed  # noqa: E402


class Server(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Server.seen.append(body)
        words = sum(len(str(m["content"]).split()) for m in body["messages"])
        thinking = not (body.get("chat_template_kwargs") or {}).get("enable_thinking") is False
        out = {"choices": [{"message": {"role": "assistant", "content": "ok"}}],
               "usage": {"prompt_tokens": words, "completion_tokens": min(body["max_tokens"], 900 if thinking else 20)}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def test_the_measurements_use_the_plain_request_and_the_first_action_the_models_own(tmp_path, monkeypatch):
    Server.seen = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(speed, "RESULTS", tmp_path / "speed.jsonl")
    conf = {"base_url": f"http://127.0.0.1:{httpd.server_port}/v1", "model": "m",
            "request": {"reasoning_effort": "medium"}, "plain_request": {"chat_template_kwargs": {"enable_thinking": False}}}
    try:
        row = speed.run("m-here", conf, label="stand-in")
    finally:
        httpd.shutdown()
    assert "error" not in row, row
    assert set(row["streams"]) == {"1", "4", "8", "16"} and row["streams"]["16"]["ok"] == 16
    assert row["long_prompt"]["tokens"] > 5000 and row["first_action"]["tokens"] == 900      # the model's own habit shows
    assert row["one_stream_tok_s"] > 0
    turn = [b for b in Server.seen if b["messages"][0]["role"] == "system"]
    assert len(turn) == 1 and turn[0].get("reasoning_effort") == "medium" and "chat_template_kwargs" not in turn[0]
    assert all((b.get("chat_template_kwargs") or {}).get("enable_thinking") is False for b in Server.seen if b is not turn[0])
    assert json.loads(speed.RESULTS.read_text())["label"] == "stand-in"
    assert "stand-in" in speed.show(speed.rows(), markdown=True)


def test_a_server_that_is_not_there_is_a_row(tmp_path, monkeypatch):
    monkeypatch.setattr(speed, "RESULTS", tmp_path / "speed.jsonl")
    row = speed.run("gone", {"base_url": "http://127.0.0.1:9/v1", "model": "m"})
    assert row["error"] and "gone" in speed.show(speed.rows())
