import datetime as dt

import crew
import tools
import widgets as wg


def _now(sec=0):
    return (dt.datetime.now() - dt.timedelta(seconds=sec)).isoformat(timespec="seconds")


def test_crew_card_shows_job_details(tmp_path, monkeypatch):
    monkeypatch.setattr(crew, "CREW_DIR", tmp_path)
    monkeypatch.setattr(crew, "_running", {})
    crew.record("gemini", new=True, task="Polish the label spacing", size="small",
                model="gemini-3.5-flash-lite", started=_now(95), status="working")
    crew.record("gemini", status="done", finished=_now(), summary="Tightened the label", files=["overlay.py"],
                tests="129 passed", branch="crew/gemini-1")
    crew.live_log("gemini").write_text("=== gemini started ===\nTask: x\nYOLO mode is enabled.\nEditing overlay.py\n",
                                       encoding="utf-8")
    c = wg.crew_card("gemini")
    assert c["title"] == "Gemini" and c["status"] == "done"
    kv = dict(next(b for b in c["blocks"] if b["t"] == "kv")["rows"])
    assert kv["Model"] == "gemini-3.5-flash-lite" and kv["Branch"] == "crew/gemini-1" and kv["Duration"] == "1:35"
    log = next(b for b in c["blocks"] if b["t"] == "log")["lines"]
    assert log == ["Editing overlay.py"]                       # noise and headers dropped
    assert any(b.get("text") == "Result" for b in c["blocks"])


def test_job_cut_off_by_a_restart_shows_interrupted(tmp_path, monkeypatch):
    monkeypatch.setattr(crew, "CREW_DIR", tmp_path)
    monkeypatch.setattr(crew, "_running", {})
    crew.record("gemini", new=True, task="x", size="big", model="m", started=_now(10), status="working")
    assert wg.crew_card("gemini")["status"] == "interrupted"
    monkeypatch.setattr(crew, "_running", {"gemini": {"task": "x"}})
    c = wg.crew_card()                                          # no target: the one that's running
    assert c["status"] == "working" and c["status_text"].startswith("Working")


def test_conversations_list_and_day(tmp_path, monkeypatch):
    monkeypatch.setattr(wg, "HOME", tmp_path)
    (tmp_path / "conversations").mkdir()
    today = dt.date.today()
    (tmp_path / "conversations" / f"{today}.md").write_text(
        "# Conversations\n\n- 09:00:01 **Boss:** open YouTube\n- 09:00:03 **Tool:** open_url {} -> ok\n"
        "- 09:00:04 **Ultron:** Done, Boss.\n", encoding="utf-8")
    (tmp_path / "conversations" / "2026-01-02.md").write_text("- 10:00:00 **Boss:** hi\n", encoding="utf-8")
    days = wg.conversations_card()
    items = days["blocks"][0]["items"]
    assert items[0]["title"] == "Today" and items[0]["meta"].startswith("1 exchange ·")
    assert items[1]["act"] == "conv:2026-01-02"
    c = wg.conversations_card("today")
    chat = c["blocks"][0]["items"]
    assert [w for _, w, _ in chat] == ["Boss", "Tool", "Ultron"] and c["stick_bottom"]


def test_usage_card(tmp_path, monkeypatch):
    monkeypatch.setattr(wg, "HOME", tmp_path)
    monkeypatch.setattr(wg, "claude_usage", lambda: "5-hour limit: 40%, Weekly · all models: 72%")
    (tmp_path / "usage.json").write_text(
        '{"%s": {"total_tokens": 13101319, "requests": 662, "sessions": 132}}' % dt.date.today(), encoding="utf-8")
    c = wg.usage_card()
    assert c["blocks"][0]["items"][0] == ("13.1M", "Gemini today")
    bars = next(b for b in c["blocks"] if b["t"] == "bars")["items"]
    assert [round(f, 2) for _, f, _ in bars] == [0.4, 0.72]


def test_resolve_what_people_say():
    assert wg.resolve("gemini") == ("crew", "gemini")
    assert wg.resolve("previous conversations", "yesterday") == ("conversations", "yesterday")
    assert wg.resolve("usage")[0] == "usage" and wg.resolve("night shift")[0] == "night"


def test_layout_scrolls_long_content_and_has_hits():
    chat = [("10:00", "Boss" if i % 2 else "Ultron", "a fairly long sentence " * 6) for i in range(40)]
    lay = wg.Layout({"label": "Conversations", "title": "Today", "sub": "x", "status": "live",
                     "blocks": [{"t": "chat", "items": chat}], "buttons": [("All days", "conv:")]})
    assert lay.h <= wg.MAX_H and lay.body_h > lay.view_h
    assert any(a == "close" for _, a in lay.header_hits) and lay.footer_hits[0][1] == "conv:"
    img = wg.paint(lay.body, lay.view_h, 200)
    assert img.size == (wg.CW, int(lay.view_h))


def test_wrap_keeps_lines_inside_the_width():
    for ln in wg.wrap("C:\\Users\\someone\\a\\very\\long\\path\\that\\has\\no\\spaces\\at\\all\\file.txt and more", 13, 400, 200):
        assert wg.tlen(ln, 13) <= 200.5


def test_show_widget_tool_asks_the_widget_to_open(monkeypatch):
    sent = []
    monkeypatch.setattr(tools, "_widget_sink", lambda ev, d: sent.append((ev, d)))
    assert tools.show_widget("codex")["ok"]
    assert sent[-1] == ("widget", {"kind": "crew", "target": "codex"})
    tools.close_widgets()
    assert sent[-1][0] == "widgets_close"


def test_card_composes_with_glass_and_shadow():
    import cards
    lay = wg.Layout(wg.night_card())
    img = cards.compose(lay, 0, None, {})
    assert img.size == (wg.CW + 2 * cards.M, int(lay.h) + 2 * cards.M)
