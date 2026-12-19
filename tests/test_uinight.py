import datetime as dt
import json

import uinight


def test_start_sets_until_next_morning(tmp_path, monkeypatch):
    monkeypatch.setattr(uinight, "STATE", tmp_path / "ui-night.json")
    now = dt.datetime(2026, 12, 18, 23, 30)
    st = uinight.start(now=now)
    assert st["active"] and st["until"].startswith("2026-12-19T08:00")
    assert uinight.active(now=dt.datetime(2026, 12, 19, 3, 0))
    assert not uinight.active(now=dt.datetime(2026, 12, 19, 8, 1))
    uinight.stop()
    assert not uinight.active(now=dt.datetime(2026, 12, 19, 3, 0))


def test_round_due(tmp_path, monkeypatch):
    monkeypatch.setattr(uinight, "STATE", tmp_path / "ui-night.json")
    now = dt.datetime(2026, 12, 18, 23, 30)
    uinight.start(now=now)
    st = json.loads((tmp_path / "ui-night.json").read_text())
    assert uinight.round_due(st, now.timestamp(), crew_busy=False)
    st["last_round"] = now.timestamp() - 300
    assert not uinight.round_due(st, now.timestamp(), crew_busy=False)      # 5 min ago: too soon
    st["last_round"] = now.timestamp() - 3600
    assert not uinight.round_due(st, now.timestamp(), crew_busy=True)
    st["rounds"] = [{}] * uinight.MAX_ROUNDS
    assert not uinight.round_due(st, now.timestamp(), crew_busy=False)


def test_task_prompt_has_brief_and_history():
    p = uinight.idea_prompt([{"title": "Softer rim"}])
    assert "overlay.py" in p and "Softer rim" in p and "anti-slop" in p.lower()
