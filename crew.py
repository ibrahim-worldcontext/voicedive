"""VoiceDive's crew: other free AI coding CLIs it can hand tasks to, all at once.

Each task runs headless in its own git worktree + branch (crew/<worker>-<id>) of the VoiceDive
repo, so workers never trample each other or the running copy. When a worker finishes, the
tests run on its branch and the result is committed there; Claude reviews and merges.
Every exchange is logged: crew/master.md (all workers) + crew/<worker>.md (one per worker),
mirrored to the private GitHub repo voicedive-crew.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import logging
import os
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

log = logging.getLogger("voicedive")
PROJECT = Path(__file__).resolve().parent
WORKTREES = PROJECT.parent / "voicedive-crew"
CREW_DIR = Path.home() / "Documents" / "VoiceDive" / "crew"
MASTER_PROMPT = PROJECT / "MASTER_PROMPT.md"
NPM = Path.home() / ".voicedive-crew" / "npm"   # outside AppData, so every app (not just Claude) can see it
VIBE = Path.home() / ".voicedive-crew" / "vibe" / "Scripts" / "vibe.exe"
TIME_LIMIT = 20 * 60
_lock = threading.Lock()
_running: dict[str, dict] = {}
_jobs_lock = threading.Lock()

WORKERS = {
    "gemini": {"exe": str(NPM / "gemini.cmd"), "about": "Google Gemini CLI",
               "auth": [Path.home() / ".gemini" / "oauth_creds.json"], "auth_env": "GEMINI_API_KEY",
               "login": "gemini   (choose 'Login with Google')"},
    "qwen": {"exe": str(NPM / "qwen.cmd"), "about": "Alibaba Qwen Code",
             "auth": [Path.home() / ".qwen" / "oauth_creds.json"], "auth_env": None,
             "login": "qwen   (choose Qwen OAuth and sign in in the browser)"},
    "codex": {"exe": str(NPM / "codex.cmd"), "about": "OpenAI Codex (GPT)",
              "auth": [Path.home() / ".codex" / "auth.json"], "auth_env": "OPENAI_API_KEY",
              "login": "codex login   (sign in with your ChatGPT account)"},
    "vibe": {"exe": str(VIBE), "about": "Mistral Vibe",
             "auth": [Path.home() / ".vibe" / ".env", Path.home() / ".vibe" / "auth_mechanism.json"], "auth_env": "MISTRAL_API_KEY",
             "login": f"\"{VIBE}\" --setup   (paste a free Mistral API key from console.mistral.ai)"},
}


# Small jobs get the fast model, big jobs the stronger one.
MODELS = {
    "gemini": {"small": "gemini-3.5-flash-lite", "big": "gemini-3.5-flash"},
    "codex": {"small": "low", "big": "high"},          # reasoning effort of Codex's default GPT model
}
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "summary": {"type": "string"},
        "files_changed": {"type": "array", "items": {"type": "string"}},
        "tests": {"type": "string"},
        "notes": {"type": "string"},
    },
    "required": ["ok", "summary", "files_changed", "tests", "notes"],
    "additionalProperties": False,
}
SCREENSHOT = "crew-look.png"   # not git-ignored, so the CLI is allowed to read it (deleted before commit)

# ---------- pure helpers (tested) ----------

def build_command(worker: str, prompt: str) -> list[str]:
    exe = WORKERS[worker]["exe"]
    if worker == "gemini":
        model = os.environ.get("VOICEDIVE_CREW_GEMINI_MODEL", "gemini-3.5-flash-lite")  # fast, free-tier friendly
        return [exe, "-m", model, "-p", prompt, "--approval-mode", "yolo", "-o", "text"]
    if worker == "qwen":
        return [exe, prompt, "--yolo"]
    if worker == "vibe":
        return [exe, "-p", prompt, "--auto-approve", "--max-price", "0", "--time-limit", str(TIME_LIMIT)]
    raise KeyError(worker)


GO = "Do the task given above, now."


def launch(worker: str, prompt: str, cwd: Path, size: str = "small",
           image: Path | None = None) -> tuple[list[str], str | None]:
    """Windows .cmd launchers cut arguments at the first newline, so the full task goes in on stdin
    (Gemini, Qwen, Codex) or in a file (Vibe)."""
    size = "big" if str(size).lower() in ("big", "large", "hard", "complex") else "small"
    if worker == "gemini":
        exe = WORKERS[worker]["exe"]
        return [exe, "-m", MODELS["gemini"][size], "-p", GO, "--approval-mode", "yolo", "-o", "text"], prompt
    if worker == "codex":
        schema = cwd / ".crew_schema.json"
        schema.write_text(json.dumps(RESULT_SCHEMA), encoding="utf-8")
        cmd = [WORKERS[worker]["exe"], "exec", "--skip-git-repo-check", "--ignore-user-config",
               "-s", "workspace-write", "-c", f"model_reasoning_effort={MODELS['codex'][size]}",
               "--output-schema", str(schema), "-o", str(cwd / ".crew_result.json")]
        if image is not None:
            cmd += ["-i", str(image)]
        return cmd + ["-"], prompt
    if worker == "qwen":
        return build_command(worker, GO), prompt
    if worker == "vibe":
        f = cwd / ".crew_task.md"
        f.write_text(prompt, encoding="utf-8")
        exe = WORKERS[worker]["exe"]
        return [exe, "--prompt-file", str(f), "--trust", "--auto-approve", "--max-price", "0",
                "--time-limit", str(TIME_LIMIT)], None
    raise KeyError(worker)


def trim(text: str, limit: int = 4000) -> str:
    return text if len(text) <= limit else text[:1500] + "\n…\n" + text[-(limit - 1500):]


def jobs_file() -> Path:
    return CREW_DIR / "jobs.json"


def model_label(worker: str, size: str) -> str:
    if worker == "gemini":
        return MODELS["gemini"].get(size, MODELS["gemini"]["small"])
    if worker == "codex":
        return f"GPT · {MODELS['codex'].get(size, 'low')} effort"
    return WORKERS.get(worker, {}).get("about", worker)


def record(worker: str, new: bool = False, **fields) -> None:
    """Keep each worker's latest job (task, model, branch, timing, result) for the crew widget."""
    with _jobs_lock:
        try:
            jobs = json.loads(jobs_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            jobs = {}
        job = {} if new else jobs.get(worker, {})
        job.update(fields)
        jobs[worker] = job
        CREW_DIR.mkdir(parents=True, exist_ok=True)
        jobs_file().write_text(json.dumps(jobs, indent=1), encoding="utf-8")


def read_jobs() -> dict:
    try:
        return json.loads(jobs_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def log_chat(worker: str, who: str, text: str) -> None:
    CREW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body = text.strip()
    with _lock:
        for name, line in (("master.md", f"\n### {stamp} [{worker}] **{who}:** {body}\n"),
                           (f"{worker}.md", f"\n### {stamp} **{who}:** {body}\n")):
            f = CREW_DIR / name
            new = not f.exists()
            with f.open("a", encoding="utf-8") as fh:
                if new:
                    fh.write(f"# VoiceDive crew — {'all workers' if name == 'master.md' else worker}\n")
                fh.write(line)


def task_prompt(worker: str, task: str, branch: str, image: Path | None = None,
                part: tuple[int, int, str] | None = None) -> str:
    ctx = ""
    if part:
        i, n, whole = part
        ctx = (f"This is part {i} of {n} of a bigger job split between crew members. The whole job: "
               f"{whole}\nDo ONLY your part; others are doing the rest in parallel.\n\n")
    shot = (f"\nA screenshot of how it looks right now is attached as @{SCREENSHOT} (look at it before "
            "changing anything visual).\n" if image is not None else "")
    return (f"DO THIS TASK NOW (you are {worker} in VoiceDive's crew, working on branch {branch}; "
            f"the rules are in MASTER_PROMPT.md, which you already have):\n\n{ctx}{task}\n{shot}\n"
            "Edit the files yourself. When done, run `..\\voicedive\\.venv\\Scripts\\python -m pytest -q` "
            "from this folder and fix any failures. Don't commit; VoiceDive commits your branch and Claude "
            "reviews it.\nEnd your reply with ONLY this JSON (required format):\n```json\n"
            '{"ok": true|false, "summary": "...", "files_changed": ["..."], "tests": "e.g. 115 passed", '
            '"notes": "anything VoiceDive or the Boss should know"}\n```\n— I am VoiceDive')


def parse_result(text: str) -> dict:
    """The worker's required-format JSON (last ```json block, or last {...} object)."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S) or re.findall(r"(\{[^{}]*\"summary\"[^{}]*\})", text, re.S)
    for b in reversed(blocks):
        try:
            d = json.loads(b)
            if isinstance(d, dict):
                return d
        except ValueError:
            continue
    return {}


# ---------- status ----------

# Workers that are installed and signed in but can't run for free right now.
DISABLED = {"vibe": "Mistral's current plan doesn't include any Vibe model (every model says 'plan upgrade')"}


def available(worker: str) -> tuple[bool, str]:
    w = WORKERS[worker]
    if worker in DISABLED:
        return False, DISABLED[worker]
    if not Path(w["exe"]).exists():
        return False, "not installed"
    if any(p.exists() for p in w["auth"]) or (w["auth_env"] and _env(w["auth_env"])):
        return True, "ready"
    return False, f"needs sign-in: {w['login']}"


def _env(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def status() -> dict:
    workers = {}
    for name in WORKERS:
        ok, why = available(name)
        workers[name] = {"ready": ok, "state": _running.get(name, {}).get("task", why if not ok else "idle")}
    return {"ok": True, "summary": ", ".join(f"{n}: {'busy' if n in _running else v['state']}"
                                             for n, v in workers.items()), "workers": workers}


# ---------- running tasks ----------

def _git(*args: str, cwd: Path = PROJECT) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)


def _prepare(worker: str) -> tuple[Path, str]:
    tid = uuid.uuid4().hex[:4]
    branch = f"crew/{worker}-{tid}"
    path = WORKTREES / f"{worker}-{tid}"
    WORKTREES.mkdir(parents=True, exist_ok=True)
    r = _git("worktree", "add", "-b", branch, str(path), "HEAD")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return path, branch


def capture(kind: str, dest: Path) -> Path | None:
    """Screenshot for UI jobs: 'widget' (Ultron's floating widget) or 'screen' (whole screen)."""
    try:
        import mss
        from PIL import Image
        with mss.mss() as s:
            mon = s.monitors[1]
            box = ({"left": mon["left"] + (mon["width"] - 440) // 2, "top": mon["top"], "width": 440, "height": 176}
                   if kind == "widget" else mon)
            g = s.grab(box)
        Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX").save(dest)
        return dest
    except Exception:  # noqa: BLE001
        return None


def live_log(worker: str) -> Path:
    return CREW_DIR / f"live-{worker}.log"


def _stream(worker: str, cmd: list[str], cwd: Path, stdin: str | None, env: dict, task: str) -> tuple[str, int]:
    """Run a worker and copy everything it prints into crew/live-<worker>.log as it happens,
    so the Boss can watch it work."""
    CREW_DIR.mkdir(parents=True, exist_ok=True)
    lf = live_log(worker)
    with lf.open("w", encoding="utf-8") as fh:
        fh.write(f"=== {worker} started {dt.datetime.now():%H:%M:%S} ===\nTask: {task}\n\n")
    p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", env=env,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    if stdin:
        try:
            p.stdin.write(stdin)
        except OSError:
            pass
    p.stdin.close()
    lines, start = [], dt.datetime.now()
    for line in p.stdout:
        lines.append(line)
        with lf.open("a", encoding="utf-8") as fh:
            fh.write(line)
        if (dt.datetime.now() - start).total_seconds() > TIME_LIMIT:
            p.kill()
            lines.append("\nTimed out.\n")
            break
    code = p.wait()
    with lf.open("a", encoding="utf-8") as fh:
        fh.write(f"\n=== {worker} finished {dt.datetime.now():%H:%M:%S} (exit {code}) ===\n")
    return "".join(lines), code


def _run(worker: str, task: str, on_done, size: str = "small", screenshot: str | None = None,
         part: tuple[int, int, str] | None = None) -> None:
    now = lambda: dt.datetime.now().isoformat(timespec="seconds")  # noqa: E731
    record(worker, new=True, task=task, size=size, model=model_label(worker, size), started=now(),
           status="working", part=f"{part[0]}/{part[1]}" if part else None)
    try:
        path, branch = _prepare(worker)
    except Exception as e:  # noqa: BLE001
        record(worker, status="failed", finished=now(), summary=f"couldn't make a workspace ({e})")
        _running.pop(worker, None)
        on_done(worker, {"ok": False, "summary": f"{worker}: couldn't make a workspace ({e})"})
        return
    if screenshot and Path(screenshot).is_file():          # a ready-made image (e.g. rendered orb states)
        import shutil as _sh
        _sh.copyfile(screenshot, path / SCREENSHOT)
        image = path / SCREENSHOT
    else:
        image = capture(screenshot, path / SCREENSHOT) if screenshot else None
    record(worker, branch=branch, screenshot=bool(image))
    prompt = task_prompt(worker, task, branch, image=image, part=part)
    log_chat(worker, "VoiceDive", f"{task}\n\n(branch `{branch}`, {size} job"
             + (", screenshot attached" if image else "") + (f", part {part[0]}/{part[1]}" if part else "") + ")")
    env = dict(os.environ)
    for k in ("GEMINI_API_KEY", "MISTRAL_API_KEY"):
        if not env.get(k) and _env(k):
            env[k] = _env(k)
    env.pop("GITHUB_TOKEN", None)                # crew members never push, so they never get the token
    env["GEMINI_CLI_TRUST_WORKSPACE"] = "true"   # trust only these crew worktrees
    env["QWEN_CODE_TRUST_WORKSPACE"] = "true"
    try:
        cmd, stdin = launch(worker, prompt, path, size=size, image=image)
        out, code = _stream(worker, cmd, path, stdin, env, task)
        if code != 0 and "quota" in out.lower() and size == "big":
            # the stronger model's free daily quota is used up: try once more with the fast model
            log_chat(worker, "VoiceDive", "Big model is out of daily quota — retrying with the fast model.")
            record(worker, model=model_label(worker, "small"), note="Big model out of quota, retried with the fast one")
            cmd, stdin = launch(worker, prompt, path, size="small", image=image)
            out, code = _stream(worker, cmd, path, stdin, env, task)
    except subprocess.TimeoutExpired:
        out, code = "Timed out.", -1
    result = {}
    rfile = path / ".crew_result.json"
    if rfile.exists():
        try:
            result = json.loads(rfile.read_text(encoding="utf-8"))
        except ValueError:
            result = {}
    result = result or parse_result(out)
    log_chat(worker, worker, trim(out) or "(no output)")
    for junk in (".crew_task.md", ".crew_schema.json", ".crew_result.json", SCREENSHOT):
        (path / junk).unlink(missing_ok=True)
    changed = _git("status", "--porcelain", cwd=path).stdout.strip()
    tests = "no changes"
    if changed:
        t = subprocess.run([str(PROJECT / ".venv" / "Scripts" / "python.exe"), "-m", "pytest", "-q"], cwd=path,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        tests = (t.stdout.strip().splitlines() or ["?"])[-1]
        _git("add", "-A", cwd=path)
        _git("-c", "user.name=VoiceDive crew", "-c", "user.email=voicedive@localhost", "commit", "-q", "-m",
             f"[{worker}] {task[:60]}\n\nTests: {tests}", cwd=path)
    else:
        _git("worktree", "remove", "--force", str(path))
        _git("branch", "-D", branch)
    summary = f"{worker} finished ({'ok' if code == 0 else f'exit {code}'}); " + (
        f"changes on {branch}, tests: {tests}" if changed else "no file changes")
    if result.get("summary"):
        summary += f" — {result['summary'][:200]}"
    log_chat(worker, "VoiceDive", summary)
    record(worker, status="done" if code == 0 else "failed", finished=now(), exit=code,
           summary=(result.get("summary") or summary)[:600], notes=str(result.get("notes") or "")[:400],
           files=[ln[3:] for ln in changed.splitlines()][:30], tests=tests, branch=branch if changed else None)
    _running.pop(worker, None)
    on_done(worker, {"ok": code == 0, "summary": summary, "branch": branch if changed else None,
                     "result": result, "output": trim(out, 1200)})


def assign(worker: str, task: str, on_done, size: str = "small", screenshot: str | None = None,
           part: tuple[int, int, str] | None = None) -> dict:
    worker = worker.lower().strip()
    if worker not in WORKERS:
        return {"ok": False, "summary": f"No crew member called {worker}. Crew: {', '.join(WORKERS)}"}
    ok, why = available(worker)
    if not ok:
        return {"ok": False, "summary": f"{worker} {why}"}
    if worker in _running:
        return {"ok": False, "summary": f"{worker} is still busy with: {_running[worker]['task'][:60]}"}
    _running[worker] = {"task": task}
    threading.Thread(target=_run, args=(worker, task, on_done, size, screenshot, part), daemon=True).start()
    return {"ok": True, "summary": f"{worker} is on it ({size} job{', with screenshot' if screenshot else ''})"}


def assign_parts(whole: str, parts: list[dict], on_done, size: str = "small",
                 screenshot: str | None = None) -> dict:
    """Split one job: e.g. [{"worker": "gemini", "task": "..."}, {"worker": "codex", "task": "..."}]."""
    n, started = len(parts), []
    for i, p in enumerate(parts, 1):
        r = assign(p.get("worker", ""), p.get("task", ""), on_done, size, screenshot, part=(i, n, whole))
        started.append(f"{p.get('worker')}: {r['summary']}")
    return {"ok": any("is on it" in x for x in started), "summary": "; ".join(started)}


def cleanup_branch(branch: str) -> None:
    path = WORKTREES / branch.split("/", 1)[1]
    if path.exists():
        _git("worktree", "remove", "--force", str(path))
    shutil.rmtree(path, ignore_errors=True)
