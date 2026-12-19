"""UI night shift: overnight, Ultron's crew (Gemini CLI) keeps improving the orb/widget UI.

Every ~35 min: render the current look -> a critic picks ONE concrete visual improvement ->
Gemini CLI implements it on its own branch (with the rendered look attached) -> the new look is
rendered for comparison. Nothing is merged automatically: Claude/the Boss review the before/after
pictures in the morning and merge the winners.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger("voicedive")
PROJECT = Path(__file__).resolve().parent
HOME = Path.home() / "Documents" / "VoiceDive"
STATE = HOME / "ui-night.json"
OUT = HOME / "ui-night"
GAP = 10 * 60        # small tweaks, so rounds can come often
MAX_ROUNDS = 24

BRIEF = """VoiceDive (Ultron) shows a small floating widget at the top of the screen. The orb itself is the
Boss's own "Opal" blob: pre-rendered per-state loops in assets/opal played by opal.py — do NOT change
those assets or replace the orb. Around it, overlay.py draws the frosted-glass label, the night-shift
round dots / crew satellite halo, the contact shadow and the detail panel (panel.py). Improve THOSE:
spacing, typography, motion timing, the halo, the label and panel polish. Taste: clean, premium,
anti-slop, restrained."""


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"active": False, "rounds": []}


def _save(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")


def start(until: str | None = None, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now()
    if until is None:
        end = now.replace(hour=8, minute=0, second=0, microsecond=0)
        if end <= now:
            end += dt.timedelta(days=1)
        until = end.isoformat()
    st = {"active": True, "started": now.isoformat(), "until": until, "rounds": [], "last_round": 0}
    _save(st)
    return st


def stop() -> None:
    st = _load()
    st["active"] = False
    _save(st)


def active(now: dt.datetime | None = None) -> bool:
    st = _load()
    if not st.get("active"):
        return False
    return (now or dt.datetime.now()) < dt.datetime.fromisoformat(st["until"])


def round_due(st: dict, now_ts: float, crew_busy: bool) -> bool:
    rounds = st.get("rounds", [])
    quota_fails = sum(1 for r in rounds[-2:] if "quota" in str(r.get("result", "")).lower())
    if len(rounds) >= 2 and quota_fails == 2:
        return False                    # Gemini's free quota is gone for today: stop wasting rounds
    return not crew_busy and len(rounds) < MAX_ROUNDS and now_ts - st.get("last_round", 0) >= GAP


def idea_prompt(history: list[dict]) -> str:
    done = "; ".join(h.get("title", "") for h in history) or "nothing yet"
    return (BRIEF + f"\n\nAlready tried tonight: {done}.\n"
            "Propose ONE small, low-risk, visible refinement to the widget's look or motion — a few lines in "
            "gpuorb.py (shader) or overlay.py (a colour, a curve, a timing, a highlight, a subtle effect) that makes it feel more "
            "premium and less 'AI slop'. Be specific (exact numbers, which state, which part of the render). "
            "Return ONLY JSON: "
            '{"title": "...", "task": "precise instructions for a developer, mentioning overlay.py and the '
            'attached picture of the current look"}')


_RENDER = r'''
import sys, numpy as np
from PIL import Image, ImageDraw
import overlay
o = overlay.Overlay(lambda: 0, lambda: 0, lambda: 0)
img = Image.new("RGB", (overlay.W, overlay.H), (248, 248, 250)); d = ImageDraw.Draw(img)
for i in range(0, overlay.W, 40):
    d.rectangle((i, 0, i + 20, overlay.H), fill=(40 + i % 200, 120, 220 - i % 180))
pages = [np.asarray(img, np.float32), np.full((overlay.H, overlay.W, 3), 30, np.float32)]
cells = []
for bg in pages:
    for st in ("listening", "speaking", "working", "idle", "muted"):
        o.state = st; o.idle = st == "idle"; o.muted = st == "muted"; o.ai = 0.06 if st == "speaking" else 0
        o.activity = "Reading papers..." if st == "idle" else ""
        for _ in range(45):
            o._bg = bg; o._blur = None; f = o.render()
        a = f[..., 3:4] / 255
        cells.append(Image.fromarray((f[..., :3] * a + bg * (1 - a)).astype("uint8")).crop((110, 0, 330, 176)))
        o.idle = o.muted = False
sheet = Image.new("RGB", (220 * 5, 176 * 2))
for i, c in enumerate(cells):
    sheet.paste(c, (220 * (i % 5), 176 * (i // 5)))
sheet.resize((sheet.width * 2, sheet.height * 2)).save(sys.argv[1])
'''


def render(repo: Path, out_png: Path) -> bool:
    """Render all states of the widget from the code in `repo` into one picture."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(PROJECT / ".venv" / "Scripts" / "python.exe"), "-c", _RENDER, str(out_png)],
                       cwd=repo, capture_output=True, text=True, timeout=300,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode != 0:
        log.warning("UI night render failed: %s", (r.stderr or "")[-300:])
    return r.returncode == 0


def run_round(api_key: str, ui=None) -> dict:
    """One night-shift round: pick an idea, hand it to Gemini CLI with a picture of the current look."""
    import crew
    import improve
    st = _load()
    n = len(st.get("rounds", [])) + 1
    folder = OUT / dt.date.today().isoformat() / f"{n:02d}"
    before = folder / "before.png"
    improve.progress(f"UI night #{n}: rendering the current look…")
    render(PROJECT, before)
    improve.progress(f"UI night #{n}: choosing an improvement…")
    idea = (improve.parse_json_list("[" + improve.make_llm(api_key)(idea_prompt(st.get("rounds", []))) + "]")
            or [{}])[0]
    if not idea.get("task"):
        return {"ok": False, "summary": "No idea this round"}
    entry = {"n": n, "title": idea.get("title", "UI tweak"), "task": idea["task"], "at": time.time(),
             "before": str(before)}
    st.setdefault("rounds", []).append(entry)
    st["last_round"] = time.time()
    _save(st)

    def done(worker: str, res: dict) -> None:
        s2 = _load()
        for e in s2.get("rounds", []):
            if e.get("n") == n:
                e.update({"result": res.get("summary") + (" (quota)" if "quota" in res.get("output", "").lower()
                                                          else ""), "branch": res.get("branch")})
                if res.get("branch"):
                    wt = crew.WORKTREES / res["branch"].split("/", 1)[1]
                    after = folder / "after.png"
                    if render(wt, after):
                        e["after"] = str(after)
        _save(s2)
        log.info("UI NIGHT #%d done: %s", n, res.get("summary"))
        improve.progress(f"UI night #{n} done: {entry['title']}")

    improve.progress(f"UI night #{n}: Gemini is building “{entry['title']}”")
    r = crew.assign("gemini", entry["task"] + "\nThis is a SMALL tweak: change only the few lines needed in "
                    "overlay.py / panel.py, nothing else. Keep the look clean and restrained.", done, size="small",
                    screenshot=str(before))
    log.info("UI NIGHT #%d %s: %s", n, entry["title"], r["summary"])
    return {"ok": r["ok"], "summary": f"UI night #{n}: {entry['title']} — {r['summary']}"}


def review_sheet(day: str | None = None) -> Path | None:
    """One picture with every round of a night: title, before and after, for the morning review."""
    from PIL import Image, ImageDraw, ImageFont
    day = day or dt.date.today().isoformat()
    st = _load()
    rows = [r for r in st.get("rounds", []) if r.get("before") and Path(r["before"]).exists()]
    if not rows:
        return None
    thumb_w = 700
    font = ImageFont.truetype(r"C:\Windows\Fonts\seguisb.ttf", 22)
    cells = []
    for r in rows:
        b = Image.open(r["before"]).convert("RGB")
        a = Image.open(r["after"]).convert("RGB") if r.get("after") and Path(r["after"]).exists() else None
        scale = thumb_w / b.width
        b = b.resize((thumb_w, int(b.height * scale)))
        a = a.resize(b.size) if a else Image.new("RGB", b.size, (40, 40, 46))
        cell = Image.new("RGB", (thumb_w * 2 + 30, b.height + 50), (20, 20, 24))
        d = ImageDraw.Draw(cell)
        status = "to review" if r.get("branch") else ("no change" if r.get("result") else "running")
        d.text((10, 10), f"#{r['n']}  {r.get('title', '')}  [{status}]  {r.get('branch') or ''}", font=font,
               fill=(235, 235, 240))
        cell.paste(b, (0, 45)); cell.paste(a, (thumb_w + 30, 45))
        cells.append(cell)
    sheet = Image.new("RGB", (cells[0].width, sum(c.height for c in cells) + 10 * len(cells)), (12, 12, 14))
    y = 0
    for c in cells:
        sheet.paste(c, (0, y)); y += c.height + 10
    out = OUT / day / "review.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
