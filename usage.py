"""Local tally of Gemini API usage (Google doesn't expose remaining free-tier quota to an API key)."""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path
from typing import Callable

USAGE_PAGE = "https://aistudio.google.com/usage"


class UsageTracker:
    def __init__(self, path: Path, today: Callable[[], dt.date] = dt.date.today):
        self.path = Path(path)
        self.today = today
        self._lock = threading.Lock()
        try:
            self.data: dict = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                raise ValueError
        except (OSError, ValueError):
            self.data = {}

    def _day(self) -> dict:
        key = self.today().isoformat()
        return self.data.setdefault(key, {"prompt_tokens": 0, "response_tokens": 0, "total_tokens": 0,
                                          "requests": 0, "sessions": 0, "limit_hits": 0})

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        except OSError:
            pass

    def add(self, prompt: int = 0, response: int = 0, total: int = 0) -> None:
        with self._lock:
            d = self._day()
            d["prompt_tokens"] += int(prompt or 0)
            d["response_tokens"] += int(response or 0)
            d["total_tokens"] += int(total or (prompt or 0) + (response or 0))
            d["requests"] += 1
            self._save()

    def session(self) -> None:
        with self._lock:
            self._day()["sessions"] += 1
            self._save()

    def limit_hit(self, message: str) -> None:
        with self._lock:
            d = self._day()
            d["limit_hits"] += 1
            d["last_limit_error"] = message[:200]
            self._save()

    @staticmethod
    def _sum(days: list[dict]) -> dict:
        keys = ("prompt_tokens", "response_tokens", "total_tokens", "requests", "sessions", "limit_hits")
        return {k: sum(d.get(k, 0) for d in days) for k in keys}

    def summary(self) -> dict:
        with self._lock:
            today = self.today()
            t = self.data.get(today.isoformat(), {})
            month = [v for k, v in self.data.items() if k.startswith(today.strftime("%Y-%m"))]
            return {
                "today": self._sum([t]) if t else self._sum([]),
                "this_month": self._sum(month),
                "all_time": self._sum(list(self.data.values())),
                "last_limit_error": t.get("last_limit_error"),
                "note": ("Counted on this PC from Gemini's usage reports. Google doesn't tell an API key how "
                         "much free quota is remaining; the exact limits and remaining amount are on the "
                         "AI Studio usage page. A limit hit means a request was refused for quota."),
                "usage_page": USAGE_PAGE,
            }
