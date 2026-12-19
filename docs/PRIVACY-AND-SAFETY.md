# Privacy and safety

## What leaves your PC

| What | Where | When | How to stop it |
|---|---|---|---|
| Speech the mic picks up, including other people's | Google (Gemini) | while someone is talking and it isn't muted or idle | mute it, or close it |
| A screenshot | Google (Gemini) | when a task needs to see the screen | don't ask for on-screen tasks |
| Conversations, memory, notes, crew chats | private repos on your GitHub account | every 10 minutes, only with a `GITHUB_TOKEN` | leave the token empty |
| Job text and code, sometimes a screenshot | Google or OpenAI, through their CLI | when you give the crew a job | don't install the crew |
| Search words | GitHub, Hacker News, arXiv, Semantic Scholar | research and idle study | don't use idle mode |

Google may use what free-tier users send to improve its products. Check the current [Gemini API terms](https://ai.google.dev/gemini-api/terms).

## What stays on your PC

Everything in `Documents\VoiceDive`: conversations, rules, logs, usage and voiceprints. Voice matching runs offline.

A voiceprint is personal biometric data. Only teach it someone's voice if they agree, and tell people nearby that it's listening.

## Safeguards

- Roles are enforced in code before any tool runs.
- Uninstalling, freeing space and power actions need the Boss's voice plus a "yes" within 60 seconds. Windows, drivers, security software and developer tools can't be uninstalled.
- Shell commands that delete, format, shut down or change security settings are refused.
- New files never overwrite existing ones and stay inside your user folder.
- On GitHub it stars or follows at most once a day by itself. Comments, issues and anything extra wait for your approval. Hacker News is read-only.
- Crew work stays on its own git branch until a person merges it.

## Limits to know about

- **Voice matching isn't bank-grade.** A recording of you could pass.
- **Before you teach it your voice, anyone nearby can give normal commands.**
- **The command filter is a block-list.** It catches common dangerous commands, not every possible one.
- **Web pages and files can contain text that tries to steer an AI.** It's told to ignore that, but no model does so perfectly.
- **Crew agents run with automatic approval.** Their limits are written instructions, not a sandbox. Use a separate Windows account or a virtual machine if you want real isolation.
- **Prompts typed on your PC count as the Boss.**

Keep keys only in `.env`. If one leaks, revoke it where you created it first, then replace it.
