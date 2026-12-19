import crew


def test_commands_are_headless_and_scoped():
    g = crew.build_command("gemini", "do X")
    assert g[-6:] == ["-p", "do X", "--approval-mode", "yolo", "-o", "text"]
    q = crew.build_command("qwen", "do X")
    assert "do X" in q and "--yolo" in q
    v = crew.build_command("vibe", "do X")
    assert ["-p", "do X"] == v[1:3] and "--auto-approve" in v and "--max-price" in v


def test_unknown_worker():
    try:
        crew.build_command("nope", "x")
        assert False
    except KeyError:
        pass


def test_logs_master_and_sub(tmp_path, monkeypatch):
    monkeypatch.setattr(crew, "CREW_DIR", tmp_path)
    crew.log_chat("gemini", "VoiceDive", "Add a wake word")
    crew.log_chat("gemini", "gemini", "Done, branch crew/gemini-1")
    crew.log_chat("qwen", "VoiceDive", "Write tests")
    master = (tmp_path / "master.md").read_text(encoding="utf-8")
    assert "[gemini] **VoiceDive:** Add a wake word" in master and "[qwen] **VoiceDive:** Write tests" in master
    sub = (tmp_path / "gemini.md").read_text(encoding="utf-8")
    assert "Add a wake word" in sub and "Write tests" not in sub


def test_task_prompt_includes_master_prompt_and_rules():
    p = crew.task_prompt("gemini", "Add a wake word", "crew/gemini-ab12")
    assert "Add a wake word" in p and "crew/gemini-ab12" in p
    assert "pytest" in p and "commit" in p.lower()
    assert "I am VoiceDive" in p


def test_summarize_output_trims():
    out = "line\n" * 5000
    assert len(crew.trim(out)) <= 4100


def test_launch_keeps_multiline_prompt_out_of_args(tmp_path):
    cmd, stdin = crew.launch("gemini", "line one\nline two", tmp_path)
    assert all("\n" not in a for a in cmd) and stdin == "line one\nline two"
    cmd, stdin = crew.launch("vibe", "line one\nline two", tmp_path)
    assert stdin is None and (tmp_path / ".crew_task.md").read_text() == "line one\nline two"
    assert all("\n" not in a for a in cmd)


# ---- v2: sizes, screenshots, codex, result format, split ----

def test_model_by_size(tmp_path):
    small, _ = crew.launch("gemini", "x", tmp_path, size="small")
    big, _ = crew.launch("gemini", "x", tmp_path, size="big")
    assert crew.MODELS["gemini"]["small"] in small and crew.MODELS["gemini"]["big"] in big
    c_small, stdin = crew.launch("codex", "do it", tmp_path, size="small")
    c_big, _ = crew.launch("codex", "do it", tmp_path, size="big")
    assert "model_reasoning_effort=low" in c_small and "model_reasoning_effort=high" in c_big
    assert c_small[1] == "exec" and "--output-schema" in c_small and stdin == "do it"
    assert "workspace-write" in c_small                      # Codex is sandboxed to its own folder


def test_screenshot_is_attached(tmp_path):
    img = tmp_path / crew.SCREENSHOT
    img.write_bytes(b"png")
    cmd, _ = crew.launch("codex", "fix the label", tmp_path, image=img)
    assert "-i" in cmd and str(img) in cmd
    p = crew.task_prompt("gemini", "fix the label", "crew/gemini-1", image=img)
    assert "@" + crew.SCREENSHOT in p


def test_parse_result():
    text = 'Done!\n```json\n{"ok": true, "summary": "Made label fade", "files_changed": ["overlay.py"], "tests": "115 passed"}\n```'
    r = crew.parse_result(text)
    assert r["ok"] is True and r["files_changed"] == ["overlay.py"]
    assert crew.parse_result("no json here") == {}


def test_split_prompt_mentions_whole_job():
    p = crew.task_prompt("codex", "Write the tests", "crew/codex-1", part=(2, 2, "Add a fade to the label"))
    assert "part 2 of 2" in p.lower() and "Add a fade to the label" in p
