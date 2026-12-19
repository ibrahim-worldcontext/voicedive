import os
import time

import power


def test_protected_apps():
    for name in ["Microsoft Edge", "Windows Security", "Intel(R) Graphics Driver", "Realtek Audio Driver",
                 "Microsoft Visual C++ 2015-2022 Redistributable (x64)", "Python 3.13.15 (64-bit)", "Git",
                 "Claude", "Node.js", "Microsoft .NET Runtime - 8.0", "Microsoft Defender", "NVIDIA Graphics Driver"]:
        assert power.is_protected(name), name
    for name in ["Spotify", "WhatsApp", "VLC media player", "PCSX2", "Discord", "Zoom Workplace"]:
        assert not power.is_protected(name), name


def test_pick_app():
    apps = [{"name": "Spotify", "id": "s"}, {"name": "Spotify Helper Tools", "id": "h"}, {"name": "VLC media player", "id": "v"}]
    assert power.pick_app(apps, "spotify")["id"] == "s"
    assert power.pick_app(apps, "vlc")["id"] == "v"
    assert power.pick_app(apps, "photoshop") is None


def test_confirmation_tokens_expire():
    t = power.Pending(ttl=60)
    tok = t.add({"action": "power", "mode": "shutdown"}, now=100)
    assert t.take(tok, now=130)["mode"] == "shutdown"
    assert t.take(tok, now=131) is None                     # used once
    tok2 = t.add({"action": "x"}, now=100)
    assert t.take(tok2, now=200) is None                    # expired


def test_temp_cleanup_only_old_files(tmp_path):
    old = tmp_path / "old.tmp"
    new = tmp_path / "new.tmp"
    sub = tmp_path / "d"
    sub.mkdir()
    (sub / "old2.tmp").write_bytes(b"x" * 2000)
    old.write_bytes(b"x" * 1000)
    new.write_bytes(b"x" * 500)
    past = time.time() - 3 * 86400
    os.utime(old, (past, past))
    os.utime(sub / "old2.tmp", (past, past))
    assert power.measure_old_files(tmp_path, days=1) == 3000
    freed = power.delete_old_files(tmp_path, days=1)
    assert freed == 3000 and new.exists() and not old.exists()
