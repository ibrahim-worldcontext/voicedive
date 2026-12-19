"""Direct Windows actions VoiceDive's voice model can call.

Every action returns a dict with at least ``ok`` (bool) and ``summary`` (short
text shown on the UI action card).
"""
from __future__ import annotations

import asyncio
import json
import ctypes
import os
import re
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

DEFAULT_FILES_DIR = Path.home() / "Documents" / "VoiceDive"

# Spoken name -> thing to launch (exe, command or URI).
APP_ALIASES: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "firefox": "firefox",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "terminal": "wt",
    "windows terminal": "wt",
    "powershell": "powershell",
    "command prompt": "cmd",
    "cmd": "cmd",
    "settings": "ms-settings:",
    "task manager": "taskmgr",
    "spotify": "spotify:",
    "whatsapp": "whatsapp:",
    "camera": "microsoft.windows.camera:",
    "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:",
    "snipping tool": "ms-screenclip:",
}

# Spoken site name -> URL.
SITE_ALIASES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "calendar": "https://calendar.google.com",
    "github": "https://github.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "linkedin": "https://www.linkedin.com",
    "reddit": "https://www.reddit.com",
    "whatsapp web": "https://web.whatsapp.com",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "wikipedia": "https://www.wikipedia.org",
}

BLOCKED_PATTERNS = [
    r"\bremove-item\b", r"\brm\b", r"\brmdir\b", r"\brd\b", r"\bdel\b", r"\berase\b",
    r"\bformat(-volume)?\b", r"\bshutdown\b", r"\bstop-computer\b", r"\brestart-computer\b",
    r"\bclear-disk\b", r"\binitialize-disk\b", r"\bdiskpart\b", r"\breg\s+delete\b",
    r"\bremove-itemproperty\b", r"\bset-executionpolicy\b", r"\bcipher\s+/w\b",
    r"\bclear-content\b", r"\bmove-item\b.*\$env:windir", r"\bbcdedit\b", r"\bvssadmin\b",
    r"\bnet\s+user\b", r"\bdisable-", r"\buninstall-", r"\bremove-",
]
_BLOCKED = re.compile("|".join(BLOCKED_PATTERNS), re.IGNORECASE)


def _result(ok: bool, summary: str, **extra) -> dict:
    return {"ok": ok, "summary": summary, **extra}


def _clean(name: str) -> str:
    name = name.strip().lower().rstrip(".!?")
    name = re.sub(r"^(open|launch|start|go to|show me|show)\s+", "", name)
    name = re.sub(r"^the\s+", "", name)
    name = re.sub(r"\s+(app|website|site|page)$", "", name)
    return name.strip()


def resolve_url(target: str) -> str:
    raw = target.strip()
    if re.match(r"^https?://", raw, re.I):
        return raw
    name = _clean(raw)
    if name in SITE_ALIASES:
        return SITE_ALIASES[name]
    if re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", name):
        return "https://" + name
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(raw)


def is_blocked(command: str) -> bool:
    return bool(_BLOCKED.search(command))


# ---------- keyboard (SendInput via keybd_event) ----------

_VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3,
    "nexttrack": 0xB0, "prevtrack": 0xB1, "printscreen": 0x2C,
}
_EXTENDED = {0x2E, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B}


def _vk_for(key: str) -> int | None:
    k = key.strip().lower().replace(" ", "")
    if k in _VK:
        return _VK[k]
    if re.fullmatch(r"f([1-9]|1[0-2])", k):
        return 0x70 + int(k[1:]) - 1
    if len(k) == 1 and k.isalnum():
        return ord(k.upper())
    return None


def _key(vk: int, up: bool) -> None:
    flags = (0x0002 if up else 0) | (0x0001 if vk in _EXTENDED else 0)
    ctypes.windll.user32.keybd_event(vk, 0, flags, 0)


def _chord(vks: list[int]) -> None:
    for vk in vks:
        _key(vk, False)
        time.sleep(0.02)
    for vk in reversed(vks):
        _key(vk, True)
        time.sleep(0.02)


def _clipboard_api():
    from ctypes import wintypes
    k32, u32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    u32.GetClipboardData.restype = wintypes.HANDLE
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u32.SetClipboardData.restype = wintypes.HANDLE
    return k32, u32


def _open_clipboard(u32) -> bool:
    for _ in range(20):
        if u32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _get_clipboard() -> str | None:
    k32, u32 = _clipboard_api()
    if not _open_clipboard(u32):
        return None
    try:
        h = u32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return None
        p = k32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            k32.GlobalUnlock(h)
    finally:
        u32.CloseClipboard()


def _set_clipboard(text: str) -> None:
    """Exact text on the clipboard (no trailing newline), set natively and fast."""
    k32, u32 = _clipboard_api()
    data = text.replace("\r\n", "\n").replace("\n", "\r\n")
    buf = ctypes.create_unicode_buffer(data)
    size = ctypes.sizeof(buf)
    if not _open_clipboard(u32):
        raise OSError("clipboard busy")
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
        p = k32.GlobalLock(h)
        ctypes.memmove(p, buf, size)
        k32.GlobalUnlock(h)
        u32.SetClipboardData(13, h)
    finally:
        u32.CloseClipboard()


# ---------- windows ----------

_BROWSERS = ("google chrome", "microsoft edge", "firefox", "brave", "opera")


def pick_window(windows: list[tuple[int, str]], name: str) -> int | None:
    """Choose the window whose title best matches a spoken name."""
    want = _clean(name)
    if not want:
        return None
    for hwnd, title in windows:
        if want in title.lower():
            return hwnd
    if want in ("browser", "web browser", "the browser", "internet"):
        for hwnd, title in windows:
            if any(b in title.lower() for b in _BROWSERS):
                return hwnd
    return None


def _list_windows() -> list[tuple[int, str]]:
    from ctypes import wintypes
    user = ctypes.windll.user32
    out: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user.IsWindowVisible(hwnd) and not user.GetWindow(hwnd, 4):  # no owner
            n = user.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value not in ("VoiceDive", "Program Manager"):
                    out.append((hwnd, buf.value))
        return True

    user.EnumWindows(cb, 0)  # top-to-bottom z-order, so recent windows win ties
    return out


def _focus(hwnd: int) -> bool:
    """Bring a window to the front and make sure it really has keyboard focus."""
    user, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, 9)  # SW_RESTORE
    for _ in range(4):
        fg = user.GetForegroundWindow()
        if fg == hwnd:
            break
        me = k32.GetCurrentThreadId()
        fg_thread = user.GetWindowThreadProcessId(fg, None)
        target_thread = user.GetWindowThreadProcessId(hwnd, None)
        user.AttachThreadInput(me, fg_thread, True)
        user.AttachThreadInput(me, target_thread, True)
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
        user.SetFocus(hwnd)
        user.AttachThreadInput(me, target_thread, False)
        user.AttachThreadInput(me, fg_thread, False)
        time.sleep(0.12)
        if user.GetForegroundWindow() != hwnd:
            _key(0x87, False)   # F24: a no-op key press lets Windows hand us the foreground
            _key(0x87, True)
            user.SetForegroundWindow(hwnd)
            time.sleep(0.1)
    time.sleep(0.1)
    return user.GetForegroundWindow() == hwnd


def focus_window(name: str) -> dict:
    wins = _list_windows()
    try:
        hwnd = pick_app_window([(h, t, _exe_of(h)) for h, t in wins], name)
    except Exception:  # noqa: BLE001
        hwnd = None
    hwnd = hwnd or pick_window(wins, name)
    if hwnd is None:
        return _result(False, f"No open window matching “{name}”")
    if not _focus(hwnd):
        return _result(False, f"Windows wouldn't bring {name} to the front")
    return _result(True, f"Switched to {name}")


def _focus_if(window: str | None) -> dict | None:
    if not window:
        return None
    r = focus_window(window)
    if not r["ok"]:
        r = open_app(window)  # not open yet: open it
    return None if r["ok"] else r


_quit_cb = None
_usage_provider = None
_upgrade_cb = None
_memory = None
import learn as _learn  # noqa: E402
import power as _power  # noqa: E402
import brain as _brain  # noqa: E402
_brain_sync = None


def set_brain_sync(fn) -> None:
    global _brain_sync
    _brain_sync = fn


def message_claude(text: str, kind: str = "note", nudge: bool = True, **extra) -> dict:
    """Leave Claude a message in the shared inbox; optionally ping Claude's chat with a 1-line nudge."""
    import bridge
    import improve
    item = bridge.send(bridge.INBOX, kind, text, **extra)
    if not nudge:
        return _result(True, f"Left Claude message {item['id']}")
    if improve.claude_busy():
        return _result(True, f"Left Claude message {item['id']} (Claude is busy; it'll see it later)")
    r = improve.handoff(f"VoiceDive left you message {item['id']} ({kind}) — read it with voicedive_inbox. "
                        f"— I am VoiceDive")
    return _result(bool(r.get("ok")), f"Sent Claude message {item['id']}")


def install_rule(info: dict, now=None) -> tuple[bool, str]:
    """The Boss's standing approval: popular (>= 7,000 stars), not a fork, not archived,
    at least 6 months old (stars can't be farmed overnight), still maintained."""
    import datetime as dt
    now = now or dt.datetime.utcnow()
    parse = lambda s: dt.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")  # noqa: E731
    if info.get("stargazers_count", 0) < 7000:
        return False, f"{info.get('stargazers_count', 0):,} stars (rule needs 7,000+)"
    if info.get("fork") or info.get("archived"):
        return False, "it's a fork or archived"
    if (now - parse(info["created_at"])).days < 180:
        return False, "repo is younger than 6 months"
    if (now - parse(info["pushed_at"])).days > 730:
        return False, "no updates in 2 years"
    return True, f"{info['stargazers_count']:,} stars, established and maintained"


def request_repo_install(repo: str, why: str) -> dict:
    """Ask Claude to review a GitHub repo and install it as a new tool.
    Repos passing the Boss's 7,000-star rule are pre-approved; others wait for the Boss."""
    repo = repo.strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return _result(False, "Give the repo as owner/name")
    try:
        code, body = _learn._req(f"https://api.github.com/repos/{repo}", token=_learn.github_token())
        info = json.loads(body) if code == 200 else None
    except Exception:  # noqa: BLE001
        info = None
    if not info:
        return _result(False, f"Couldn't find {repo} on GitHub")
    ok, why_rule = install_rule(info)
    status = "PRE-APPROVED by the Boss's 7,000-star rule" if ok else f"needs the Boss's approval ({why_rule})"
    r = message_claude(f"Install request: {repo} — {status}. Review the code, then install it into VoiceDive "
                       f"as a tool (isolated, pinned version). Why: {why}", kind="install", repo=repo,
                       preapproved=ok, stars=info.get("stargazers_count"))
    return _result(r["ok"], f"Sent {repo} to Claude ({'pre-approved' if ok else 'waiting for the Boss'})",
                   note="Claude reads the code before installing anything.")


_idle_cb = None


def set_idle_callback(fn) -> None:
    global _idle_cb
    _idle_cb = fn


def go_idle() -> dict:
    return _idle_cb() if _idle_cb else _result(False, "Idle mode isn't available")


_end_idle_cb = None


def set_end_idle(fn) -> None:
    global _end_idle_cb
    _end_idle_cb = fn


def end_idle() -> dict:
    if _end_idle_cb:
        return _end_idle_cb()
    import improve
    improve.set_forced_idle(False)
    return _result(True, "Idle mode off")


_crew_done_cb = None


def set_crew_done(fn) -> None:
    global _crew_done_cb
    _crew_done_cb = fn


def _crew_finished(worker: str, res: dict) -> None:
    import bridge
    if res.get("branch"):
        bridge.send(bridge.INBOX, "review", f"Crew member {worker} finished on {res['branch']}: {res['summary']}. "
                    f"Please review and merge if good.", branch=res["branch"], worker=worker)
    if _crew_done_cb:
        _crew_done_cb(worker, res)


def crew_status() -> dict:
    import crew
    return crew.status()


def crew_assign(worker: str, task: str, size: str = "small", screenshot: str = "") -> dict:
    import crew
    return crew.assign(worker, task, _crew_finished, size=size, screenshot=screenshot or None)


def crew_split(job: str, parts: list, size: str = "small", screenshot: str = "") -> dict:
    import crew
    return crew.assign_parts(job, [dict(p) for p in parts], _crew_finished, size=size,
                             screenshot=screenshot or None)


def crew_assign_all(task: str, size: str = "small") -> dict:
    import crew
    results = {w: crew.assign(w, task, _crew_finished, size=size)["summary"] for w in crew.WORKERS}
    started = [w for w, r in results.items() if r.endswith("is on it")]
    return _result(bool(started), f"Started: {', '.join(started) or 'nobody'}", details=results)


_vl = None


def set_voice_lock(agent) -> None:
    global _vl
    _vl = agent


def learn_voice(name: str = "boss", role: str = "") -> dict:
    if _vl is None:
        return _result(False, "Voice lock isn't running")
    n = name.strip().lower()
    n = "boss" if n in ("me", "my", "mine", "boss", "author", "") else re.sub(r"[^a-z0-9_-]+", "", n)
    role = "author" if n == "boss" else (role or "coauthor")
    if role == "author" and _vl.voices and _vl.voices.has_author and n != "boss":
        return _result(False, "There's only one Boss")
    return _vl.start_enroll(n, role)


def set_voice_role(name: str, role: str) -> dict:
    if _vl is None or _vl.voices is None:
        return _result(False, "Voice lock isn't running")
    role = {"allow": "coauthor", "allowed": "coauthor", "co-author": "coauthor", "block": "guest",
            "remove": "guest", "ignore": "ignored"}.get(role.lower().strip(), role.lower().strip())
    if role not in ("coauthor", "guest", "ignored"):
        return _result(False, "Roles: coauthor (can give commands), guest (chat only), ignored")
    return _vl.voices.set_role(re.sub(r"[^a-z0-9_-]+", "", name.strip().lower()), role)


def that_was_me() -> dict:
    return _vl.that_was_me() if _vl else _result(False, "Voice lock isn't running")


def list_voices() -> dict:
    if _vl is None or _vl.voices is None:
        return _result(False, "Voice lock isn't running")
    people = {n: p["role"] for n, p in _vl.voices.people.items()}
    return _result(True, f"{len(people)} known voice{'s' if len(people) != 1 else ''}", voices=people,
                   lock_on=_vl.voices.has_author)


def ui_night(action: str = "start") -> dict:
    import uinight
    a = action.lower().strip()
    if a == "stop":
        uinight.stop()
        return _result(True, "UI night shift stopped")
    if a == "status":
        st = uinight._load()
        return _result(True, f"{len(st.get('rounds', []))} UI rounds tonight", active=uinight.active(),
                       rounds=[{k: r.get(k) for k in ("n", "title", "result")} for r in st.get("rounds", [])])
    st = uinight.start()
    return _result(True, f"UI night shift on until {st['until'][11:16]}",
                   note="Every ~35 min the crew (Gemini CLI) tries one UI improvement on its own branch; "
                        "before/after pictures are saved for review in the morning.")


_widget_sink = None


def set_widget_sink(fn) -> None:
    global _widget_sink
    _widget_sink = fn


def show_widget(kind: str = "crew", target: str = "") -> dict:
    """Show a widget card: a crew session (gemini/codex), past conversations, usage or the night shift."""
    import widgets
    k, t = widgets.resolve(kind, target or None)
    if _widget_sink is None:
        return _result(False, "Widgets aren't available right now")
    _widget_sink("widget", {"kind": k, "target": t})
    what = {"crew": f"{(t or 'the crew').title()} session", "conversations": "conversations"
            + (f" for {t}" if t else ""), "usage": "usage", "night": "night shift"}[k]
    return _result(True, f"Showing {what}")


def close_widgets() -> dict:
    if _widget_sink is None:
        return _result(False, "Widgets aren't available right now")
    _widget_sink("widgets_close", {})
    return _result(True, "Closed the widgets")


def watch_crew(worker: str = "gemini") -> dict:
    """Open a live window showing everything a crew member is doing."""
    import crew
    lf = crew.live_log(worker.lower().strip() or "gemini")
    lf.parent.mkdir(parents=True, exist_ok=True)
    lf.touch(exist_ok=True)
    subprocess.Popen(["powershell", "-NoExit", "-Command",
                      f"$host.UI.RawUI.WindowTitle='Ultron crew - {worker} (live)'; "
                      f"Get-Content -LiteralPath '{lf}' -Wait -Tail 80 -Encoding UTF8"],
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    return _result(True, f"Opened a live view of {worker}")


def sync_brain() -> dict:
    return _brain_sync() if _brain_sync else _result(False, "Brain sync isn't running")


def set_memory(m) -> None:
    global _memory
    _memory = m


def remember(instruction: str) -> dict:
    return _memory.remember(instruction) if _memory else _result(False, "Memory isn't available")


def forget(words: str) -> dict:
    return _memory.forget(words) if _memory else _result(False, "Memory isn't available")


def list_memories() -> dict:
    if not _memory:
        return _result(False, "Memory isn't available")
    items = _memory.items()
    return _result(True, f"{len(items)} saved instruction{'s' if len(items) != 1 else ''}", items=items)


def set_upgrade_callback(fn) -> None:
    global _upgrade_cb
    _upgrade_cb = fn


def upgrade_now() -> dict:
    if _upgrade_cb is None:
        return _result(False, "Self-improvement isn't running")
    return _upgrade_cb()


def set_usage_provider(fn) -> None:
    global _usage_provider
    _usage_provider = fn


def check_usage() -> dict:
    if _usage_provider is None:
        return _result(False, "Usage tracking isn't running")
    s = _usage_provider()
    t, m = s["today"], s["this_month"]
    try:
        import improve
        s["claude_usage"] = improve.claude_usage_text() or "unknown"
    except Exception:  # noqa: BLE001
        s["claude_usage"] = "unknown"
    return _result(True, f"Gemini today {t['total_tokens']:,} tokens · month {m['total_tokens']:,}; "
                         f"{s['claude_usage']}", **s)


def set_quit_callback(fn) -> None:
    global _quit_cb
    _quit_cb = fn


def quit_voicedive() -> dict:
    if _quit_cb:
        threading.Timer(2.5, _quit_cb).start()  # let it say goodbye first
    return _result(True, "Closing VoiceDive")


# ---------- actions ----------

def _launch(target: str) -> None:
    if target.endswith(":") or ":" in target and not os.path.isabs(target):
        os.startfile(target)
    else:
        subprocess.Popen(f'start "" {target}', shell=True, creationflags=subprocess.CREATE_NO_WINDOW)


_start_apps: list[tuple[str, str]] | None = None


def _get_start_apps() -> list[tuple[str, str]]:
    """Installed apps from the Start menu: (name, AppID)."""
    global _start_apps
    if _start_apps is None:
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-StartApps | ForEach-Object { $_.Name + [char]9 + $_.AppID }"],
                capture_output=True, text=True, encoding="utf-8", timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW).stdout
            _start_apps = [tuple(l.split("\t", 1)) for l in out.splitlines() if "\t" in l]
        except Exception:  # noqa: BLE001
            _start_apps = []
    return _start_apps


def pick_start_app(apps: list[tuple[str, str]], name: str) -> str | None:
    want = _clean(name)
    if not want:
        return None
    exact = [aid for n, aid in apps if n.lower() == want]
    if exact:
        return exact[0]
    starts = sorted(((n, aid) for n, aid in apps if n.lower().startswith(want)), key=lambda x: len(x[0]))
    if starts:
        return starts[0][1]
    return None


def _exe_of(hwnd: int) -> str:
    from ctypes import wintypes
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def pick_app_window(wins: list[tuple[int, str, str]], name: str) -> int | None:
    """An open window that belongs to the named app (matched by its program name)."""
    want = _clean(name).replace(" ", "")
    if not want:
        return None
    for hwnd, _title, exe in wins:
        if exe.removesuffix(".exe").replace(" ", "") .startswith(want):
            return hwnd
    return None


def open_app(name: str) -> dict:
    spoken = _clean(name)
    # 1. already open? just bring it to the front
    try:
        wins = [(h, t, _exe_of(h)) for h, t in _list_windows()]
        hwnd = pick_app_window(wins, spoken)
    except Exception:  # noqa: BLE001
        hwnd = None
    if hwnd and _focus(hwnd):
        return _result(True, f"Switched to {spoken.title()}")
    # 2. known command
    target = APP_ALIASES.get(spoken)
    if target:
        try:
            _launch(target)
            return _result(True, f"Opened {spoken.title()}")
        except OSError as e:
            return _result(False, f"Couldn't open {spoken}: {e}")
    # 3. installed app from the Start menu (Claude, WhatsApp, Spotify...)
    app_id = pick_start_app(_get_start_apps(), spoken)
    if app_id:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
        time.sleep(1.5)
        return _result(True, f"Opened {spoken.title()}")
    # 4. a website with that name
    if spoken in SITE_ALIASES:
        return open_url(spoken)
    # 5. last resort: Start menu search
    _chord([_VK["win"]])
    time.sleep(0.6)
    _set_clipboard(spoken)
    _chord([_VK["ctrl"], ord("V")])
    time.sleep(0.9)
    _chord([_VK["enter"]])
    return _result(True, f"Searched Start for “{spoken}”",
                   note="Launched via Start search; the top result was opened, which may not be exact.")


def open_url(target: str) -> dict:
    url = resolve_url(target)
    try:
        os.startfile(url)
    except OSError as e:
        return _result(False, f"Couldn't open {url}: {e}")
    host = urllib.parse.urlparse(url).netloc.replace("www.", "")
    label = "Searched Google" if "google.com/search" in url else f"Opened {host}"
    return _result(True, label, url=url)


# ---------- files: save anywhere in your folders, search, open ----------

_KNOWN = {
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
    "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
    "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
}
_folders_cache: dict[str, Path] | None = None


def user_folders() -> dict[str, Path]:
    """Real locations of Desktop, Documents, Downloads... (they may live in OneDrive)."""
    global _folders_cache
    if _folders_cache is None:
        import uuid
        out = {}
        for name, guid in _KNOWN.items():
            try:
                g = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
                p = ctypes.c_wchar_p()
                if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                    out[name] = Path(p.value)
                    ctypes.windll.ole32.CoTaskMemFree(p)
            except Exception:  # noqa: BLE001
                pass
            out.setdefault(name, Path.home() / name.title())
        out["voicedive"] = DEFAULT_FILES_DIR
        _folders_cache = out
    return _folders_cache


def resolve_save_path(filename: str, folder: str | None, home: Path | None = None,
                      folders: dict | None = None, default: Path | None = None) -> Path | None:
    home = Path(home or Path.home()).resolve()
    folders = folders if folders is not None else user_folders()
    name = (filename or "note.txt").strip().strip('"').replace("/", "\\")
    raw = Path(name)
    if raw.is_absolute():
        path = raw
    else:
        first, _, rest = name.partition("\\")
        key = (folder or "").strip().lower()
        if not key and rest and first.lower() in folders:   # "Desktop\\index.html"
            key, name = first.lower(), rest
        base = Path(folders.get(key, default or DEFAULT_FILES_DIR))
        path = base / name
    path = path.resolve()
    if home != path and home not in path.parents:
        return None
    return path


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    i = 1
    while (cand := path.with_name(f"{path.stem} ({i}){path.suffix}")).exists():
        i += 1
    return cand


_TEXT_EXT = {".txt", ".md", ".html", ".htm", ".css", ".js", ".ts", ".py", ".json", ".csv", ".xml",
             ".yml", ".yaml", ".ini", ".bat", ".ps1", ".java", ".c", ".cpp", ".cs", ".sql", ".log"}


def write_file_and_open(filename: str, content: str, folder: str | None = None,
                        base_dir: Path | None = None, open_after: bool = True,
                        home: Path | None = None, folders: dict | None = None) -> dict:
    path = resolve_save_path(filename, folder, home=home, folders=folders, default=base_dir)
    if path is None:
        return _result(False, "Refused: files can only be saved inside your user folder")
    path = _unique(path)                      # never overwrite an existing file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="")
    if open_after:
        if path.suffix.lower() in _TEXT_EXT or not path.suffix:
            subprocess.Popen(["notepad.exe", str(path)])
        else:
            os.startfile(str(path))
    return _result(True, f"Saved {path.name} in {path.parent.name}", path=str(path))


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-.]+", " ", s.lower()).strip()


def rank_paths(paths: list[str], query: str) -> list[str]:
    words = _norm(query).split()
    q = " ".join(words)
    scored, seen = [], set()
    for p in paths:
        key = p.lower()
        if key in seen:
            continue
        seen.add(key)
        name = os.path.basename(p.rstrip("\\/"))
        stem = _norm(os.path.splitext(name)[0]) if "." in name else _norm(name)
        full = _norm(name)
        if not all(w in full for w in words):
            continue
        tier = 0 if stem == q or full == q else 1 if stem.startswith(q) else 2
        scored.append((tier, p.count("\\"), len(p), p))
    return [p for *_, p in sorted(scored)]


_SKIP_DIRS = {"appdata", "node_modules", ".git", "$recycle.bin", "windows", "program files",
              "program files (x86)", "programdata", ".venv", "venv", "__pycache__", "system volume information"}


def walk_search(query: str, roots: list, budget: float = 3.0, limit: int = 60) -> list[str]:
    words = _norm(query).split()
    found, deadline = [], time.monotonic() + budget
    stack = [str(r) for r in roots if os.path.isdir(r)]
    while stack and time.monotonic() < deadline and len(found) < limit:
        d = stack.pop(0)  # breadth-first: shallow matches first
        try:
            with os.scandir(d) as it:
                for e in it:
                    n = e.name
                    if all(w in _norm(n) for w in words):
                        found.append(e.path)
                    try:
                        if e.is_dir(follow_symlinks=False) and n.lower() not in _SKIP_DIRS and not n.startswith("."):
                            stack.append(e.path)
                    except OSError:
                        pass
        except OSError:
            continue
    return found


def index_search(query: str, limit: int = 40) -> list[str]:
    """Windows Search index (instant, covers your user folders)."""
    import comtypes.client
    words = [w.replace("'", "''") for w in _norm(query).split() if w]
    if not words:
        return []
    where = " AND ".join(f"System.FileName LIKE '%{w}%'" for w in words)
    sql = f"SELECT TOP {limit} System.ItemPathDisplay FROM SYSTEMINDEX WHERE {where}"
    conn = comtypes.client.CreateObject("ADODB.Connection", dynamic=True)
    conn.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
    try:
        rs = conn.Execute(sql)
        rs = rs[0] if isinstance(rs, tuple) else rs
        out = []
        while not rs.EOF:
            out.append(str(rs.Fields.Item(0).Value))
            rs.MoveNext()
        return out
    finally:
        conn.Close()


def _drive_roots() -> list[str]:
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{chr(65 + i)}:\\" for i in range(26) if mask >> i & 1 and chr(65 + i) not in "AB"]


def find_files(query: str, kind: str = "any") -> dict:
    hits: list[str] = []
    try:
        hits = index_search(query)
    except Exception:  # noqa: BLE001
        pass
    # quick shallow look through your own folders (catches exact folder names the index ranks low)
    mine = list(dict.fromkeys(map(str, [*user_folders().values(), Path.home()])))
    hits += walk_search(query, mine, budget=1.2)
    if not rank_paths(hits, query):
        hits += walk_search(query, _drive_roots(), budget=3.0)
    ranked = rank_paths(hits, query)
    if kind in ("file", "folder"):
        ranked = [p for p in ranked if os.path.isdir(p) == (kind == "folder")]
    ranked = [p for p in ranked if os.path.exists(p)][:8]
    if not ranked:
        return _result(False, f"No files matching “{query}”")
    items = [{"path": p, "type": "folder" if os.path.isdir(p) else "file"} for p in ranked]
    return _result(True, f"Found {len(items)} match{'es' if len(items) > 1 else ''} for “{query}”", results=items)


def open_path(path: str) -> dict:
    p = Path(path.strip().strip('"'))
    if not p.exists():
        return _result(False, f"{p.name or path} doesn't exist")
    os.startfile(str(p))
    return _result(True, f"Opened {p.name}")


_TEXT_TYPES = ("EditControl", "DocumentControl", "ComboBoxControl")


def _screen_size() -> tuple[int, int]:
    try:
        u = ctypes.windll.user32
        return u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    except Exception:  # noqa: BLE001
        return 1920, 1080


def is_text_box(ctype: str, left: int, top: int, right: int, bottom: int) -> bool:
    """A real text box: Edit/ComboBox, or a Document that isn't a whole web page."""
    if ctype not in _TEXT_TYPES or right - left < 20 or bottom - top < 10:
        return False
    if ctype == "DocumentControl":
        sw, sh = _screen_size()
        if (right - left) * (bottom - top) > 0.6 * sw * sh:
            return False
    return True


def pick_input(cands: list[tuple]) -> int | None:
    """Index of the best text box: an Edit box first, then the lowest on screen
    (chat apps keep the message box at the bottom)."""
    best, best_key = None, None
    for i, (ctype, _name, left, top, right, bottom) in enumerate(cands):
        if not is_text_box(ctype, left, top, right, bottom):
            continue
        key = (ctype != "DocumentControl", bottom, -(bottom - top))
        if best_key is None or key > best_key:
            best, best_key = i, key
    return best


def _ensure_text_focus() -> str:
    """Make sure the caret is in a text box of the front window; click one if needed."""
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        focused = auto.GetFocusedControl()
        if focused is not None:
            try:
                fr = focused.BoundingRectangle
                if is_text_box(focused.ControlTypeName, fr.left, fr.top, fr.right, fr.bottom):
                    return focused.Name or "text box"
            except Exception:  # noqa: BLE001
                pass
        root = auto.GetForegroundControl()
        if root is None:
            return ""
        root = root.GetTopLevelControl() or root
        cands, ctrls = [], []
        deadline = time.monotonic() + 3
        for ctrl, _d in auto.WalkControl(root, maxDepth=40):
            if time.monotonic() > deadline:
                break
            if ctrl.ControlTypeName not in _TEXT_TYPES:
                continue
            try:
                if ctrl.IsOffscreen:
                    continue
                r = ctrl.BoundingRectangle
            except Exception:  # noqa: BLE001
                continue
            cands.append((ctrl.ControlTypeName, ctrl.Name, r.left, r.top, r.right, r.bottom))
            ctrls.append(ctrl)
        i = pick_input(cands)
        if i is None:
            return ""
        _, name, l, t, r_, b = cands[i]
        try:
            ctrls[i].SetFocus()
        except Exception:  # noqa: BLE001
            pass
        _click_point((l + r_) / 2, (t + b) / 2)
        time.sleep(0.15)
        return name or "text box"


def _wheel(delta: int) -> None:
    ctypes.windll.user32.mouse_event(0x0800, 0, 0, delta, 0)   # MOUSEEVENTF_WHEEL


def scroll(direction: str = "down", amount: int = 5, window: str | None = None) -> dict:
    """Scroll the window under the mouse (or the named window, centred first)."""
    if (err := _focus_if(window)):
        return err
    if window:  # put the pointer over the focused window so the wheel goes there
        from ctypes import wintypes
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(r))
        ctypes.windll.user32.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    n = max(1, min(int(amount or 5), 20))
    up = direction.lower().strip() in ("up", "top", "back")
    _wheel((120 if up else -120) * n)
    return _result(True, f"Scrolled {'up' if up else 'down'}")


def type_text(text: str, window: str | None = None, submit: bool = False) -> dict:
    if (err := _focus_if(window)):
        return err
    try:
        target = _ensure_text_focus()
    except Exception:  # noqa: BLE001
        target = ""
    previous = _get_clipboard()
    try:
        _set_clipboard(text)
    except Exception as e:  # noqa: BLE001
        return _result(False, f"Couldn't type: {e}")
    time.sleep(0.05)
    _chord([_VK["ctrl"], ord("V")])
    time.sleep(0.25)
    if submit:
        _chord([_VK["enter"]])
    if previous is not None:  # give the user their clipboard back
        time.sleep(0.2)
        try:
            _set_clipboard(previous)
        except Exception:  # noqa: BLE001
            pass
    preview = text if len(text) <= 28 else text[:25] + "…"
    where = f" into {target}" if target and target != "text box" else ""
    return _result(True, ("Sent" if submit else "Typed") + f" “{preview}”{where}",
                   note="" if target else "No text box was found; typed into whatever had focus.")


def press_keys(keys: str, window: str | None = None) -> dict:
    if (err := _focus_if(window)):
        return err
    vks = []
    for part in re.split(r"\s*\+\s*", keys.strip()):
        vk = _vk_for(part)
        if vk is None:
            return _result(False, f"Unknown key “{part}”")
        vks.append(vk)
    _chord(vks)
    return _result(True, f"Pressed {keys}")


async def run_command(command: str) -> dict:
    if is_blocked(command):
        return _result(False, "Refused: that command could delete or break things")
    try:
        proc = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-NonInteractive", "-Command", command,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
    except asyncio.TimeoutError:
        proc.kill()
        return _result(False, "Command timed out after 20 s")
    text = out.decode("utf-8", errors="replace").strip()
    if len(text) > 2000:
        text = text[:2000] + "\n…(truncated)"
    ok = proc.returncode == 0
    return _result(ok, "Ran a command" if ok else "Command failed", output=text)


# ---------- search + YouTube ----------

SEARCH_URLS: dict[str, str] = {
    "google": "https://www.google.com/search?q={q}",
    "web": "https://www.google.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "images": "https://www.google.com/search?tbm=isch&q={q}",
    "maps": "https://www.google.com/maps/search/{q}",
    "amazon": "https://www.amazon.com/s?k={q}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
    "github": "https://github.com/search?q={q}",
    "reddit": "https://www.reddit.com/search/?q={q}",
    "gmail": "https://mail.google.com/mail/u/0/#search/{q}",
    "spotify": "https://open.spotify.com/search/{q}",
    "news": "https://news.google.com/search?q={q}",
    "chatgpt": "https://chatgpt.com/?q={q}",
    "scholar": "https://scholar.google.com/scholar?q={q}",
    "google scholar": "https://scholar.google.com/scholar?q={q}",
    "arxiv": "https://arxiv.org/search/?searchtype=all&query={q}",
}

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/140 Safari/537.36")


def search_url(query: str, site: str = "google") -> str:
    key = _clean(site or "google")
    tpl = SEARCH_URLS.get(key)
    if tpl is None:
        return SEARCH_URLS["google"].format(q=urllib.parse.quote_plus(f"{query} {site}"))
    q = urllib.parse.quote(query) if "{q}" in tpl and ("/search/" in tpl or "#search/" in tpl) \
        else urllib.parse.quote_plus(query)
    return tpl.format(q=q)


def search(query: str, site: str = "google") -> dict:
    url = search_url(query, site)
    os.startfile(url)
    return _result(True, f"Searched {(site or 'Google').title()} for “{query}”", url=url)


def _fetch(url: str) -> str:
    import urllib.request
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "replace")


def first_video_id(html: str) -> str | None:
    m = re.search(r'"videoId":"([\w-]{11})"', html)
    return m.group(1) if m else None


def play_youtube(query: str) -> dict:
    results = SEARCH_URLS["youtube"].format(q=urllib.parse.quote_plus(query))
    try:
        vid = first_video_id(_fetch(results))
    except Exception:  # noqa: BLE001
        vid = None
    if vid:
        os.startfile(f"https://www.youtube.com/watch?v={vid}")
        return _result(True, f"Playing “{query}” on YouTube")
    os.startfile(results)
    return _result(True, f"Opened YouTube results for “{query}”",
                   note="Couldn't auto-pick a video; the results page is open.")


# ---------- screen on demand ----------

_screen_sender = None


def set_screen_sender(fn) -> None:
    global _screen_sender
    _screen_sender = fn


async def look_at_screen() -> dict:
    if _screen_sender is None:
        return _result(False, "Can't see the screen right now")
    await _screen_sender()
    return _result(True, "Looked at the screen",
                   note="The current screenshot was just sent to you as an image.")


# ---------- clicking (native, no DeskDive) ----------

def _click_point(x: int, y: int) -> None:
    user = ctypes.windll.user32
    user.SetCursorPos(int(x), int(y))
    time.sleep(0.03)
    user.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    time.sleep(0.03)
    user.mouse_event(0x0004, 0, 0, 0, 0)  # left up


def click_at(x: float, y: float) -> dict:
    user = ctypes.windll.user32
    w, h = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    _click_point(float(x) * w, float(y) * h)
    return _result(True, f"Clicked at ({float(x):.2f}, {float(y):.2f})")


def click_on(text: str) -> dict:
    """Find a visible button/link/item in the front window by its text and click it."""
    import uiautomation as auto
    want = text.strip().lower()
    if not want:
        return _result(False, "Nothing to click")
    with auto.UIAutomationInitializerInThread():
        root = auto.GetForegroundControl()
        if root is None:
            return _result(False, "No active window")
        root = root.GetTopLevelControl() or root
        best, best_score = None, 0
        deadline = time.monotonic() + 4
        for ctrl, _depth in auto.WalkControl(root, maxDepth=30):
            if time.monotonic() > deadline:
                break
            name = (ctrl.Name or "").strip().lower()
            if not name or want not in name:
                continue
            try:
                if ctrl.IsOffscreen:
                    continue
                r = ctrl.BoundingRectangle
            except Exception:  # noqa: BLE001
                continue
            if r.width() <= 0 or r.height() <= 0:
                continue
            score = 3 if name == want else 2 if name.startswith(want) else 1
            if score > best_score:
                best, best_score = (ctrl.Name, r), score
                if score == 3:
                    break
        if best is None:
            return _result(False, f"Couldn't find “{text}” on screen")
        name, r = best
        _click_point((r.left + r.right) / 2, (r.top + r.bottom) / 2)
        return _result(True, f"Clicked “{name[:40]}”")


# ---------- declarations + dispatch ----------

def _decl(fn_name, description, **props):
    required = [k for k, v in props.items() if not v.pop("optional", False)]
    decl = {"name": fn_name, "description": description}
    if props:
        decl["parameters"] = {"type": "object", "properties": props, "required": required}
    return decl


DECLARATIONS: list[dict] = [
    _decl("play_youtube", "Find and play a video/song on YouTube right away.", query={"type": "string"}),
    _decl("search", "Search a site. site: google, youtube, images, maps, amazon, wikipedia, github, reddit, gmail, spotify, news.",
          query={"type": "string"}, site={"type": "string", "optional": True}),
    _decl("open_url", "Open a website by name, domain or URL.", target={"type": "string"}),
    _decl("open_app", "Open a desktop app by name.", name={"type": "string"}),
    _decl("write_file_and_open", "Create a new file with full content and open it. folder: desktop, documents, "
          "downloads, pictures, music, videos (default: Documents\\VoiceDive). Never overwrites.",
          filename={"type": "string"}, content={"type": "string"}, folder={"type": "string", "optional": True}),
    _decl("find_files", "Find files/folders on this PC by name (instant). kind: any, file or folder. "
          "Returns paths; then use open_path.", query={"type": "string"}, kind={"type": "string", "optional": True}),
    _decl("open_path", "Open a file or folder by its full path (from find_files).", path={"type": "string"}),
    _decl("type_text", "Type into an app's text box (finds the box itself). window: app to focus first "
          "(e.g. claude, notepad, whatsapp). submit=true presses Enter after, e.g. to send a message/prompt.",
          text={"type": "string"}, window={"type": "string", "optional": True},
          submit={"type": "boolean", "optional": True}),
    _decl("press_keys", "Press keys, e.g. enter, ctrl+w (close tab), space, volumeup, playpause. "
          "Set window (e.g. youtube, chrome, browser) so keys go to the right app.",
          keys={"type": "string"}, window={"type": "string", "optional": True}),
    _decl("scroll", "Scroll a page/window. direction: up or down; amount: 1-20 wheel notches (5 ≈ half a "
          "page); window: app to scroll (optional, else whatever is under the mouse).",
          direction={"type": "string"}, amount={"type": "integer", "optional": True},
          window={"type": "string", "optional": True}),
    _decl("focus_window", "Bring an open window to the front by app name or title.", name={"type": "string"}),
    _decl("check_usage", "How much Gemini API usage (tokens, requests, sessions, quota/limit hits) VoiceDive has "
          "used today, this month and overall."),
    _decl("remember", "Permanently save a standing instruction or preference from the Boss, written as a clear "
          "rule, e.g. \"When the Boss says 'shut up', close yourself (quit_voicedive).\"", instruction={"type": "string"}),
    _decl("forget", "Delete saved instructions containing these words.", words={"type": "string"}),
    _decl("list_memories", "List all saved standing instructions."),
    _decl("github_search", "Search GitHub. kind: repositories, users, code, issues.",
          query={"type": "string"}, kind={"type": "string", "optional": True}),
    _decl("hackernews_search", "Hacker News stories for a query, or the front page if query is empty.",
          query={"type": "string", "optional": True}),
    _decl("papers_search", "Find research papers. source: arxiv (default) or semantic (Semantic Scholar).",
          query={"type": "string"}, source={"type": "string", "optional": True}),
    _decl("read_url", "Read a web page / README / paper abstract as text, to learn from it.", url={"type": "string"}),
    _decl("save_learning", "Save a short lesson or insight to your learning notes.",
          note={"type": "string"}, source={"type": "string", "optional": True}),
    _decl("github_action", "Act on GitHub as your own account. action: star (target owner/repo), follow (target "
          "username), comment (target owner/repo#number, body), issue (target owner/repo, title, body). One star/"
          "follow per day happens automatically; everything else waits for the Boss's approval.",
          action={"type": "string"}, target={"type": "string"}, body={"type": "string", "optional": True},
          title={"type": "string", "optional": True}),
    _decl("pending_github_actions", "List GitHub actions waiting for the Boss's approval."),
    _decl("approve_github_action", "Carry out a pending GitHub action. ONLY when the Boss himself clearly says "
          "to approve it.", pending_id={"type": "string"}),
    _decl("update_core_instructions", "Add an instruction to your own core instructions (persists, synced to "
          "your private core repo).", text={"type": "string"}),
    _decl("message_claude", "Send Claude (your builder) a message through the shared inbox, e.g. a bug, idea or "
          "question. Claude reads it with its VoiceDive tools.", text={"type": "string"}),
    _decl("request_repo_install", "Ask Claude to review a GitHub repo (owner/name) and install it as a new tool "
          "for you, after the Boss approves.", repo={"type": "string"}, why={"type": "string"}),
    _decl("go_idle", "The Boss says go idle / he's leaving: count as away right now and start learning and "
          "self-upgrading immediately (within the credit budget)."),
    _decl("end_idle", "The Boss is back (\"I'm back\", \"stop idling\"): leave idle mode."),
    _decl("crew_status", "Who's in your crew (Gemini CLI, Qwen Code, Mistral Vibe), who's ready or busy."),
    _decl("crew_assign", "Give one crew member a coding task on VoiceDive. worker: gemini or codex (GPT). "
          "size: small (quick fix, fast model) or big (multi-file/hard, stronger model). screenshot: widget or "
          "screen for anything visual (attached so they can see it). Runs on its own branch; you're told the "
          "result (summary, files, tests) when done.", worker={"type": "string"}, task={"type": "string"},
          size={"type": "string", "optional": True}, screenshot={"type": "string", "optional": True}),
    _decl("crew_split", "Split one job between crew members working in parallel, e.g. part 1 to gemini, part 2 "
          "to codex. parts: list of {worker, task}.", job={"type": "string"},
          parts={"type": "array", "items": {"type": "object", "properties": {
              "worker": {"type": "string"}, "task": {"type": "string"}}, "required": ["worker", "task"]}},
          size={"type": "string", "optional": True}, screenshot={"type": "string", "optional": True}),
    _decl("crew_assign_all", "Give the same task to every ready crew member at once (they work in parallel).",
          task={"type": "string"}, size={"type": "string", "optional": True}),
    _decl("learn_voice", "Learn someone's voice (they talk ~30 s). name: boss for the Boss himself, or the "
          "person's name. role: coauthor (can give commands) or guest (chat only).",
          name={"type": "string"}, role={"type": "string", "optional": True}),
    _decl("set_voice_role", "Change what a known person may do. role: coauthor (allowed to give commands), "
          "guest (permission removed), ignored (don't listen to them).", name={"type": "string"},
          role={"type": "string"}),
    _decl("list_voices", "Who's voice-enrolled and what each may do."),
    _decl("that_was_me", "The Boss says the sentence you didn't recognise was really him: add it to his voice."),
    _decl("uninstall_app", "Prepare to uninstall an app (needs the Boss's spoken yes via confirm_action).",
          name={"type": "string"}),
    _decl("free_space", "Measure how much space can be freed (old temp files + Recycle Bin); needs a yes."),
    _decl("power", "mode: shutdown, restart (need a yes), sleep, lock, abort (cancels a pending shutdown).",
          mode={"type": "string"}),
    _decl("confirm_action", "Carry out a prepared critical action, ONLY right after the Boss clearly said yes.",
          token={"type": "string"}),
    _decl("ui_night", "Overnight UI improvement shift by the crew. action: start, stop or status.",
          action={"type": "string", "optional": True}),
    _decl("show_widget", "Show a widget card on screen. kind: crew (a CLI agent session; target gemini/codex "
          "or empty for the current one), conversations (target today/yesterday/YYYY-MM-DD, or empty for the "
          "list of days), usage (tokens and limits), night (the UI night shift).",
          kind={"type": "string"}, target={"type": "string", "optional": True}),
    _decl("close_widgets", "Close all widget cards."),
    _decl("watch_crew", "Open a live window showing what a crew member (gemini) is doing right now.",
          worker={"type": "string", "optional": True}),
    _decl("sync_brain", "Push your core, memory and conversations to your private GitHub repos now."),
    _decl("upgrade_now", "Research new ideas, let the critic pick the strongest, and send it to Claude to build "
          "into VoiceDive (only if Claude isn't busy). Takes ~30 s."),
    _decl("quit_voicedive", "Close VoiceDive itself when the user asks you to stop/quit/close yourself."),
    _decl("run_command", "Run a harmless PowerShell command, returns output.", command={"type": "string"}),
    _decl("look_at_screen", "See the current screen. Use before clicking or when asked about the screen."),
    _decl("click_on", "Click visible text/button on screen.", text={"type": "string"}),
    _decl("click_at", "Click a screen point; x,y are 0..1 fractions.", x={"type": "number"}, y={"type": "number"}),
]

_SYNC = {"open_app": open_app, "open_url": open_url, "write_file_and_open": write_file_and_open,
         "type_text": type_text, "press_keys": press_keys, "search": search,
         "play_youtube": play_youtube, "focus_window": focus_window,
         "quit_voicedive": quit_voicedive, "click_on": click_on, "click_at": click_at,
         "find_files": find_files, "open_path": open_path, "scroll": scroll, "check_usage": check_usage, "upgrade_now": upgrade_now,
         "remember": remember, "forget": forget, "list_memories": list_memories,
         "github_search": _learn.github_search, "hackernews_search": _learn.hackernews_search,
         "papers_search": _learn.papers_search, "read_url": _learn.read_url,
         "save_learning": _learn.save_learning, "github_action": _learn.github_action,
         "pending_github_actions": _learn.pending_github_actions,
         "approve_github_action": _learn.approve_github_action,
         "update_core_instructions": lambda text: _brain.add_core_instruction(text), "sync_brain": sync_brain, "go_idle": go_idle, "ui_night": ui_night, "watch_crew": watch_crew, "show_widget": show_widget, "close_widgets": close_widgets, "learn_voice": learn_voice, "set_voice_role": set_voice_role,
         "list_voices": list_voices, "that_was_me": that_was_me, "uninstall_app": lambda name: _power.uninstall_app(name),
         "free_space": lambda: _power.free_space(), "power": lambda mode: _power.power(mode),
         "confirm_action": lambda token: _power.confirm_action(token), "crew_status": crew_status, "crew_assign": crew_assign, "crew_split": crew_split,
         "crew_assign_all": crew_assign_all, "end_idle": end_idle,
         "message_claude": lambda text: message_claude(text), "request_repo_install": request_repo_install}
_ASYNC = {"run_command": run_command, "look_at_screen": look_at_screen}


async def dispatch(name: str, args: dict) -> dict:
    try:
        if name in _SYNC:
            return await asyncio.to_thread(_SYNC[name], **args)
        if name in _ASYNC:
            return await _ASYNC[name](**args)
        return _result(False, f"Unknown action {name}")
    except TypeError as e:
        return _result(False, f"Bad arguments for {name}: {e}")
    except Exception as e:  # noqa: BLE001
        return _result(False, f"{name} failed: {e}")
