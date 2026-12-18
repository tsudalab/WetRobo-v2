"""Every picture of one camera comes with the table's other cameras.

Operator, 2026-12-16: "the cameras that could be used are often not used. Can every picture taken come with all
the pictures of that table?" The sheet itself is see/multiview_snapshot/table_sheet.py; here, that the hub hands
it over with a one-camera picture, before it, and can leave it out.
"""
import base64
import io
import json
import sys
import types

from PIL import Image

from hub import mcp_server, registry


def _jpeg(colour) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 24), colour).save(out, "JPEG")
    return out.getvalue()


def _call(monkeypatch, args, sheet=lambda camera: (_jpeg((0, 200, 0)), {"table_views": ["phone5"], "not_shown": {}}),
          name="look"):
    monkeypatch.setitem(sys.modules, "table_sheet", types.SimpleNamespace(sheet=sheet))
    monkeypatch.setitem(mcp_server.BY_NAME, name, lambda a: {
        "camera": "head", "image_base64": base64.b64encode(_jpeg((200, 0, 0))).decode(), "image_mime": "image/jpeg"})
    reply = mcp_server.respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": name, "arguments": args}})
    content = reply["result"]["content"]
    return [c["type"] for c in content], json.loads(content[0]["text"]), content


def test_a_look_comes_with_the_tables_other_cameras_before_it(monkeypatch):
    monkeypatch.setattr(registry, "site", lambda: {})
    kinds, said, content = _call(monkeypatch, {"camera": "head"})
    assert kinds == ["text", "image", "image"]
    assert said["table_views"]["table_views"] == ["phone5"]
    first = Image.open(io.BytesIO(base64.b64decode(content[1]["data"]))).convert("RGB").getpixel((5, 5))
    assert first[1] > 150 and first[0] < 80                     # the sheet first, the picture asked for last


def test_it_can_be_left_out_by_the_call_or_by_the_site(monkeypatch):
    monkeypatch.setattr(registry, "site", lambda: {})
    kinds, said, _ = _call(monkeypatch, {"camera": "head", "table_views": False})
    assert kinds == ["text", "image"] and "table_views" not in said
    monkeypatch.setattr(registry, "site", lambda: {"table_views_with_pictures": False})
    assert _call(monkeypatch, {"camera": "head"})[0] == ["text", "image"]


def test_a_sheet_that_fails_or_has_nothing_never_costs_the_picture(monkeypatch):
    monkeypatch.setattr(registry, "site", lambda: {})

    def broken(camera):
        raise OSError("a frame was replaced while it was read")
    assert _call(monkeypatch, {"camera": "head"}, sheet=broken)[0] == ["text", "image"]
    kinds, said, _ = _call(monkeypatch, {"camera": "head"},
                           sheet=lambda camera: (None, {"table_views": [], "not_shown": {"module3": "newest frame is 300 s old"}}))
    assert kinds == ["text", "image"] and "module3" in said["table_views"]["not_shown"]


def test_the_sheet_of_all_cameras_gets_no_second_sheet(monkeypatch):
    monkeypatch.setattr(registry, "site", lambda: {})
    assert _call(monkeypatch, {"camera": "head"}, name="snapshot_all")[0] == ["text", "image"]


def test_the_depth_of_the_cameras_that_have_depth_comes_as_a_second_sheet(monkeypatch):
    """Operator, 2026-12-16: with the pictures, the depth of every camera that has depth, separately, at once."""
    monkeypatch.setattr(registry, "site", lambda: {})
    both = types.SimpleNamespace(
        sheet=lambda camera: (_jpeg((0, 200, 0)), {"table_views": ["phone5"], "not_shown": {}}),
        depth_sheet=lambda camera: (_jpeg((0, 0, 200)), {"depth_views": {"head": [0.3, 0.9]}, "no_depth": {}}))
    monkeypatch.setitem(mcp_server.BY_NAME, "look", lambda a: {
        "camera": "head", "image_base64": base64.b64encode(_jpeg((200, 0, 0))).decode(), "image_mime": "image/jpeg"})

    def call(args):
        monkeypatch.setitem(sys.modules, "table_sheet", both)
        content = mcp_server.respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "look", "arguments": args}})["result"]["content"]
        return content, json.loads(content[0]["text"])
    content, said = call({"camera": "head"})
    assert [c["type"] for c in content] == ["text", "image", "image", "image"]
    assert said["depth_views"]["depth_views"] == {"head": [0.3, 0.9]}
    second = Image.open(io.BytesIO(base64.b64decode(content[2]["data"]))).convert("RGB").getpixel((5, 5))
    assert second[2] > 150 and second[0] < 80                   # pictures, then depth, then the picture asked for
    content, said = call({"camera": "head", "depth_views": False})
    assert len(content) == 3 and "depth_views" not in said
