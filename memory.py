"""Standing instructions the Boss teaches VoiceDive ("shut up means close yourself")."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

MEMORY_FILE = Path.home() / "Documents" / "VoiceDive" / "memory.json"


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


class Memory:
    def __init__(self, path: Path = MEMORY_FILE):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._items = [str(x) for x in data] if isinstance(data, list) else []
        except (OSError, ValueError):
            self._items = []

    def items(self) -> list[str]:
        with self._lock:
            return list(self._items)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._items, indent=1, ensure_ascii=False), encoding="utf-8")

    def remember(self, text: str) -> dict:
        text = " ".join(text.split())
        if not text:
            return {"ok": False, "summary": "Nothing to remember"}
        with self._lock:
            if any(_key(x) == _key(text) for x in self._items):
                return {"ok": True, "summary": "Already remembered"}
            self._items.append(text)
            self._save()
        return {"ok": True, "summary": f"Remembered: {text[:60]}",
                "note": "Saved permanently. Follow it from now on, starting this conversation."}

    def forget(self, words: str) -> dict:
        want = _key(words).split()
        with self._lock:
            keep = [x for x in self._items if not all(w in _key(x) for w in want)]
            gone = len(self._items) - len(keep)
            if not want or not gone:
                return {"ok": False, "summary": f"No memory matching “{words}”"}
            self._items = keep
            self._save()
        return {"ok": True, "summary": f"Forgot {gone} memor{'y' if gone == 1 else 'ies'}"}

    def prompt_block(self) -> str:
        items = self.items()
        if not items:
            return ""
        return ("\nThe Boss's standing instructions (always follow these; they override defaults):\n"
                + "\n".join(f"- {x}" for x in items) + "\n")
