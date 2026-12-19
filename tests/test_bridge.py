import json

import bridge
import voicedive_mcp as mcp


def test_mailbox_roundtrip(tmp_path):
    box = tmp_path / "inbox.jsonl"
    a = bridge.send(box, "install", "please install owner/repo", repo="owner/repo")
    assert [i["id"] for i in bridge.unread(box)] == [a["id"]]
    assert bridge.unread(box) == []                      # marked read


def test_mcp_protocol(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, "OUTBOX", tmp_path / "outbox.jsonl")
    init = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert init["result"]["serverInfo"]["name"] == "voicedive"
    names = [t["name"] for t in mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
    assert {"voicedive_status", "voicedive_inbox", "voicedive_say", "voicedive_recent", "voicedive_memory"} <= set(names)
    r = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "voicedive_say", "arguments": {"text": "hello"}}})
    assert json.loads(r["result"]["content"][0]["text"])["text"] == "hello"
    assert bridge.unread(tmp_path / "outbox.jsonl")[0]["text"] == "hello"
    assert mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    err = mcp.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope"}})
    assert err["result"]["isError"]
