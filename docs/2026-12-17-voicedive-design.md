# VoiceDive — design (short)

## Why
Free, real-time, Skydive-style voice control for Windows. You talk, it acts immediately, you can interrupt.
DeskDive's own voice mode was too unreliable because it does everything by looking at the screen and clicking.

## Goals
- Always listening and talks back with low delay, so you can interrupt it mid-sentence.
- Common tasks happen through direct shortcuts in about a second, with no clicking: open an app, open a website, write a file and open it in Notepad, type text, run a command.
- Screen clicking (DeskDive) is only a fallback, for things inside apps.
- Free: uses your existing Gemini key on Google's free tier.

## Non-goals
- No Claude hand-off in v1 (can be added later as one more tool).
- No wake word in v1: it listens while the window is open. Ctrl+C or closing the window stops it.
- Windows only.

## Anti-goals
- It must not run destructive commands silently. Commands that delete, format, shut down, etc. are refused.

## Approaches considered
1. **Gemini Live + direct Windows tools (picked).** Real time and free, and accurate because there's no clicking for common tasks.
2. DeskDive as-is with a better setup: nothing to build, but it stays error-prone.
3. Wait for OpenAI Skydive on Windows: macOS-only and paid today.

## How it's built (my calls)
- One Python 3.13 program in `voicedive/`, using the `google-genai` Live API and `sounddevice` for mic and speaker.
- Model `gemini-4-live` by default (the same one DeskDive used with your key), changeable in one setting.
- Tools Gemini can call: `open_app`, `open_url`, `write_file_and_open`, `type_text`, `press_keys`, `run_command` (with a block-list), and `screen_task` (sends a goal to DeskDive for click work).
- Mic is muted while it speaks, to avoid hearing itself. A headset is still recommended.
- Started by `voicedive.bat` or one PowerShell command.

## Added after approval (user asked)
- **A good, juicy UI:** a small always-on-top window built with pywebview (HTML/CSS inside a native window). It has a glowing animated orb that pulses with your voice and its voice, a live transcript, and action cards that pop in for each thing it does (e.g. "Opened YouTube ✓"), plus mute and stop buttons.
- **A gentle voice:** Gemini's voice "Vindemiatrix" (described as gentle), falling back to "Aoede", with instructions to speak calmly and softly.

## Left to the builder
Exact system prompt wording, audio buffer sizes, and app-name aliases (chrome, notepad, gmail, youtube, ...).
