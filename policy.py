"""Who may make Ultron do what.

Roles (from the voiceprint of the sentence that asked):
  author    the Boss — everything, including critical actions (after a spoken confirmation)
  coauthor  someone the Boss allowed — normal actions, never critical ones
  guest     unknown voice — can chat, no actions
  ignored   someone the Boss said to ignore — no actions (and Ultron should stay silent)
  unknown   couldn't tell (too short / no voiceprint) — treated like guest once the lock is on
"""
from __future__ import annotations

# Changes the PC in ways that are hard to undo: the Boss's voice + a spoken "yes" only.
CRITICAL = {"uninstall_app", "free_space", "power", "confirm_action"}
# Managing who's allowed: the Boss only.
ADMIN = {"learn_voice", "set_voice_role", "that_was_me"}
# Pure information, harmless for anyone (still logged).
OPEN = {"list_voices"}


def decide(role: str, tool: str, has_author: bool) -> tuple[bool, str]:
    if tool in OPEN:
        return True, ""
    if not has_author:
        if tool in CRITICAL:
            return False, ("Critical actions are locked until the Boss teaches me his voice "
                           "(say: learn my voice).")
        if tool in ADMIN and tool != "learn_voice":
            return False, "First the Boss has to teach me his voice."
        return True, ""            # voice lock not set up yet: normal behaviour
    if role == "author":
        return True, ""
    if role == "likely_author":                # probably the Boss, but noise kept the match from being sure
        if tool in CRITICAL or tool in ADMIN:
            return False, ("Ask the Boss to say it again clearly — for this I must be sure it's his voice.")
        return True, ""
    if tool in CRITICAL or tool in ADMIN:
        return False, "Only the Boss's own voice can do that."
    if role == "coauthor":
        return True, ""
    if role == "ignored":
        return False, "This person is on the ignore list. Say nothing to them."
    return False, ("That request didn't come from the Boss's voice. Tell them politely to ask the Boss "
                   "for permission; do not do it.")
