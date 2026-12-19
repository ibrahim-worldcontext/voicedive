# Architecture

```
mic -> audio.py -> speech_gate.py -> agent.py <-> Gemini Live
                        |               |  \
                   speaker.py           |   voicefx.py -> speaker
                   (who spoke?)         v
                                   policy.py -> tools.py / power.py -> Windows
                                        |
                                   overlay.py (orb, label) -> panel.py, cards.py + widgets.py
```

1. `speech_gate.py` learns the room's noise level and only passes speech on, so silence costs no tokens.
2. `agent.py` streams it to Gemini Live. At the same time `speaker.py` compares the voice with the saved voiceprints.
3. Gemini answers with voice, tool calls, or both. Every tool call goes through `policy.py`, which decides by role **in code**, not by prompt.
4. Results go back to Gemini and to the orb through one event queue (`ui.emit`).

## Files

| File | Job |
|---|---|
| `app.py` | starts everything; one instance at a time |
| `settings.py` | loads `.env` |
| `agent.py` | the Live session, persona, voice checks, background loops |
| `audio.py`, `speech_gate.py`, `voicefx.py`, `winmic.py` | sound in and out, speech detection, robot effect, muted-mic check |
| `speaker.py`, `policy.py` | voiceprints; who may do what |
| `tools.py`, `power.py`, `screen.py` | everything it can do on the PC; critical actions; screenshots |
| `memory.py`, `usage.py` | your standing rules; token counts |
| `overlay.py`, `opal.py`, `gpuorb.py` | the orb window; the Opal loops; the shader orb used as a fallback |
| `panel.py`, `widgets.py`, `cards.py` | the detail panel; widget data and layout; widget windows |
| `learn.py`, `improve.py`, `uinight.py` | reading and GitHub actions; the upgrade loop; the overnight UI shift |
| `crew.py`, `MASTER_PROMPT.md` | coding agents and their standing instructions |
| `brain.py` | private GitHub backup, with keys blanked out |
| `bridge.py`, `voicedive_mcp.py` | message link with Claude Code |
| `wake.ps1`, `watch-night.ps1` | "Hey Ultron" listener; live view of the night shift |
| `assets/opal/` | the orb's transparent video loops, one per state |
| `deskdive_client.py`, `ui/` | left over from the first version, not used |

The two dated documents under `docs/` are the original design and plan, kept for history.

## Adding things

- **A tool:** write a function in `tools.py` that returns `_result(ok, summary)`, add a `_decl(...)` and an entry in the function table. Put it in `policy.py` if it needs more than normal permission.
- **A widget:** write a function in `widgets.py` that returns a card made of the existing blocks, and add it to `PROVIDERS` and `KINDS`.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python app.py --test --prompt "What time is it?"
```

`--test` starts the app with the microphone ignored.
