import asyncio
from pathlib import Path

import pytest

import tools


def test_resolve_url_aliases():
    assert tools.resolve_url("youtube") == "https://www.youtube.com"
    assert tools.resolve_url("Gmail") == "https://mail.google.com"
    assert tools.resolve_url("open YouTube") == "https://www.youtube.com"


def test_resolve_url_domain_and_search():
    assert tools.resolve_url("example.com") == "https://example.com"
    assert tools.resolve_url("https://x.org/a") == "https://x.org/a"
    assert tools.resolve_url("cute cats").startswith("https://www.google.com/search?q=")


@pytest.mark.parametrize("cmd", [
    "Remove-Item x -Recurse", "rm -rf /", "format C:", "shutdown /s /t 0",
    "del /s *", "Stop-Computer", "Restart-Computer", "rmdir /s foo",
    "Clear-Disk 1", "reg delete HKCU\\x", "diskpart",
])
def test_is_blocked_true(cmd):
    assert tools.is_blocked(cmd)


@pytest.mark.parametrize("cmd", ["Get-Date", "ipconfig", "Get-Process | Select -First 3", "start notepad"])
def test_is_blocked_false(cmd):
    assert not tools.is_blocked(cmd)


def test_run_command_refuses_blocked():
    r = asyncio.run(tools.run_command("Remove-Item foo"))
    assert r["ok"] is False
    assert "refused" in r["summary"].lower()


def test_run_command_runs_safe():
    r = asyncio.run(tools.run_command("Write-Output 4242"))
    assert r["ok"] is True
    assert "4242" in r["output"]


def test_write_file_exact_content(tmp_path):
    content = "<!DOCTYPE html>\n<h1>Hi</h1>\n"
    r = tools.write_file_and_open("test.html", content, base_dir=tmp_path, open_after=False)
    assert r["ok"] is True
    assert (tmp_path / "test.html").read_text(encoding="utf-8") == content


def test_write_file_rejects_escape(tmp_path):
    r = tools.write_file_and_open("..\\..\\evil.txt", "x", base_dir=tmp_path, open_after=False,
                                  home=tmp_path / "home")
    assert r["ok"] is False
    assert not (tmp_path / "evil.txt").exists()


def test_declarations_cover_dispatch():
    names = {d["name"] for d in tools.DECLARATIONS}
    assert {"open_app", "open_url", "write_file_and_open", "type_text", "press_keys",
            "run_command", "click_on", "click_at"} <= names


def test_dispatch_unknown_tool():
    r = asyncio.run(tools.dispatch("nope", {}))
    assert r["ok"] is False


# ---- v2: search + YouTube play ----

def test_search_url_sites():
    assert tools.search_url("acdc", "youtube") == "https://www.youtube.com/results?search_query=acdc"
    assert tools.search_url("ac dc", "google") == "https://www.google.com/search?q=ac+dc"
    assert tools.search_url("lamp", "amazon") == "https://www.amazon.com/s?k=lamp"
    assert tools.search_url("cats", "images").startswith("https://www.google.com/search?tbm=isch&q=cats")
    assert tools.search_url("lahore", "maps") == "https://www.google.com/maps/search/lahore"
    assert tools.search_url("x", "unknownsite") == "https://www.google.com/search?q=x+unknownsite"


def test_first_video_id_parses_html():
    html = 'junk "videoId":"abcDEF12345" more "videoId":"zzzzzzzzzzz"'
    assert tools.first_video_id(html) == "abcDEF12345"
    assert tools.first_video_id("nothing here") is None


def test_play_youtube_opens_watch_url(monkeypatch):
    opened = []
    monkeypatch.setattr(tools, "_fetch", lambda url: '"videoId":"v2AC41dglnM"')
    monkeypatch.setattr(tools.os, "startfile", lambda u: opened.append(u))
    r = tools.play_youtube("acdc thunderstruck")
    assert r["ok"] is True
    assert opened == ["https://www.youtube.com/watch?v=v2AC41dglnM"]


def test_play_youtube_falls_back_to_results(monkeypatch):
    opened = []
    def boom(url):
        raise OSError("offline")
    monkeypatch.setattr(tools, "_fetch", boom)
    monkeypatch.setattr(tools.os, "startfile", lambda u: opened.append(u))
    r = tools.play_youtube("acdc")
    assert opened == ["https://www.youtube.com/results?search_query=acdc"]
    assert r["ok"] is True and "results" in r["summary"].lower()


def test_new_tools_declared():
    names = {d["name"] for d in tools.DECLARATIONS}
    assert {"play_youtube", "search", "look_at_screen"} <= names


# ---- v3: window focus + quit ----

def test_pick_window_prefers_title_match():
    wins = [(1, "Claude"), (2, "AC/DC - Thunderstruck - YouTube — Google Chrome"), (3, "Notepad")]
    assert tools.pick_window(wins, "youtube") == 2
    assert tools.pick_window(wins, "chrome") == 2
    assert tools.pick_window(wins, "browser") == 2
    assert tools.pick_window(wins, "notepad") == 3
    assert tools.pick_window(wins, "spotify") is None


def test_press_keys_and_type_accept_window():
    decl = {d["name"]: d for d in tools.DECLARATIONS}
    assert "window" in decl["press_keys"]["parameters"]["properties"]
    assert "window" in decl["type_text"]["parameters"]["properties"]
    assert "focus_window" in decl and "quit_voicedive" in decl


# ---- v4: reliable typing into apps ----

def test_pick_input_prefers_bottom_visible_textbox():
    # (control_type, name, left, top, right, bottom)
    cands = [
        ("EditControl", "Search", 100, 50, 400, 80),            # search box at top
        ("DocumentControl", "", 0, 100, 1000, 800),              # big page body
        ("EditControl", "Message", 300, 900, 1200, 960),        # chat input at bottom
        ("EditControl", "hidden", 0, 0, 0, 0),                   # zero size
    ]
    assert tools.pick_input(cands) == 2


def test_pick_input_none():
    assert tools.pick_input([]) is None
    assert tools.pick_input([("ButtonControl", "Send", 0, 0, 10, 10)]) is None


def test_type_text_declares_submit():
    decl = {d["name"]: d for d in tools.DECLARATIONS}
    assert "submit" in decl["type_text"]["parameters"]["properties"]


def test_pick_input_ignores_page_sized_document():
    cands = [
        ("DocumentControl", "Claude Code", 0, 0, 1920, 1048),   # whole web page
        ("EditControl", "Prompt", 811, 987, 1409, 1006),        # the real message box
    ]
    assert tools.pick_input(cands) == 1


def test_focused_is_text_box():
    assert tools.is_text_box("EditControl", 0, 0, 500, 30)
    assert not tools.is_text_box("DocumentControl", 0, 0, 1920, 1048)   # page root
    assert tools.is_text_box("DocumentControl", 100, 200, 900, 700)    # editor area
    assert not tools.is_text_box("ButtonControl", 0, 0, 50, 20)


# ---- v4: open the real desktop app ----

def test_pick_start_app():
    apps = [("Claude", "Claude_pzs8sxrjxfjjc!Claude"), ("Claude Code", "x!cc"),
            ("WhatsApp", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"), ("Notepad", "np")]
    assert tools.pick_start_app(apps, "claude") == "Claude_pzs8sxrjxfjjc!Claude"
    assert tools.pick_start_app(apps, "whatsapp") == "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
    assert tools.pick_start_app(apps, "claude code") == "x!cc"
    assert tools.pick_start_app(apps, "photoshop") is None


def test_pick_app_window_prefers_exe_match():
    wins = [(1, "Claude - Google Chrome", "chrome.exe"), (2, "My session - Claude", "claude.exe")]
    assert tools.pick_app_window(wins, "claude") == 2
    assert tools.pick_app_window([(1, "Claude - Google Chrome", "chrome.exe")], "claude") is None


# ---- v5: files anywhere in your folders, searching and opening ----

def test_save_path_folders(tmp_path):
    home = tmp_path
    folders = {"desktop": home / "Desktop", "documents": home / "Documents"}
    p = tools.resolve_save_path("index.html", "desktop", home=home, folders=folders)
    assert p == home / "Desktop" / "index.html"
    p = tools.resolve_save_path("C:/Windows/evil.txt", None, home=home, folders=folders)
    assert p is None                                          # outside your user folder
    p = tools.resolve_save_path("notes.txt", None, home=home, folders=folders, default=home / "VD")
    assert p == home / "VD" / "notes.txt"


def test_write_file_never_overwrites(tmp_path):
    folders = {"desktop": tmp_path / "Desktop"}
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "Desktop" / "a.html").write_text("old")
    r = tools.write_file_and_open("a.html", "new", folder="desktop", open_after=False,
                                  home=tmp_path, folders=folders)
    assert r["ok"]
    assert (tmp_path / "Desktop" / "a.html").read_text() == "old"
    assert (tmp_path / "Desktop" / "a (1).html").read_text() == "new"


def test_rank_paths():
    paths = [r"C:\x\old router notes\readme.txt", r"C:\Users\D\Desktop\router-settings.txt",
             r"C:\Users\D\Documents\router", r"C:\a\b\c\d\router-settings.txt.bak"]
    ranked = tools.rank_paths(paths, "router settings")
    assert ranked[0] == r"C:\Users\D\Desktop\router-settings.txt"
    assert r"C:\x\old router notes\readme.txt" not in ranked    # name doesn't match


def test_find_files_in_tree(tmp_path):
    (tmp_path / "Big Project").mkdir()
    (tmp_path / "Big Project" / "plan.md").write_text("x")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "big-project-notes.txt").write_text("x")
    found = tools.walk_search("big project", [tmp_path], budget=2.0)
    assert str(tmp_path / "Big Project") in found
    assert str(tmp_path / "other" / "big-project-notes.txt") in found


def test_open_path_missing(tmp_path):
    r = tools.open_path(str(tmp_path / "nope.txt"))
    assert r["ok"] is False


def test_file_tools_declared():
    names = {d["name"] for d in tools.DECLARATIONS}
    assert {"find_files", "open_path"} <= names


# ---- v6: the Boss's 7,000-star install rule ----

def test_install_rule():
    import datetime as dt
    now = dt.datetime(2026, 12, 18)
    good = {"stargazers_count": 12000, "created_at": "2023-01-01T00:00:00Z", "archived": False,
            "pushed_at": "2026-11-01T00:00:00Z", "fork": False}
    assert tools.install_rule(good, now)[0]
    assert not tools.install_rule({**good, "stargazers_count": 6999}, now)[0]
    assert not tools.install_rule({**good, "archived": True}, now)[0]
    assert not tools.install_rule({**good, "fork": True}, now)[0]
    assert not tools.install_rule({**good, "created_at": "2026-10-01T00:00:00Z"}, now)[0]   # too new


def test_scroll_declared_and_clamped(monkeypatch):
    calls = []
    monkeypatch.setattr(tools, "_wheel", lambda delta: calls.append(delta))
    r = tools.scroll("down", 3)
    assert r["ok"] and calls == [-360]
    tools.scroll("up", 99)
    assert calls[-1] == 120 * 20                     # clamped to 20 notches
    assert "scroll" in {d["name"] for d in tools.DECLARATIONS}
