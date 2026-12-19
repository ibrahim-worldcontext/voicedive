import datetime as dt
import json

from usage import UsageTracker


def test_adds_and_persists(tmp_path):
    f = tmp_path / "usage.json"
    u = UsageTracker(f, today=lambda: dt.date(2026, 12, 18))
    u.add(prompt=1000, response=200, total=1200)
    u.add(prompt=500, response=100, total=600)
    u.session()
    u2 = UsageTracker(f, today=lambda: dt.date(2026, 12, 18))
    s = u2.summary()
    assert s["today"]["total_tokens"] == 1800
    assert s["today"]["sessions"] == 1
    assert json.loads(f.read_text())["2026-12-18"]["requests"] == 2


def test_month_and_limits(tmp_path):
    f = tmp_path / "usage.json"
    UsageTracker(f, today=lambda: dt.date(2026, 11, 30)).add(total=999)
    u = UsageTracker(f, today=lambda: dt.date(2026, 12, 2))
    u.add(total=100)
    u.add(total=50)
    u.limit_hit("429 RESOURCE_EXHAUSTED quota")
    s = u.summary()
    assert s["today"]["total_tokens"] == 150
    assert s["this_month"]["total_tokens"] == 150      # November not counted
    assert s["all_time"]["total_tokens"] == 1149
    assert s["today"]["limit_hits"] == 1
    assert "remaining" in s["note"].lower()


def test_corrupt_file_starts_fresh(tmp_path):
    f = tmp_path / "usage.json"
    f.write_text("{not json")
    u = UsageTracker(f, today=lambda: dt.date(2026, 12, 18))
    u.add(total=5)
    assert u.summary()["today"]["total_tokens"] == 5
