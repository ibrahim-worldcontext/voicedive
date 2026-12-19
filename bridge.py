"""Shared mailbox between VoiceDive and Claude (plain files, so both sides stay cheap).

inbox.jsonl   VoiceDive -> Claude  (requests, repo-install proposals, notes)
outbox.jsonl  Claude -> VoiceDive  (messages VoiceDive should pass on / act on)
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

HOME = Path.home() / "Documents" / "VoiceDive"
INBOX = HOME / "inbox.jsonl"
OUTBOX = HOME / "outbox.jsonl"
_lock = threading.Lock()


def _append(path: Path, item: dict) -> dict:
    item = {"id": uuid.uuid4().hex[:6], "at": time.strftime("%Y-%m-%d %H:%M:%S"), "read": False, **item}
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def _all(path: Path) -> list[dict]:
    try:
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def _write_all(path: Path, items: list[dict]) -> None:
    with _lock:
        path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")


def send(path: Path, kind: str, text: str, **extra) -> dict:
    return _append(path, {"kind": kind, "text": text, **extra})


def unread(path: Path, mark: bool = True) -> list[dict]:
    items = _all(path)
    new = [i for i in items if not i.get("read")]
    if mark and new:
        for i in items:
            i["read"] = True
        _write_all(path, items)
    return new
