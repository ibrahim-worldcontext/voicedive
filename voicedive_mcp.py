"""MCP server that lets Claude see and talk to VoiceDive cheaply (stdio, JSON-RPC, no extra packages).

Tools for Claude:
  voicedive_status   running?, Gemini usage, Claude weekly usage, pending GitHub actions, upgrades
  voicedive_inbox    unread messages VoiceDive left for Claude (repo-install requests, notes)
  voicedive_say      leave a message for VoiceDive; it relays/acts on it within a few seconds
  voicedive_recent   the last lines of today's conversation
  voicedive_memory   the Boss's standing instructions + VoiceDive's self-written core instructions
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402,F401  (loads .env)
import bridge  # noqa: E402

HOME = bridge.HOME


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _running() -> bool:
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "
                              "'voicedive\\\\.venv.*app.py' }).Count"], capture_output=True, text=True,
                             timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        return out not in ("", "0")
    except Exception:  # noqa: BLE001
        return False


def status() -> dict:
    usage = _read_json(HOME / "usage.json", {})
    today = usage.get(dt.date.today().isoformat(), {})
    month = dt.date.today().strftime("%Y-%m")
    month_tokens = sum(v.get("total_tokens", 0) for k, v in usage.items() if k.startswith(month))
    imp = _read_json(HOME / "improvements.json", {})
    gh = _read_json(HOME / "github-actions.json", {})
    try:
        import improve
        claude = improve.claude_usage_text()
    except Exception:  # noqa: BLE001
        claude = "unknown"
    return {
        "voicedive_running": _running(),
        "gemini_tokens_today": today.get("total_tokens", 0),
        "gemini_tokens_month": month_tokens,
        "gemini_limit_hits_today": today.get("limit_hits", 0),
        "claude_usage": claude,
        "github_pending_approval": gh.get("pending", []),
        "upgrades": imp.get("history", [])[-5:],
        "unread_for_claude": len([i for i in bridge._all(bridge.INBOX) if not i.get("read")]),
    }


def recent(n: int = 30) -> list[str]:
    f = HOME / "conversations" / f"{dt.date.today():%Y-%m-%d}.md"
    try:
        return f.read_text(encoding="utf-8").splitlines()[-int(n):]
    except OSError:
        return []


def memory() -> dict:
    core = HOME / "core" / "instructions.md"
    return {"boss_instructions": _read_json(HOME / "memory.json", []),
            "self_instructions": core.read_text(encoding="utf-8") if core.exists() else ""}


TOOLS = [
    {"name": "voicedive_status", "description": "VoiceDive's live status: running, Gemini token usage, Claude "
     "weekly usage, GitHub actions awaiting approval, recent upgrades, unread inbox count.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "voicedive_inbox", "description": "Unread messages VoiceDive left for Claude (marks them read).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "voicedive_say", "description": "Send VoiceDive a message; it relays it to the Boss or acts on it.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "voicedive_recent", "description": "Last lines of today's VoiceDive conversation log.",
     "inputSchema": {"type": "object", "properties": {"lines": {"type": "integer"}}}},
    {"name": "voicedive_memory", "description": "The Boss's standing instructions and VoiceDive's own core instructions.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def call(name: str, args: dict):
    if name == "voicedive_status":
        return status()
    if name == "voicedive_inbox":
        return bridge.unread(bridge.INBOX) or "No unread messages."
    if name == "voicedive_say":
        return bridge.send(bridge.OUTBOX, "claude", args.get("text", ""))
    if name == "voicedive_recent":
        return recent(args.get("lines", 30))
    if name == "voicedive_memory":
        return memory()
    raise ValueError(f"unknown tool {name}")


def handle(msg: dict) -> dict | None:
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None  # notification
    if method == "initialize":
        result = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "voicedive", "version": "0.1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params", {})
        try:
            out = call(p.get("name"), p.get("arguments") or {})
            result = {"content": [{"type": "text", "text": out if isinstance(out, str) else
                                   json.dumps(out, ensure_ascii=False, indent=1)}]}
        except Exception as e:  # noqa: BLE001
            result = {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = handle(json.loads(line))
        except ValueError:
            continue
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
