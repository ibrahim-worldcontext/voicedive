"""Loads your settings from the .env file next to this code (copy .env.example to .env to start).

Real environment variables win over .env, and empty lines in .env are ignored, so a key saved in your
Windows user settings keeps working. .env is git-ignored: never commit it.
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_env(path: Path = ENV_FILE) -> dict[str, str]:
    """Put KEY=VALUE lines into os.environ (without overwriting). Returns what it read."""
    found: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return found
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (x.strip() for x in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and value:
            found[key] = value
            os.environ.setdefault(key, value)
    return found


def owner() -> str:
    """The Boss's first name, if set (VOICEDIVE_OWNER)."""
    return os.environ.get("VOICEDIVE_OWNER", "").strip()


def claude_session() -> str:
    """Title of the Claude app session that may receive upgrade prompts. Empty = hand-offs are off."""
    return os.environ.get("VOICEDIVE_CLAUDE_SESSION", "").strip()


load_env()
