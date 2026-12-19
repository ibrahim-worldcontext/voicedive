"""VoiceDive — real-time voice control for Windows. Run: .venv\\Scripts\\pythonw app.py"""
from __future__ import annotations

import ctypes
import sys
import threading

import settings  # noqa: F401  (loads .env first)
from agent import Agent
from overlay import Overlay


_MUTEX = None


def single_instance(name: str = "Local\\UltronVoiceDive") -> bool:
    """True if no other Ultron is running. Several at once each answer and fight over the mic."""
    global _MUTEX
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = ctypes.c_void_p
    h = k.CreateMutexW(None, False, name)
    if not h:
        return True
    if k.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
        k.CloseHandle(ctypes.c_void_p(h))
        return False
    _MUTEX = h
    return True


def _unmute_mic() -> None:
    import winmic
    threading.Thread(target=winmic.unmute, daemon=True).start()


def main() -> None:
    if not single_instance():
        return                           # Ultron is already open
    holder: dict = {}
    overlay = Overlay(on_mute=lambda: holder["a"].set_muted(not holder["a"].muted),
                      on_quit=lambda: holder["a"].stop(),
                      on_wake=lambda: holder["a"].end_idle(),
                      on_unmute_mic=_unmute_mic)
    agent = holder["a"] = Agent(overlay)
    if "--test" in sys.argv:   # used by Claude when testing: no mic input at all
        agent.test_mode = True
    if "--prompt" in sys.argv:
        agent.initial_prompt = sys.argv[sys.argv.index("--prompt") + 1]
        agent.trust_initial_prompt = "--wake" not in sys.argv   # anyone can say "hey Ultron"
    threading.Thread(target=agent.run, daemon=True).start()
    overlay.run()   # returns when the widget is closed
    agent.stop()


if __name__ == "__main__":
    main()
