# VoiceDive

A real-time voice assistant that controls your Windows PC. You talk, it acts straight away and talks back, and you can interrupt it. It lives in a small floating orb at the top of your screen and answers to **Ultron**.

![The orb in each state, and two of the widget cards](docs/images/voicedive.png)

Built on Google's Gemini Live API, so a free Gemini key is enough to run it.

## What it does

- **Runs your PC by voice:** opens apps, sites and files, plays YouTube, searches, writes files, types into apps, presses keys, scrolls, and clicks buttons through Windows accessibility.
- **Knows your voice:** teach it once (about 30 seconds). After that, other people can chat with it but can't make it act unless you allow them. Matching runs on your PC.
- **Asks before critical things:** uninstalling apps, freeing space, shutting down and restarting need your voice plus a spoken "yes". System apps and drivers are protected.
- **Remembers your rules:** "From now on, *shut up* means close yourself."
- **Shows widgets:** live coding-agent sessions, past conversations, usage and limits.
- **Hands coding jobs to a crew:** Gemini CLI and Codex work in their own git worktrees, and nothing they make is merged by itself.
- **Wakes up on "Hey Ultron"** with an offline listener (optional).

## Requirements

| | |
|---|---|
| Windows | 10 or 11 |
| Python | 3.13, with the `py` launcher |
| Gemini API key | free from [AI Studio](https://aistudio.google.com) |
| Microphone | a headset works best in a noisy room |
| FFmpeg (optional) | for the Opal orb: `winget install Gyan.FFmpeg`. Without it you get a simpler orb. |
| Git, Node.js (optional) | only for the coding crew |

## Quick start

```powershell
git clone https://github.com/ibrahim-worldcontext/voicedive.git voicedive
cd voicedive
powershell -ExecutionPolicy Bypass -File setup.ps1 -Desktop
notepad .env
```

Put your key after `GEMINI_API_KEY=`, save, then double-click **VoiceDive** on your desktop (or run `voicedive.bat`).

Start with: *"Open YouTube"*, *"Play AC/DC"*, *"Write a to-do list in Notepad"*, then *"Ultron, learn my voice"*.

Keep the folder name `voicedive`; the crew's instructions refer to it.

## Read this before you run it

VoiceDive hears your room and controls your PC. In short:

- **Your voice goes to Google** while someone is speaking, and so does a screenshot when a task needs to see your screen.
- **Until you teach it your voice, anyone near the mic can give it normal commands.** Critical ones stay locked.
- **Conversations are saved on your PC** in `Documents\VoiceDive`. If you add a GitHub token, they are also backed up to private repos on that account.
- **The crew's coding agents run without asking for each step.** They are told to stay in their own folder, but that is an instruction, not a sandbox.

Details and how to turn each part off: [docs/PRIVACY-AND-SAFETY.md](docs/PRIVACY-AND-SAFETY.md).

## Documentation

- [Setup](docs/SETUP.md): step-by-step install, every `.env` setting, optional extras, troubleshooting
- [Using it](docs/USAGE.md): what you can say, the orb, the widgets
- [Architecture](docs/ARCHITECTURE.md): how the code fits together, running the tests
- [Privacy and safety](docs/PRIVACY-AND-SAFETY.md)

## Credits

- Voice matching: [WeSpeaker](https://github.com/wenet-e2e/wespeaker) ResNet34 (CC BY 4.0), downloaded by `setup.ps1`
- Font: [Inter](https://github.com/rsms/inter) (SIL Open Font License), downloaded by `setup.ps1`
- The Opal orb animations were made for this project, starting from a [sculta-3d](https://www.npmjs.com/package/sculta-3d) base mesh

A personal fan project. "Ultron" is a Marvel character; this project isn't affiliated with or endorsed by Marvel, and it uses no film audio, quotes or cloned voices.

## License

No license has been chosen yet, so the usual copyright applies: you can read the code here, but ask before reusing it.
