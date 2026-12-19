# VoiceDive Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A free, real-time, interruptible voice assistant for Windows that controls the PC through direct shortcuts, with a glowing pywebview UI and a gentle voice.

**Architecture:** `app.py` opens a pywebview window and runs `agent.py` on a background asyncio thread. The agent streams mic PCM (16 kHz) and screen JPEG frames to Gemini Live, plays its 24 kHz audio reply, and dispatches function calls to `tools.py`. Click work goes to DeskDive over MCP stdio (`deskdive_client.py`). UI events (levels, transcript, action cards, state) are pushed to JS via `window.evaluate_js`.

**Tech Stack:** Python 3.13, google-genai (Live API), sounddevice + numpy, mss + Pillow, pywebview, pytest.

**Spec:** `docs/2026-12-17-voicedive-design.md`

## Global Constraints
- Windows only. Python 3.13 (`py -3.13`), venv at `voicedive/.venv`.
- Model default `gemini-4-live`; key from env `GEMINI_API_KEY` (User scope). Never print or log the key.
- Voice `Vindemiatrix`, fallback `Aoede`. System prompt: calm, soft, brief replies.
- Destructive commands are refused (block-list in `tools.BLOCKED_PATTERNS`).
- Mic is muted while the assistant speaks (echo guard).

## Review Focus
1. Mic device changes or disappears mid-session → agent reopens the stream and shows "Mic reconnected" instead of dying (the DeskDive failure the user hit).
2. User speaks while it talks → playback buffer is flushed on `interrupted`.
3. Unknown app name ("open spotify" when not installed) → falls back to Windows Start search, and reports failure honestly rather than claiming success.
4. Live session drops (network, free-tier limit) → UI shows the error and auto-reconnects after 3 s.
5. `run_command` with `rm -r`, `Remove-Item`, `format`, `shutdown`, `del /s` etc. → refused (tested).

---

### Task 1: Project setup
**Files:** Create `requirements.txt`, `.venv`, `tests/`.
- [ ] Create venv with `py -3.13 -m venv .venv`, install `google-genai sounddevice numpy mss pillow pywebview pytest`.
- [ ] Verify: `.venv\Scripts\python -c "import google.genai, sounddevice, mss, webview"` exits 0.

### Task 2: Tools (`tools.py`)
**Interfaces — Produces:**
- `APP_ALIASES: dict[str, str]`, `SITE_ALIASES: dict[str, str]`
- `resolve_url(name: str) -> str` — alias, bare domain → `https://…`, else Google search URL.
- `is_blocked(command: str) -> bool`
- `open_app(name: str) -> dict`, `open_url(target: str) -> dict`, `write_file_and_open(filename: str, content: str) -> dict` (writes into `~/Documents/VoiceDive/`, opens in Notepad), `type_text(text: str) -> dict`, `press_keys(keys: str) -> dict`, `run_command(command: str) -> dict` (PowerShell, 20 s timeout, output truncated to 2000 chars).
- `DECLARATIONS: list[dict]` — Gemini function declarations; `async dispatch(name: str, args: dict) -> dict`.
- Every result dict has `ok: bool` and `summary: str` (shown on the UI card).

Tests (`tests/test_tools.py`):
- `resolve_url("youtube") == "https://www.youtube.com"`, `resolve_url("gmail") == "https://mail.google.com"`, `resolve_url("example.com") == "https://example.com"`, `resolve_url("cute cats")` starts with `https://www.google.com/search?q=`.
- `is_blocked` true for `Remove-Item x -Recurse`, `rm -rf /`, `format C:`, `shutdown /s`, `del /s *`, `Stop-Computer`; false for `Get-Date`, `ipconfig`.
- `write_file_and_open` with `open_after=False` writes exact content under a tmp base dir and rejects `..\\` path escape.
- `run_command("Remove-Item foo")` returns `ok False` without running.

### Task 3: DeskDive bridge, audio, screen
**Interfaces — Produces:**
- `deskdive_client.DeskDive` with `async start()`, `async call(tool: str, args: dict) -> dict`, `async click(query: str|None, x: float|None, y: float|None) -> dict`, `async close()`.
- `audio.Mic(on_chunk: Callable[[bytes], None], on_level)`; auto-restarts on stream error. `audio.Speaker` with `play(pcm: bytes)`, `flush()`, `is_playing: bool`, `on_level`.
- `screen.grab_jpeg(max_side: int = 1024) -> bytes`.
- Tools `click_on(text)`, `click_at(x, y)` added to `tools.DECLARATIONS`, routed to DeskDive.
- [ ] Verify DeskDive bridge by listing tools (6 tools).

### Task 4: Agent (`agent.py`)
- `Agent(ui: UIBridge)` with `run()` (thread target), `stop()`, `set_muted(bool)`, `set_vision(bool)`.
- Connects with `LiveConnectConfig(response_modalities=["AUDIO"], speech_config voice, system_instruction, tools, input/output transcription)`.
- Tasks: mic → `send_realtime_input(audio=…)`; screen frame every 2 s when vision on; receive loop handling audio, transcripts, `interrupted`, `tool_call` → `send_tool_response`.
- Reconnect after 3 s on error; voice fallback on invalid-voice error.

### Task 5: UI + launcher
- `ui/index.html|style.css|app.js`: dark glass window 420×640, animated orb (canvas) reacting to `user`/`ai` levels and state colours, transcript bubbles, action cards that pop in, mute/eye/stop buttons.
- `app.py` exposes `Api` (`toggle_mute`, `toggle_vision`, `quit`) to JS; `voicedive.bat` launches with `.venv\Scripts\pythonw.exe app.py`.
- [ ] Verify: window opens, orb animates, state goes "Listening" with real key.
