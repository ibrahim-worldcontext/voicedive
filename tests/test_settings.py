import os

import agent
import improve
import settings


def test_env_file_fills_gaps_only(tmp_path, monkeypatch):
    monkeypatch.setenv("VD_TEST_A", "from-windows")
    for k in ("VD_TEST_B", "VD_TEST_C"):
        monkeypatch.setenv(k, "x")        # registers cleanup
        monkeypatch.delenv(k)
    f = tmp_path / ".env"
    f.write_text("# note\nVD_TEST_A=from-file\nVD_TEST_B = \"two words\"\nVD_TEST_C=\n", encoding="utf-8")
    assert settings.load_env(f) == {"VD_TEST_A": "from-file", "VD_TEST_B": "two words"}
    assert os.environ["VD_TEST_A"] == "from-windows"      # a real environment variable wins
    assert os.environ["VD_TEST_B"] == "two words"
    assert "VD_TEST_C" not in os.environ                  # empty = not set
    assert settings.load_env(tmp_path / "missing") == {}


def test_owner_name_is_optional(monkeypatch):
    monkeypatch.setenv("VOICEDIVE_OWNER", "")
    assert agent.speaker_note("boss", "author") == "(Voice check: this sentence is from the Boss.)"
    monkeypatch.setenv("VOICEDIVE_OWNER", "Sam")
    assert "the Boss, Sam." in agent.speaker_note("boss", "author")
    assert "{owner}" not in agent.SYSTEM_PROMPT


def test_no_claude_session_means_nothing_is_typed(monkeypatch):
    monkeypatch.setattr(improve, "SESSION_TITLE", "")
    import tools
    monkeypatch.setattr(tools, "type_text", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(tools, "focus_window", lambda *a, **k: 1 / 0)
    assert not improve.handoff("hello")["ok"]
    assert not improve.run_once("key", force=True)["ok"]
