# VoiceDive

A real-time voice assistant that controls your Windows PC. You talk, it acts straight away and talks back, and you can interrupt it. It lives in a small floating orb at the top of your screen and answers to **Ultron**.

![The orb in each state, and two of the widget cards](docs/images/voicedive.png)

It's built on Google's Gemini Live API, so a free Gemini key is enough to run it, within Google's free limits.

## Contents

- [What it can do](#what-it-can-do)
- [Read this before you run it](#read-this-before-you-run-it)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [What to say](#what-to-say)
- [The orb](#the-orb)
- [Widgets](#widgets)
- [Who can control it](#who-can-control-it)
- [Critical actions](#critical-actions)
- [Memory and backup](#memory-and-backup)
- [Idle mode, learning and upgrades](#idle-mode-learning-and-upgrades)
- [The coding crew](#the-coding-crew)
- [Settings](#settings)
- [How it works](#how-it-works)
- [Every tool](#every-tool)
- [Where your data is kept](#where-your-data-is-kept)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Known limits](#known-limits)
- [FAQ](#faq)
- [Credits and license](#credits)

## What it can do

- **Run your PC.** Open apps, sites, files and folders, play YouTube, search the web, scroll, press shortcuts and click buttons.
- **Write and type.** Create files with full content, or type into another app's text box and send it.
- **Know your voice.** Teach it once. Other people can chat with it, but can't make it act unless you allow them.
- **Ask before critical things.** Uninstalling, freeing space, shutting down and restarting need your voice and a spoken "yes".
- **Remember your rules.** "From now on, *shut up* means close yourself" still works after a restart.
- **Show live widgets.** Coding-agent sessions, past conversations, usage and limits, and the overnight shift.
- **Hand out coding jobs.** Gemini CLI and Codex can work at the same time, each in its own git worktree.
- **Research.** GitHub, Hacker News, arXiv and Semantic Scholar.
- **Wake on "Hey Ultron"** with an optional offline listener.

Most everyday commands go straight to Windows instead of looking at the screen and clicking. That makes them faster, more reliable and cheaper in tokens. It takes a screenshot only when a task needs one.

## Read this before you run it

VoiceDive hears your room and controls your PC:

- **Speech goes to Google** whenever someone talks near the mic and it isn't muted or idle. So does a screenshot when a task needs to see the screen.
- **Until you teach it your voice, anyone near the mic can give it normal commands.** Critical ones stay locked.
- **Conversations are saved on your PC.** If you add a GitHub token, they're also backed up to private repos on that account.
- **The crew's coding agents run without asking for each step.** They're told to stay in their own folder, but that's an instruction, not a sandbox.

See [Privacy and safety](docs/PRIVACY-AND-SAFETY.md) for the details and how to turn each part off.

## Requirements

| | |
|---|---|
| Windows | 10 or 11. It doesn't run on macOS or Linux. |
| Python | 3.13, with the `py` launcher |
| Gemini API key | free from [AI Studio](https://aistudio.google.com) |
| Microphone and speakers | a headset works best in a noisy room |
| Internet | needed while you use it. Voice matching and the wake word work offline. |
| FFmpeg (optional) | for the Opal orb: `winget install Gyan.FFmpeg`. Without it you get a simpler orb. |
| Git and Node.js (optional) | Git to clone the project, both for the coding crew |

No dedicated graphics card is needed. It was built on a laptop with a quad-core Intel i5-8350U, Intel UHD 620 graphics and 16 GB of RAM.

## Quick start

```powershell
git clone https://github.com/ibrahim-worldcontext/voicedive.git voicedive
cd voicedive
powershell -ExecutionPolicy Bypass -File setup.ps1 -Desktop
notepad .env
```

1. Put your key after `GEMINI_API_KEY=` and save.
2. Double-click **VoiceDive** on your desktop, or run `voicedive.bat`.
3. Try *"Open YouTube"*, then *"Write a to-do list in Notepad"*.
4. Somewhere quiet, say *"Ultron, learn my voice"* and talk for about 30 seconds.

`setup.ps1` makes a Python environment, installs the packages, downloads the voice model (26.5 MB) and the Inter font (0.9 MB) with checksum checks, and creates `.env`. It's safe to run again.

| Option | What it does |
|---|---|
| `-Desktop` | adds a desktop shortcut |
| `-Wake` | starts the "Hey Ultron" listener when you sign in to Windows |
| `-SkipDownloads` | skips the voice model and font, so there's no voice lock |

Keep the folder name `voicedive`, because the crew's instructions refer to it. The [setup guide](docs/SETUP.md) covers the optional extras and how to remove everything.

## What to say

You don't need exact phrases. These are examples.

| You want | Say |
|---|---|
| Apps and sites | "Open Notepad", "Open Gmail", "Switch to Chrome" |
| Files | "Find my budget sheet", "Open my Projects folder" |
| Play and search | "Play Thunderstruck", "Search Amazon for a desk lamp" |
| Write | "Write a to-do list in Notepad", "Make a web page on my desktop" |
| Message | "Open WhatsApp and message Ali that I'm late" |
| Control | "Scroll down", "Close this tab", "Pause", "Click Save" |
| Ask about the PC or screen | "What's my battery level?", "What's on my screen?" |
| Research | "Find papers on speaker recognition", "What's on Hacker News?" |
| Memory | "Remember that…", "What do you remember?", "Forget the…" |
| Voices | "Learn my voice", "Let Ali give commands", "Ignore Ali", "That was me" |
| Critical | "Uninstall Zoom", "Free up space", "Shut down", "Abort shutdown" |
| Widgets | "Show Gemini's session", "Show yesterday's conversation", "Close the widgets" |
| Crew | "Have Gemini fix the label spacing, small job" |
| Rest | "Go idle", "Close yourself" |

It replies in English, whatever language you speak to it in. Its persona is calm, dry and slightly menacing. To change it, edit `SYSTEM_PROMPT` in `agent.py`.

## The orb

| State | What it means |
|---|---|
| Listening | ready; it swells a little as you talk |
| Speaking | talking; it pulses with the voice |
| Working | running a tool; a glow also appears around the edges of the screen |
| Idle | resting or studying; it doesn't listen or speak |
| Muted | your mic is off in VoiceDive, or muted in Windows |

- **Click the orb** to mute and unmute, or to end idle mode. **Drag it** to move it.
- **The label** shows your words and each result, and hides when there's nothing to say. Click it for the detail panel.
- **✕** closes VoiceDive.
- If Windows has your mic muted, the label says so and a click unmutes it.

The orb never takes focus from the app you're using. With the glass effect on, the orb and widgets are hidden from screenshots and recordings; set `VOICEDIVE_LENS=0` to show them.

## Widgets

Widgets are floating cards. Drag one by its header, scroll it with the mouse wheel and close it with ✕. Open them by voice or from the section titles in the detail panel.

| Widget | What it shows |
|---|---|
| Crew session | the task, model, branch, duration, live output and final result for Gemini, Codex or whichever is running |
| Conversations | a list of days, then the full transcript with times |
| Usage | Gemini tokens, requests and sessions, plus Claude's limit if the Claude desktop app is open |
| Night shift | each overnight round and whether it's waiting for review |

## Who can control it

VoiceDive compares each sentence with saved voiceprints on your PC. The rules are enforced in code before any tool runs, not left to the AI.

| Role | Can do |
|---|---|
| Boss | everything, including critical actions and managing voices |
| Co-author | normal actions |
| Guest (anyone else) | chat only |
| Ignored | nothing |

- **It learns over time.** It keeps up to 12 samples per person, so different moods and accents can match. A confident match that sounds new is added by itself.
- **Muffled sentences:** for 20 seconds after a clear match, a sentence that still sounds somewhat like the Boss counts as "probably the Boss". Normal actions work, critical ones don't.
- **If it gets you wrong,** say "that was me" in your normal voice, or "learn my voice" again to add a sample.

## Critical actions

| Action | What happens |
|---|---|
| Uninstall an app | it names the app and waits for your "yes" |
| Free up space | it measures old temporary files and the Recycle Bin, then waits for your "yes". Emptying the Recycle Bin can't be undone. |
| Shut down or restart | it waits for your "yes", then gives you 60 seconds; "abort shutdown" cancels it |
| Sleep or lock | needs the Boss's voice, with no extra "yes" |

A "yes" only counts within 60 seconds, and only in the Boss's voice. Windows parts, drivers, security software, Python, Git, Node.js, PowerShell and Claude can't be uninstalled this way. PowerShell commands that delete, format, shut down or change security settings are blocked too.

## Memory and backup

- **Your rules** are saved in `memory.json` and loaded at every start. You can edit the file by hand.
- **Conversations** are saved as one Markdown file per day.
- **GitHub backup (optional):** with a `GITHUB_TOKEN`, it creates four **private** repos on that account and syncs them every 10 minutes.

| Repo | Contents |
|---|---|
| `voicedive-core` | persona, capabilities and instructions it wrote for itself |
| `voicedive-memory` | your rules, learning notes and upgrade history |
| `voicedive-conversations` | daily transcripts |
| `voicedive-crew` | crew chats and the master prompt |

Text that looks like a key or token is blanked out before upload. Treat that as a safety net, not a guarantee.

## Idle mode, learning and upgrades

Say "go idle" and it stops listening and speaking until you click the orb.

- **Study session:** it reads Hacker News, voice-agent repos and new papers, then saves three lessons to `learning.md`. This also runs once a day after you've been away for 20 minutes.
- **GitHub:** with a token, it may star or follow once a day by itself. Comments, issues and anything extra wait for your approval.
- **Self-upgrades (off by default):** set `VOICEDIVE_CLAUDE_SESSION` to the title of a Claude desktop session. It then researches ideas, has a second pass score them, and types the best one into that session as a build request.
- **Limits on upgrades:** at most one every 3 hours, only after the last one is finished, and only while your Claude and Gemini usage is low enough.
- **UI night shift:** "Improve your UI all night" has Gemini try up to 24 small visual tweaks, 10 minutes apart. Each stays on its own branch with before and after pictures for you to review.

## The coding crew

VoiceDive can hand tasks about its own code to command-line coding agents. This needs Git, Node.js and a one-time install, described in the [setup guide](docs/SETUP.md#the-coding-crew).

| Agent | Status |
|---|---|
| Gemini CLI | works with your Gemini key, and shares its free quota |
| Codex | needs a ChatGPT sign-in; on Windows its safe mode can read but not edit |
| Qwen Code | wired in; needs a paid plan or API key |
| Mistral Vibe | switched off in `crew.py`, because its free plan offered no models |

1. Each job gets its own worktree and branch, such as `crew/gemini-1a2b`.
2. Small jobs use a fast model and big jobs a stronger one. A screenshot can be attached for visual work.
3. When the agent finishes, the tests run and the work is committed to that branch.
4. You get a report. **Nothing is merged by itself.**

[MASTER_PROMPT.md](MASTER_PROMPT.md) holds the agents' standing rules. They don't receive your GitHub token.

## Settings

Copy `.env.example` to `.env` (`setup.ps1` does this) and restart after a change. Windows environment variables win over `.env`.

| Setting | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | **required** | your Gemini key |
| `GITHUB_TOKEN` | empty | turns on GitHub actions and the private backup |
| `VOICEDIVE_OWNER` | empty | your first name |
| `VOICEDIVE_CLAUDE_SESSION` | empty (off) | Claude session that may receive upgrade requests |
| `VOICEDIVE_VOICE` | `Algieba` | Gemini voice |
| `VOICEDIVE_ROBOT` | `0.45` | robot effect, from 0 (off) to 1 (heavy) |
| `VOICEDIVE_MODEL` | `gemini-4-live` | Gemini Live model |
| `VOICEDIVE_OPAL` | `1` | `0` uses the shader orb instead of Opal |
| `VOICEDIVE_GPU` | `1` | `0` draws the fallback orb without the GPU |
| `VOICEDIVE_LENS` | `1` | `0` turns off the glass effect |
| `VOICEDIVE_CREW_GEMINI_MODEL` | empty | forces one model for Gemini CLI jobs |
| `VOICEDIVE_VOICES` | `Documents\VoiceDive\voices` | where voiceprints are kept |

Never commit `.env` or paste your keys anywhere public.

## How it works

```
mic -> speech gate -> Gemini Live -> voice -> robot effect -> speakers
            |              |
       voice match     tool call -> permission check -> Windows
            |                              ^
            +------------ role ------------+
```

1. **The speech gate** learns your room's noise level and passes on only speech, so silence costs no tokens.
2. **Gemini Live** hears the audio and answers with speech, tool calls or both.
3. **Voice matching** runs on your PC at the same time and works out who is talking.
4. **The permission check** allows or blocks each tool call based on that role.
5. **The tool** runs and its result goes back to Gemini and to the orb.

| Part | Built with |
|---|---|
| Conversation | Gemini Live through `google-genai` |
| Sound | `sounddevice`, NumPy |
| Voice matching | WeSpeaker ResNet34 on ONNX Runtime |
| Clicking and typing | Windows UI Automation |
| Orb and widgets | native Win32 windows, Pillow, ModernGL |
| Wake word | Windows' own offline speech recognizer |

[Architecture](docs/ARCHITECTURE.md) explains every file.

## Every tool

<details>
<summary>The 51 tools it can call</summary>

| Group | Tools |
|---|---|
| Web | `play_youtube`, `search`, `open_url` |
| Apps and files | `open_app`, `focus_window`, `write_file_and_open`, `find_files`, `open_path` |
| Input | `type_text`, `press_keys`, `scroll`, `click_on`, `click_at` |
| Screen and system | `look_at_screen`, `run_command` |
| Critical | `uninstall_app`, `free_space`, `power`, `confirm_action` |
| Voices | `learn_voice`, `set_voice_role`, `list_voices`, `that_was_me` |
| Memory | `remember`, `forget`, `list_memories`, `update_core_instructions`, `sync_brain` |
| Research | `github_search`, `hackernews_search`, `papers_search`, `read_url`, `save_learning` |
| GitHub actions | `github_action`, `pending_github_actions`, `approve_github_action` |
| Crew | `crew_status`, `crew_assign`, `crew_split`, `crew_assign_all`, `watch_crew`, `ui_night` |
| Widgets and usage | `show_widget`, `close_widgets`, `check_usage` |
| Claude link | `message_claude`, `request_repo_install`, `upgrade_now` |
| Itself | `go_idle`, `end_idle`, `quit_voicedive` |

</details>

## Where your data is kept

Everything personal is in `Documents\VoiceDive`, outside the code folder:

| Item | Contents |
|---|---|
| `conversations\` | one transcript per day |
| `voices\` | voiceprints and roles |
| `memory.json`, `core\` | your rules, and its own instructions |
| `learning.md` | study notes |
| `usage.json` | token counts |
| `crew\`, `ui-night\` | crew logs, and night-shift pictures |
| `logs\` | `voicedive.log` and `wake.log` |
| `opal-cache\` | prepared orb animations; safe to delete |

## Development

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python app.py --test --prompt "What time is it?"
```

The first line runs the 141 tests. The second starts the app with the mic ignored and sends it a typed prompt.

- **Add a tool:** write a function in `tools.py`, declare it with `_decl(...)`, and add it to the function table. If it's risky, add it to `policy.py` too.
- **Add a widget:** write a function in `widgets.py` that returns a card, then add it to `PROVIDERS` and `KINDS`.
- **Connect Claude Code:** `voicedive_mcp.py` is an MCP server that lets Claude read VoiceDive's status and swap messages with it. See the [setup guide](docs/SETUP.md#let-claude-code-talk-to-it).

## Troubleshooting

| Problem | Fix |
|---|---|
| "No GEMINI_API_KEY found" | Check that `.env` is in the `voicedive` folder, then restart. |
| It listens but never answers | If the label says "Mic muted in Windows", click it. |
| It doesn't recognise you | Say "learn my voice" again in the room where you use it. |
| It reacts to other people | Teach it your voice, and use a headset. |
| "Hey Ultron" does nothing | Check `wake.log`. The listener only works while VoiceDive is closed. |
| You get the simpler orb | Install FFmpeg and restart. |
| It stops answering after heavy use | You may have reached Google's free limit. Ask for your usage, or check AI Studio. |
| Anything else | Look in `Documents\VoiceDive\logs\voicedive.log`. |

## Known limits

- Voice matching isn't bank-grade: a recording of you could pass. Noise also makes it less reliable.
- The PowerShell filter is a block-list, so it can't catch every dangerous command.
- It sometimes repeats a reply, mishears, or picks the wrong action.
- Finding buttons by name depends on the app supporting Windows accessibility.
- Google doesn't tell an API key how much free quota is left, so it can only report what it has used.
- Reading Claude's usage and sending upgrade requests depend on the Claude desktop app's layout and may break when it changes.

## FAQ

**Is it free?** The app is, and Gemini has a free tier with limits. Google may use what free-tier users send to improve its products.

**Does it work offline?** No. The conversation needs Gemini.

**Is it always listening?** While it's open, and not muted or idle, it sends speech to Google. The optional wake listener runs while it's closed, and that audio stays on your PC.

**Can I rename it?** Yes. Change the persona in `agent.py` and the wake phrases in `wake.ps1`.

**Does it use the film character's voice?** No. It's a stock Gemini voice with a sound effect added on your PC.

## Documentation

- [Setup](docs/SETUP.md)
- [Using it](docs/USAGE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Privacy and safety](docs/PRIVACY-AND-SAFETY.md)

## Credits

- Voice matching: [WeSpeaker](https://github.com/wenet-e2e/wespeaker) ResNet34 (CC BY 4.0), downloaded by `setup.ps1`
- Font: [Inter](https://github.com/rsms/inter) (SIL Open Font License), downloaded by `setup.ps1`
- The Opal orb animations were made for this project, starting from a [sculta-3d](https://www.npmjs.com/package/sculta-3d) base mesh

This is a personal fan project. "Ultron" is a Marvel character; this project isn't affiliated with or endorsed by Marvel, and it uses no film audio, quotes or cloned voices.

## License

No license has been chosen yet, so the usual copyright applies: you can read the code here, but ask before reusing it.
