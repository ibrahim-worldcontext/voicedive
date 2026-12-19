import base64
import json

import brain


def test_redacts_secrets():
    text = "key " + "AIza" + "Sy0" * 12 + " and " + "github_pat_" + "11Ab_" * 12 + " and " + "ghp_" + "aB3" * 12
    out = brain.redact(text)
    assert "AIza" not in out and "github_pat_" not in out and "ghp_" not in out
    assert out.count("[REDACTED]") == 3


def test_changed_files_only_reports_new_content(tmp_path):
    a = tmp_path / "a.md"
    a.write_text("one")
    seen = {}
    assert brain.changed({"a.md": a}, seen) == ["a.md"]
    assert brain.changed({"a.md": a}, seen) == []
    a.write_text("two")
    assert brain.changed({"a.md": a}, seen) == ["a.md"]


def test_put_file_creates_then_updates(monkeypatch):
    calls = []

    def fake_req(url, method="GET", data=None, token=None, **kw):
        calls.append((method, url, data))
        if method == "GET":
            return (200, json.dumps({"sha": "abc"})) if len(calls) > 2 else (404, "{}")
        return 201, "{}"

    monkeypatch.setattr(brain.learn, "_req", fake_req)
    assert brain.put_file("me", "voicedive-memory", "notes.md", "hi", "tok")
    put = calls[1]
    assert put[0] == "PUT" and base64.b64decode(put[2]["content"]).decode() == "hi" and "sha" not in put[2]
    assert brain.put_file("me", "voicedive-memory", "notes.md", "hi2", "tok")
    assert calls[3][2]["sha"] == "abc"


def test_conversation_log(tmp_path, monkeypatch):
    monkeypatch.setattr(brain, "CONV_DIR", tmp_path)
    brain.log_turn("Boss", "open youtube")
    brain.log_turn("Ultron", "Done.")
    files = list(tmp_path.glob("*.md"))
    assert len(files) == 1
    body = files[0].read_text(encoding="utf-8")
    assert "**Boss:** open youtube" in body and "**Ultron:** Done." in body


def test_self_instructions(tmp_path, monkeypatch):
    monkeypatch.setattr(brain, "CORE_FILE", tmp_path / "instructions.md")
    assert brain.core_block() == ""
    brain.add_core_instruction("Prefer play_youtube for any song request.")
    assert "Prefer play_youtube" in brain.core_block()
