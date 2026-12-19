# Using VoiceDive

## Things to say

| You want | Say |
|---|---|
| Apps, sites and files | "Open Notepad", "Open Gmail", "Find my budget sheet", "Open my Projects folder" |
| Play and search | "Play Thunderstruck", "Search Amazon for a desk lamp" |
| Write | "Write a to-do list in Notepad", "Open WhatsApp and message Ali that I'm late" |
| Control | "Scroll down", "Close this tab", "Click the Save button" |
| Research | "Find papers on speaker recognition", "What's on Hacker News?" |
| Memory | "Remember that…", "What do you remember?", "Forget the…" |
| Voices | "Learn my voice", "Learn Ali's voice", "Let Ali give commands", "Ignore Ali", "That was me" |
| Critical | "Uninstall Zoom", "Free up space", "Shut down" (each asks you to confirm) |
| Widgets | "Show Gemini's session", "Show yesterday's conversation", "Show usage", "Close the widgets" |
| Crew | "Have Gemini fix the label spacing, small job", "Split this: part 1 to Gemini, part 2 to Codex" |
| Rest | "Go idle" (silent, studies on its own), "I'm back", "Close yourself" |

## The orb

- **Click it** to mute, or to wake it from idle. **Drag it** to move it.
- **Click the label** for the detail panel. Section titles with a › open a widget.
- **✕** closes VoiceDive.

## Roles

| Role | Can do |
|---|---|
| Boss | everything, including critical actions and managing voices |
| Co-author | normal actions |
| Guest (anyone else) | chat only |
| Ignored | nothing |

For 20 seconds after a clear match, a muffled sentence that still sounds like the Boss counts as "probably the Boss": normal actions work, critical ones don't.

## Idle mode

When you say "go idle", it stops listening and speaking. It reads Hacker News, voice-agent repos and new papers, and saves three lessons to `Documents\VoiceDive\learning.md`. Once a day it also does this by itself after you've been away for 20 minutes.

If `VOICEDIVE_CLAUDE_SESSION` is set, it can also pick one improvement and type a build prompt into that Claude session. It skips this when your Claude or Gemini usage is running high.
