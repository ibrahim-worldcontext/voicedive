import datetime as dt

import learn


ARXIV = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2603.05413v2</id>
    <published>2026-03-05T00:00:00Z</published>
    <title>Building Enterprise Realtime
      Voice Agents</title>
    <summary>We describe a cascaded pipeline.</summary>
    <author><name>A. Author</name></author>
  </entry>
</feed>"""


def test_parse_arxiv():
    papers = learn.parse_arxiv(ARXIV)
    assert papers == [{"title": "Building Enterprise Realtime Voice Agents",
                       "url": "http://arxiv.org/abs/2603.05413v2", "published": "2026-03-05",
                       "authors": ["A. Author"], "summary": "We describe a cascaded pipeline."}]


def test_html_to_text():
    html = "<html><head><style>x{}</style><script>evil()</script></head><body><h1>Hi</h1><p>A &amp; B</p></body></html>"
    assert learn.html_to_text(html) == "Hi\nA & B"


def test_ledger_allows_one_automatic_action_per_day(tmp_path):
    day = [dt.date(2026, 12, 18)]
    led = learn.Ledger(tmp_path / "ledger.json", today=lambda: day[0])
    assert led.allowed("star", approved=False)[0]
    led.record("star", "owner/repo")
    ok, why = led.allowed("follow", approved=False)
    assert not ok and "today" in why                       # daily automatic action used
    assert led.allowed("follow", approved=True)[0]          # the Boss can allow more
    day[0] = dt.date(2026, 12, 19)
    assert learn.Ledger(tmp_path / "ledger.json", today=lambda: day[0]).allowed("star", False)[0]


def test_ledger_public_writing_always_needs_approval(tmp_path):
    led = learn.Ledger(tmp_path / "ledger.json", today=lambda: dt.date(2026, 12, 18))
    for kind in ("comment", "issue", "pull_request"):
        ok, why = led.allowed(kind, approved=False)
        assert not ok and "approval" in why


def test_pending_queue(tmp_path):
    led = learn.Ledger(tmp_path / "ledger.json", today=lambda: dt.date(2026, 12, 18))
    pid = led.queue({"action": "comment", "target": "o/r#1", "body": "Nice"})
    assert led.pending()[0]["id"] == pid
    assert led.take(pid)["body"] == "Nice"
    assert led.pending() == []
    assert led.take(pid) is None
