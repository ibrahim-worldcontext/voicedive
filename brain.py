"""VoiceDive's brain, mirrored to its own PRIVATE GitHub repos.

  voicedive-core           its persona, capabilities and the instructions it writes for itself
  voicedive-memory         the Boss's standing instructions, learning notes, upgrade history
  voicedive-conversations  every conversation, one Markdown file per day

Local files are the source of truth; they are pushed to GitHub (contents API) when they change.
Secrets (API keys, tokens) are redacted before anything leaves the PC.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import logging
import re
import threading
import urllib.parse
from pathlib import Path

import learn

log = logging.getLogger("voicedive")
HOME = Path.home() / "Documents" / "VoiceDive"
CONV_DIR = HOME / "conversations"
CORE_FILE = HOME / "core" / "instructions.md"
REPOS = {
    "voicedive-core": "VoiceDive's core persona, capabilities and self-written instructions (private).",
    "voicedive-memory": "VoiceDive's memories, learning notes and upgrade history (private).",
    "voicedive-conversations": "VoiceDive's conversation history (private).",
    "voicedive-crew": "VoiceDive's crew chats: master log of every AI CLI + one chat per CLI (private).",
}
_SECRET = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|github_pat_[0-9A-Za-z_]{10,}|ghp_[0-9A-Za-z]{20,}|"
                     r"gho_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z\-_]{20,})")
_lock = threading.Lock()


# ---------- local brain (tested) ----------

def redact(text: str) -> str:
    return _SECRET.sub("[REDACTED]", text)


def log_turn(who: str, text: str) -> None:
    text = " ".join(text.split())
    if not text:
        return
    CONV_DIR.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now()
    f = CONV_DIR / f"{now:%Y-%m-%d}.md"
    with _lock, f.open("a", encoding="utf-8") as fh:
        if fh.tell() == 0:
            fh.write(f"# Conversations {now:%Y-%m-%d}\n\n")
        fh.write(f"- {now:%H:%M:%S} **{who}:** {text}\n")


def add_core_instruction(text: str) -> dict:
    text = " ".join(text.split())
    if not text:
        return {"ok": False, "summary": "Nothing to add"}
    CORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with CORE_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"- {text}\n")
    return {"ok": True, "summary": "Updated my core instructions",
            "note": "Applies from now on and is loaded every time VoiceDive starts."}


def core_block() -> str:
    try:
        body = CORE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return f"\nInstructions you wrote for yourself (follow them):\n{body}\n" if body else ""


def changed(files: dict[str, Path], seen: dict) -> list[str]:
    out = []
    for name, p in files.items():
        try:
            h = hashlib.sha1(p.read_bytes()).hexdigest()
        except OSError:
            continue
        if seen.get(name) != h:
            seen[name] = h
            out.append(name)
    return out


# ---------- GitHub mirror ----------

def ensure_repo(owner: str, name: str, token: str) -> bool:
    code, _ = learn._req(f"https://api.github.com/repos/{owner}/{name}", token=token)
    if code == 200:
        return True
    code, body = learn._req("https://api.github.com/user/repos", method="POST", token=token,
                            data={"name": name, "private": True, "auto_init": True, "description": REPOS.get(name, "")})
    if code >= 300:
        log.warning("could not create repo %s: %s %s", name, code, body[:150])
    return code < 300


def put_file(owner: str, repo: str, path: str, content: str, token: str, message: str = "") -> bool:
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}"
    code, body = learn._req(url, token=token)
    payload = {"message": message or f"Update {path}",
               "content": base64.b64encode(content.encode("utf-8")).decode()}
    if code == 200:
        payload["sha"] = json.loads(body)["sha"]
    code, body = learn._req(url, method="PUT", token=token, data=payload)
    if code in (409, 422):   # file changed or its lookup failed: fetch the current version and retry once
        c2, b2 = learn._req(url, token=token)
        if c2 == 200:
            payload["sha"] = json.loads(b2)["sha"]
            code, body = learn._req(url, method="PUT", token=token, data=payload)
    if code >= 300:
        log.warning("push %s/%s failed: %s %s", repo, path, code, body[:150])
    return code < 300


def _owner(token: str) -> str | None:
    code, body = learn._req("https://api.github.com/user", token=token)
    return json.loads(body).get("login") if code == 200 else None


class Mirror:
    """Pushes changed brain files to the private repos."""

    def __init__(self, persona: str, capabilities: str):
        self.persona, self.capabilities = persona, capabilities
        self.seen: dict = {}
        self.ready = False
        self.owner: str | None = None

    def _layout(self) -> dict[str, dict[str, Path]]:
        convs = {f"{p.name}": p for p in sorted(CONV_DIR.glob("*.md"))} if CONV_DIR.exists() else {}
        return {
            "voicedive-core": {"instructions.md": CORE_FILE},
            "voicedive-memory": {"memory.json": HOME / "memory.json", "learning.md": HOME / "learning.md",
                                 "improvements.json": HOME / "improvements.json",
                                 "github-actions.json": HOME / "github-actions.json"},
            "voicedive-conversations": convs,
            "voicedive-crew": {**({p.name: p for p in sorted((HOME / "crew").glob("*.md"))}
                                 if (HOME / "crew").exists() else {}),
                               "MASTER_PROMPT.md": Path(__file__).resolve().parent / "MASTER_PROMPT.md"},
        }

    def sync(self) -> dict:
        token = learn.github_token()
        if not token:
            return {"ok": False, "summary": "No GitHub token"}
        if not self.ready:
            self.owner = _owner(token)
            if not self.owner:
                return {"ok": False, "summary": "GitHub token rejected"}
            self.ready = all(ensure_repo(self.owner, r, token) for r in REPOS)
            if not self.ready:
                return {"ok": False, "summary": "Couldn't create my GitHub repos"}
            put_file(self.owner, "voicedive-core", "persona.md", redact(self.persona), token, "Persona snapshot")
            put_file(self.owner, "voicedive-core", "capabilities.md", redact(self.capabilities), token,
                     "Capabilities snapshot")
        pushed = 0
        for repo, files in self._layout().items():
            for name in changed({f"{repo}/{n}": p for n, p in files.items()}, self.seen):
                path = name.split("/", 1)[1]
                if put_file(self.owner, repo, path, redact(files[path].read_text(encoding="utf-8")), token):
                    pushed += 1
        return {"ok": True, "summary": f"Synced {pushed} file{'s' if pushed != 1 else ''} to GitHub",
                "repos": [f"https://github.com/{self.owner}/{r}" for r in REPOS]}
