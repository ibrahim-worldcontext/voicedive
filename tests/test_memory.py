from memory import Memory


def test_remember_persists_and_dedupes(tmp_path):
    f = tmp_path / "memory.json"
    m = Memory(f)
    assert m.remember("'Shut up' means close yourself.")["ok"]
    assert m.remember("  'shut up' means close yourself  ")["summary"].lower().startswith("already")
    assert Memory(f).items() == ["'Shut up' means close yourself."]


def test_forget_by_words(tmp_path):
    m = Memory(tmp_path / "memory.json")
    m.remember("Call me Boss.")
    m.remember("'Shut up' means close yourself.")
    r = m.forget("shut up")
    assert r["ok"] and m.items() == ["Call me Boss."]
    assert not m.forget("nothing like this")["ok"]


def test_prompt_block(tmp_path):
    m = Memory(tmp_path / "memory.json")
    assert m.prompt_block() == ""
    m.remember("'Shut up' means close yourself.")
    block = m.prompt_block()
    assert "Boss's standing instructions" in block and "- 'Shut up' means close yourself." in block


def test_empty_and_corrupt(tmp_path):
    f = tmp_path / "memory.json"
    f.write_text("{bad")
    m = Memory(f)
    assert m.items() == []
    assert not m.remember("   ")["ok"]
