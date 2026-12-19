# Setup

## 1. Install

1. Install **Python 3.13** from [python.org](https://www.python.org/downloads/). Keep the `py` launcher ticked.
2. Optional: `winget install Gyan.FFmpeg` for the Opal orb.
3. In PowerShell:

```powershell
git clone https://github.com/ibrahim-worldcontext/voicedive.git voicedive
cd voicedive
powershell -ExecutionPolicy Bypass -File setup.ps1 -Desktop
```

`setup.ps1` creates `.venv`, installs `requirements.txt`, downloads the voice model (26.5 MB) and the Inter font (0.9 MB) with checksum checks, and creates `.env` from `.env.example`. You can run it again at any time.

| Option | What it adds |
|---|---|
| `-Desktop` | a VoiceDive shortcut on your desktop |
| `-Wake` | the "Hey Ultron" listener, started when you sign in |
| `-SkipDownloads` | nothing is downloaded: no voice lock, and Windows' own font |

## 2. Add your key

Create a free key at [AI Studio](https://aistudio.google.com) (**Get API key**), then put it in `.env`:

```
GEMINI_API_KEY=your-key-here
```

`.env` is git-ignored. Never commit it or paste keys into an issue or a chat.

## 3. Start it

Use the desktop shortcut or `voicedive.bat`. The orb appears at the top of the screen. Only one copy runs at a time.

Then say **"Ultron, learn my voice"** and talk for about 30 seconds, somewhere quiet.

## Settings (`.env`)

Windows environment variables win over `.env`. Restart VoiceDive after a change.

| Setting | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | required | your Gemini key |
| `GITHUB_TOKEN` | empty | turns on GitHub actions and the private backup |
| `VOICEDIVE_OWNER` | empty | your first name, so it knows who the Boss is |
| `VOICEDIVE_CLAUDE_SESSION` | empty (off) | title of the Claude desktop session that may receive upgrade prompts |
| `VOICEDIVE_VOICE` | `Algieba` | Gemini voice |
| `VOICEDIVE_ROBOT` | `0.45` | robot effect, 0 to 1 |
| `VOICEDIVE_MODEL` | `gemini-4-live` | Live model |
| `VOICEDIVE_OPAL` | `1` | `0` uses the shader orb instead of Opal |
| `VOICEDIVE_GPU` | `1` | `0` draws the fallback orb without the GPU |
| `VOICEDIVE_LENS` | `1` | `0` turns off the glass effect and makes the orb and widgets visible in screenshots |
| `VOICEDIVE_CREW_GEMINI_MODEL` | empty | forces one model for every Gemini CLI job |
| `VOICEDIVE_VOICES` | `Documents\VoiceDive\voices` | where voiceprints are kept |

## Optional extras

### "Hey Ultron"

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1 -Wake
```

It uses Windows' offline US English speech recognizer and only listens while VoiceDive is closed. Remove **Hey Ultron** from your Startup folder (`shell:startup`) to turn it off.

### GitHub

Create a separate GitHub account for the assistant if you can, then a **classic token** with the `repo` and `user:follow` scopes, and put it in `GITHUB_TOKEN`. VoiceDive then creates four **private** repos on that account (`voicedive-core`, `voicedive-memory`, `voicedive-conversations`, `voicedive-crew`) and syncs them every 10 minutes. Leave the setting empty to keep everything on your PC.

### The coding crew

The crew needs VoiceDive to be a git clone, and Node.js:

```powershell
npm install -g --prefix "$env:USERPROFILE\.voicedive-crew\npm" @google/gemini-cli @openai/codex
```

- **Gemini CLI** uses your `GEMINI_API_KEY`, and shares its free quota.
- **Codex** needs one sign-in: run `& "$env:USERPROFILE\.voicedive-crew\npm\codex.cmd" login`. On Windows its safe mode can only read, so it can't edit files.
- **Qwen Code** and **Mistral Vibe** are wired in, but need a paid plan or key. Vibe is switched off in `crew.py`.

### Let Claude Code talk to it

```powershell
claude mcp add --scope user voicedive -- "$PWD\.venv\Scripts\python.exe" "$PWD\voicedive_mcp.py"
```

## Troubleshooting

| Problem | Fix |
|---|---|
| "No GEMINI_API_KEY found" | Check `.env` is in the `voicedive` folder and the key has no quotes or spaces, then restart. |
| It listens but never answers | If the label says "Mic muted in Windows", click it. |
| It doesn't recognise you | Say "learn my voice" again in the room you normally use; each time adds a sample. |
| It reacts to other people | Teach it your voice, and use a headset. |
| You see a simpler orb | Install FFmpeg and restart. The first start needs a few seconds to prepare the animations. |
| The orb isn't in screenshots | Set `VOICEDIVE_LENS=0`. |
| Anything else | Look in `Documents\VoiceDive\logs\voicedive.log`. |

## Remove it

Delete the `voicedive` folder, `Documents\VoiceDive` (conversations, voiceprints, logs), `%USERPROFILE%\.voicedive-crew`, and the two shortcuts.
