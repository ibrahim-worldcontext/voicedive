"""Critical PC actions: uninstall apps, free space, shut down / restart.

Every critical action is two steps: Ultron describes it and gets a token; it only happens when the
Boss's own voice confirms ("yes") within 60 s (confirm_action). Some things can never be removed.
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

# Never uninstall these: Windows itself, drivers, security, runtimes, and the tools Ultron runs on.
_PROTECTED = re.compile(
    r"windows|microsoft edge|webview2|defender|security|driver|intel|realtek|nvidia|amd |radeon|"
    r"visual c\+\+|\.net|directx|python|git\b|^git$|node\.?js|powershell|claude|voicedive|ultron|"
    r"microsoft store|app installer|winget|bios|firmware|chipset|bluetooth|wi-?fi|synaptics|dell",
    re.IGNORECASE)


def is_protected(name: str) -> bool:
    return bool(_PROTECTED.search(name))


def pick_app(apps: list[dict], name: str) -> dict | None:
    want = name.strip().lower()
    exact = [a for a in apps if a["name"].lower() == want]
    if exact:
        return exact[0]
    starts = sorted((a for a in apps if a["name"].lower().startswith(want)), key=lambda a: len(a["name"]))
    if starts:
        return starts[0]
    contains = sorted((a for a in apps if want in a["name"].lower()), key=lambda a: len(a["name"]))
    return contains[0] if contains else None


class Pending:
    def __init__(self, ttl: float = 60):
        self.ttl = ttl
        self.items: dict[str, dict] = {}

    def add(self, action: dict, now: float | None = None) -> str:
        tok = uuid.uuid4().hex[:4]
        self.items[tok] = {**action, "at": now if now is not None else time.time()}
        return tok

    def take(self, tok: str, now: float | None = None) -> dict | None:
        a = self.items.pop(tok.strip().lower(), None)
        now = now if now is not None else time.time()
        if a is None or now - a["at"] > self.ttl:
            return None
        return a


pending = Pending()


# ---------- installed apps ----------

def installed_apps() -> list[dict]:
    import winreg
    out, seen = [], set()
    roots = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in roots:
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                sub = winreg.OpenKey(key, winreg.EnumKey(key, i))
                get = lambda n: winreg.QueryValueEx(sub, n)[0]  # noqa: E731
                name = get("DisplayName")
            except OSError:
                continue
            try:
                if get("SystemComponent") == 1:
                    continue
            except OSError:
                pass
            if name in seen:
                continue
            seen.add(name)
            app = {"name": name, "id": winreg.EnumKey(key, i)}
            for field in ("QuietUninstallString", "UninstallString", "Publisher"):
                try:
                    app[field] = get(field)
                except OSError:
                    pass
            out.append(app)
    return out


def uninstall_app(name: str) -> dict:
    app = pick_app(installed_apps(), name)
    if not app:
        return {"ok": False, "summary": f"No installed app called {name}"}
    if is_protected(app["name"]):
        return {"ok": False, "summary": f"Refused: {app['name']} is protected (system, driver, security or a tool I run on)"}
    tok = pending.add({"action": "uninstall", "name": app["name"], "app": app})
    return {"ok": True, "summary": f"Ready to uninstall {app['name']} — needs your yes",
            "confirm_token": tok, "note": f"Ask the Boss to confirm uninstalling {app['name']}. If he says yes, "
            f"call confirm_action with token {tok} (valid 60 s)."}


def _do_uninstall(app: dict) -> dict:
    r = subprocess.run(["winget", "uninstall", "--name", app["name"], "--exact", "--silent",
                        "--accept-source-agreements", "--disable-interactivity"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode == 0:
        return {"ok": True, "summary": f"Uninstalled {app['name']}"}
    quiet = app.get("QuietUninstallString")
    if quiet:
        q = subprocess.run(quiet, shell=True, capture_output=True, timeout=900,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        if q.returncode == 0:
            return {"ok": True, "summary": f"Uninstalled {app['name']}"}
    return {"ok": False, "summary": f"Couldn't uninstall {app['name']} silently",
            "detail": (r.stdout or r.stderr)[-300:],
            "note": "It may need its own uninstaller window; the Boss can remove it in Settings > Apps."}


# ---------- free space ----------

TEMP_DIRS = [Path(os.environ.get("TEMP", "")), Path(os.environ.get("LOCALAPPDATA", "")) / "Temp"]


def measure_old_files(root: Path, days: float) -> int:
    cutoff, total = time.time() - days * 86400, 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            try:
                st = os.stat(os.path.join(dirpath, f))
                if st.st_mtime < cutoff:
                    total += st.st_size
            except OSError:
                pass
    return total


def delete_old_files(root: Path, days: float) -> int:
    cutoff, freed = time.time() - days * 86400, 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            try:
                st = os.stat(p)
                if st.st_mtime < cutoff:
                    os.remove(p)
                    freed += st.st_size
            except OSError:
                pass   # in use: skip
    return freed


def _recycle_bin_bytes() -> int:
    class SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]
    info = SHQUERYRBINFO(ctypes.sizeof(SHQUERYRBINFO), 0, 0)
    ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
    return int(info.i64Size)


def _free_disk() -> int:
    free = ctypes.c_ulonglong(0)
    ctypes.windll.kernel32.GetDiskFreeSpaceExW("C:\\", None, None, ctypes.byref(free))
    return free.value


def free_space() -> dict:
    temp = sum(measure_old_files(d, 1) for d in set(TEMP_DIRS) if d.exists())
    rb = _recycle_bin_bytes()
    gb = (temp + rb) / 1e9
    tok = pending.add({"action": "free_space"})
    return {"ok": True, "summary": f"Can free about {gb:.1f} GB — needs your yes", "confirm_token": tok,
            "temp_gb": round(temp / 1e9, 2), "recycle_bin_gb": round(rb / 1e9, 2),
            "note": f"This deletes old temporary files and permanently empties the Recycle Bin "
                    f"({rb / 1e9:.1f} GB, can't be undone). Ask the Boss to confirm; if yes, confirm_action {tok}."}


def _do_free_space() -> dict:
    before = _free_disk()
    for d in set(TEMP_DIRS):
        if d.exists():
            delete_old_files(d, 1)
    ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)   # no confirm, no progress, no sound
    gained = max(0, _free_disk() - before)
    return {"ok": True, "summary": f"Freed {gained / 1e9:.1f} GB", "free_gb_now": round(_free_disk() / 1e9, 1)}


# ---------- power ----------

def power(mode: str) -> dict:
    mode = mode.lower().strip()
    if mode in ("abort", "cancel"):
        subprocess.run(["shutdown", "/a"], creationflags=subprocess.CREATE_NO_WINDOW)
        return {"ok": True, "summary": "Cancelled the shutdown"}
    if mode == "lock":
        ctypes.windll.user32.LockWorkStation()
        return {"ok": True, "summary": "Locked the PC"}
    if mode == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return {"ok": True, "summary": "Going to sleep"}
    if mode not in ("shutdown", "restart"):
        return {"ok": False, "summary": "Power modes: shutdown, restart, sleep, lock, abort"}
    tok = pending.add({"action": "power", "mode": mode})
    return {"ok": True, "summary": f"Ready to {mode} — needs your yes", "confirm_token": tok,
            "note": f"Ask the Boss to confirm the {mode}. If yes, confirm_action {tok}. "
                    f"It happens 60 s later and can be cancelled with power abort."}


def _do_power(mode: str) -> dict:
    flag = "/s" if mode == "shutdown" else "/r"
    subprocess.run(["shutdown", flag, "/t", "60", "/c", f"Ultron: {mode} in 60 seconds. Say 'abort shutdown' to cancel."],
                   creationflags=subprocess.CREATE_NO_WINDOW)
    return {"ok": True, "summary": f"{mode.title()} in 60 seconds (say 'abort shutdown' to cancel)"}


def confirm_action(token: str) -> dict:
    a = pending.take(token)
    if not a:
        return {"ok": False, "summary": "That confirmation expired or doesn't exist — ask again"}
    if a["action"] == "uninstall":
        return _do_uninstall(a["app"])
    if a["action"] == "free_space":
        return _do_free_space()
    if a["action"] == "power":
        return _do_power(a["mode"])
    return {"ok": False, "summary": "Unknown action"}
