import subprocess
import sys

import overlay
import winmic


def test_silent_when_muted_or_at_zero():
    assert winmic.silent({"muted": True, "level": 60})
    assert winmic.silent({"muted": False, "level": 0})
    assert not winmic.silent({"muted": False, "level": 35})
    assert not winmic.silent(None)


def test_state_reads_without_crashing():
    st = winmic.state()
    assert st is None or (isinstance(st["muted"], bool) and 0 <= st["level"] <= 100)


def test_widget_says_mic_is_muted_and_click_unmutes():
    o = overlay.Overlay(lambda: 0, lambda: 0, lambda: 0, on_unmute_mic=lambda: 0)
    o._handle("winmic", {"muted": True})
    assert o.vstate() == "muted"
    assert "Mic muted in Windows" in "".join(t for _, t in o._segments())
    o._handle("winmic", {"muted": False})
    assert o.vstate() != "muted"


def test_only_one_ultron_at_a_time():
    code = ("import app; a = app.single_instance('Local\\\\UltronTestLock'); "
            "import subprocess, sys; r = subprocess.run([sys.executable, '-c', "
            "\"import app; print(app.single_instance('Local\\\\\\\\UltronTestLock'))\"], capture_output=True, text=True); "
            "print(a, r.stdout.strip())")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120).stdout.strip()
    assert out == "True False"
