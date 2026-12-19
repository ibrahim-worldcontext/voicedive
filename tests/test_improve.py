import json

import improve


def test_should_run_needs_idle_cooldown_and_free_claude():
    st = {"last_sent": 0}
    H = 3600
    assert improve.should_run(idle_s=25 * 60, now=10 * H, state=st, claude_busy=False, muted=False)
    assert not improve.should_run(idle_s=5 * 60, now=10 * H, state=st, claude_busy=False, muted=False)
    assert not improve.should_run(idle_s=25 * 60, now=10 * H, state=st, claude_busy=True, muted=False)
    assert not improve.should_run(idle_s=25 * 60, now=10 * H, state=st, claude_busy=False, muted=True)
    st2 = {"last_sent": 10 * H - 600}          # sent 10 minutes ago
    assert not improve.should_run(idle_s=25 * 60, now=10 * H, state=st2, claude_busy=False, muted=False)


def test_pick_skips_done_and_takes_highest():
    ranked = [{"title": "Wake word", "total": 41}, {"title": "Memory", "total": 47},
              {"title": "Macros", "total": 30}]
    history = [{"title": "memory"}]
    assert improve.pick(ranked, history)["title"] == "Wake word"
    assert improve.pick([{"title": "Memory", "total": 9}], history) is None


def test_parse_json_list_tolerates_fences():
    raw = '```json\n[{"title": "A", "total": 3}]\n```'
    assert improve.parse_json_list(raw) == [{"title": "A", "total": 3}]
    assert improve.parse_json_list("not json") == []


def test_critic_scores_and_sorts():
    def fake_llm(prompt):
        assert "autonomy" in prompt.lower()
        return json.dumps([
            {"title": "B", "autonomy": 6, "capability": 6, "reliability": 6, "feasibility": 6, "reason": "x"},
            {"title": "A", "autonomy": 9, "capability": 9, "reliability": 8, "feasibility": 7, "reason": "y"},
        ])
    ranked = improve.critic(fake_llm, [{"title": "A"}, {"title": "B"}])
    assert [r["title"] for r in ranked] == ["A", "B"]
    assert ranked[0]["total"] == 33


def test_prompt_is_signed_scoped_and_testable():
    p = improve.build_prompt({"title": "Wake word", "description": "Say 'Ultron' to wake it.",
                              "acceptance": ["say Ultron -> listens"], "total": 33,
                              "reason": "hands-free"}, n=4)
    assert p.rstrip().endswith("— I am VoiceDive (idle improvement #4)")
    assert "voicedive" in p.lower() and "pytest" in p and "git commit" in p
    assert "Wake word" in p


# ---- budgets ----
import datetime as dt


def test_parse_claude_usage():
    now = dt.datetime(2026, 12, 18, 1, 0)          # Friday
    pct, reset = improve.parse_claude_usage("Usage: Weekly · all models: 70%, Resets Tue 7:00 AM", now)
    assert pct == 70
    assert reset == dt.datetime(2026, 12, 22, 7, 0)
    assert improve.parse_claude_usage("nothing here", now) == (None, None)


def test_claude_budget_paces_through_the_week():
    reset = dt.datetime(2026, 12, 22, 7, 0)
    mid = reset - dt.timedelta(days=3.5)            # half the week gone
    ok, why = improve.claude_budget_ok(40, reset, mid)
    assert ok
    ok, why = improve.claude_budget_ok(70, reset, mid)  # ahead of pace
    assert not ok and "pace" in why
    ok, why = improve.claude_budget_ok(92, reset, reset - dt.timedelta(hours=1))
    assert not ok                                  # hard ceiling near the limit
    ok, why = improve.claude_budget_ok(None, None, mid)
    assert not ok                                  # unknown usage -> be careful


def test_gemini_budget():
    ok, _ = improve.gemini_budget_ok({"today": {"total_tokens": 100_000, "limit_hits": 0}})
    assert ok
    ok, why = improve.gemini_budget_ok({"today": {"total_tokens": 100, "limit_hits": 1}})
    assert not ok and "limit" in why
    ok, _ = improve.gemini_budget_ok({"today": {"total_tokens": 5_000_000, "limit_hits": 0}})
    assert not ok


def test_prompt_mentions_budget():
    p = improve.build_prompt({"title": "X", "total": 30}, n=2, budget="Claude weekly 40%")
    assert "Claude weekly 40%" in p and "small" in p.lower()


def test_waits_for_previous_upgrade_to_land():
    H = 3600
    # sent at 10h, no commit since -> still pending (Claude may be rate-limited)
    assert improve.previous_pending(last_sent=10 * H, last_commit=9 * H, now=14 * H)
    # a commit landed after sending -> free
    assert not improve.previous_pending(last_sent=10 * H, last_commit=11 * H, now=14 * H)
    # give up waiting after a day
    assert not improve.previous_pending(last_sent=10 * H, last_commit=9 * H, now=40 * H)
    assert not improve.previous_pending(last_sent=0, last_commit=9 * H, now=14 * H)


def test_learning_due_once_a_day():
    st = {"last_learning_day": "2026-12-17"}
    assert improve.learning_due(st, "2026-12-18", idle_s=25 * 60)
    assert not improve.learning_due({"last_learning_day": "2026-12-18"}, "2026-12-18", idle_s=25 * 60)
    assert not improve.learning_due(st, "2026-12-18", idle_s=60)


def test_go_idle_counts_as_away(monkeypatch):
    monkeypatch.setattr(improve, "_real_idle", lambda: 3.0)
    improve.set_forced_idle(False)
    assert improve.idle_seconds() == 3.0
    improve.set_forced_idle(True)
    assert improve.idle_seconds() >= improve.IDLE_MIN
    improve.set_forced_idle(False)


def test_idle_stays_until_ended(monkeypatch):
    improve.set_forced_idle(True, now=100.0)
    monkeypatch.setattr(improve, "_real_idle", lambda: 2.0)     # using the PC no longer ends idle
    assert improve.idle_seconds(now=200.0) >= improve.IDLE_MIN and improve._forced_idle
    improve.set_forced_idle(False)
    assert improve.idle_seconds(now=200.0) == 2.0


def test_progress_reports():
    seen = []
    improve.set_progress(seen.append)
    improve.progress("Reading Hacker News")
    improve.set_progress(None)
    improve.progress("ignored")
    assert seen == ["Reading Hacker News"]

def test_parse_five_hour_limit():
    now = dt.datetime(2026, 12, 18, 4, 30)
    assert improve.parse_session_limit("Usage: 97% of 5-hour limit, Resets at 4:40 AM") == 97
    assert improve.parse_session_limit("Usage: Weekly · all models: 70%, Resets Tue 7:00 AM") is None
    ok, why = improve.claude_budget_from_label("Usage: 97% of 5-hour limit, Resets at 4:40 AM", now)
    assert not ok and "5-hour" in why
    ok, _ = improve.claude_budget_from_label("Usage: 20% of 5-hour limit, Resets at 4:40 AM", now)
    assert ok
