"""Ultron's widgets: small cards with live data (a crew session, past conversations, usage, the night
shift). This file gathers each card's data and lays it out; cards.py puts the cards on screen.

A card is plain data: {label, title, sub, status, status_text, blocks, buttons, refresh}. Blocks are a few
reusable pieces (text, kv, section, log, stats, bars, list, chat, empty), so a new widget is one function.
Everything is laid out in 1x pixels and painted at 2x with Inter, then scaled down for crisp text.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HOME = Path.home() / "Documents" / "VoiceDive"
FONT_FILE = Path(__file__).resolve().parent / "fonts" / "InterVariable.ttf"
FALLBACK_FONT = Path(r"C:\Windows\Fonts\SegUIVar.ttf")
S = 2                    # paint at 2x, show at 1x
CW = 420                 # card width
PAD = 18
MAX_H = 560              # tallest a card gets; longer content scrolls

INK = (238, 238, 243, 255)
SUB = (150, 150, 162, 255)
DIM = (108, 108, 122, 255)
SOFT = (206, 206, 216, 255)
LINE = (255, 255, 255, 20)
STATUS = {"working": (122, 168, 255), "done": (98, 204, 148), "failed": (240, 112, 112),
          "interrupted": (236, 180, 92), "idle": (150, 150, 162), "live": (98, 204, 148)}
WHO = {"Boss": (172, 198, 255, 255), "Ultron": INK, "Claude": (150, 222, 200, 255)}

_fonts: dict = {}
_scratch = ImageDraw.Draw(Image.new("RGBA", (4, 4)))


def font(size: float, weight: int = 400):
    key = (size, weight)
    if key not in _fonts:
        path = FONT_FILE if FONT_FILE.exists() else FALLBACK_FONT
        try:
            f = ImageFont.truetype(str(path), round(size * S))
            try:
                vals = []
                for a in f.get_variation_axes():
                    n = str(a.get("name", ""))
                    if "eight" in n:
                        vals.append(weight)
                    elif "ptical" in n:
                        vals.append(max(a["minimum"], min(a["maximum"], size)))
                    else:
                        vals.append(a.get("default", 0))
                f.set_variation_by_axes(vals)
            except Exception:  # noqa: BLE001
                pass
        except OSError:
            f = ImageFont.load_default()
        _fonts[key] = f
    return _fonts[key]


def tlen(text: str, size: float, weight: int = 400) -> float:
    return _scratch.textlength(text, font=font(size, weight)) / S


def ellipsize(text: str, size: float, weight: int, width: float) -> str:
    if tlen(text, size, weight) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if tlen(text[:mid].rstrip() + "…", size, weight) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


def wrap(text: str, size: float, weight: int, width: float, max_lines: int | None = None) -> list[str]:
    lines, cur = [], ""
    for word in str(text).split():
        trial = f"{cur} {word}".strip()
        if tlen(trial, size, weight) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        while tlen(word, size, weight) > width:          # a very long word (a path, a URL): split it
            cut = ellipsize(word, size, weight, width)[:-1] or word[:1]
            lines.append(cut)
            word = word[len(cut):]
        cur = word
    if cur:
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = ellipsize(lines[-1] + " …", size, weight, width)
    return lines or [""]


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ago(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return dt.datetime.fromisoformat(iso).strftime("%H:%M")
    except ValueError:
        return iso


def _dur(a: str | None, b: str | None = None) -> str:
    try:
        t0 = dt.datetime.fromisoformat(a)
        t1 = dt.datetime.fromisoformat(b) if b else dt.datetime.now()
    except (TypeError, ValueError):
        return "—"
    s = max(0, int((t1 - t0).total_seconds()))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _big(n: float) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else str(int(n))


# ====================================================================== data: one function per widget

NOISE = re.compile(r"^(YOLO mode is enabled|Ripgrep is not available|Loaded cached credentials|\s*$)")


def crew_card(target: str | None = None) -> dict:
    import crew
    jobs, running = crew.read_jobs(), dict(crew._running)
    t = (target or "").lower().strip()
    if t not in crew.WORKERS:
        recent = sorted(jobs, key=lambda w: jobs[w].get("started", ""), reverse=True)
        t = next(iter(running), None) or (recent[0] if recent else "gemini")
    job = jobs.get(t, {})
    status = "working" if t in running else job.get("status", "idle")
    if status == "working" and t not in running:
        status = "interrupted"                          # Ultron restarted while this job ran
    took = _dur(job.get("started"), None if status == "working" else job.get("finished"))
    blocks: list[dict] = []
    if not job:
        blocks.append({"t": "empty", "text": f"{t.title()} hasn't had a job yet. Ask Ultron to give it one."})
    else:
        blocks.append({"t": "text", "text": job.get("task", ""), "size": 13.5, "weight": 500, "color": INK,
                       "max_lines": 4})
        kv = [("Model", job.get("model", "—")),
              ("Job", (job.get("size") or "small").title() + (f" · part {job['part']}" if job.get("part") else "")
               + (" · with screenshot" if job.get("screenshot") else "")),
              ("Branch", job.get("branch") or "—"),
              ("Started", _ago(job.get("started"))), ("Duration", took)]
        blocks.append({"t": "kv", "rows": kv})
        if job.get("note"):
            blocks.append({"t": "text", "text": job["note"], "size": 11.5, "color": SUB})
        lines = []
        try:
            raw = crew.live_log(t).read_text(encoding="utf-8", errors="replace").splitlines()
            lines = [ln.rstrip() for ln in raw if not NOISE.match(ln) and not ln.startswith(("Task:", "==="))][-12:]
        except OSError:
            pass
        blocks.append({"t": "section", "text": "Live output" if status == "working" else "Last output"})
        blocks.append({"t": "log", "lines": lines or ["(nothing printed yet)"]})
        if status in ("done", "failed"):
            blocks.append({"t": "section", "text": "Result"})
            if job.get("summary"):
                blocks.append({"t": "text", "text": job["summary"], "size": 12.5, "color": SOFT, "max_lines": 6})
            files = job.get("files") or []
            blocks.append({"t": "kv", "rows": [("Files changed", str(len(files))), ("Tests", job.get("tests") or "—")]})
            if files:
                blocks.append({"t": "log", "lines": files[:8]})
    rows = []
    for w in crew.WORKERS:
        ok, why = crew.available(w)
        state = "working" if w in running else ("ready" if ok else why.split(":")[0])
        rows.append({"title": w.title(), "meta": state, "act": f"crew:{w}",
                     "dot": STATUS["working"] if w in running else (STATUS["done"] if ok else STATUS["idle"]),
                     "selected": w == t})
    blocks += [{"t": "section", "text": "Crew"}, {"t": "list", "items": rows, "compact": True}]
    stext = {"working": f"Working · {took}", "done": "Done", "failed": "Failed", "interrupted": "Interrupted",
             "idle": "Idle"}[status]
    return {"label": "Crew session", "title": t.title(), "sub": crew.WORKERS[t]["about"],
            "status": status, "status_text": stext, "blocks": blocks,
            "buttons": [("Full log", f"open:{crew.live_log(t)}"), ("Watch live", f"watch:{t}")],
            "refresh": 1.0 if status == "working" else 3.0}


_LINE = re.compile(r"- (\d\d:\d\d):\d\d \*\*([^*]+):\*\* (.*)")


def _day_name(d: dt.date) -> str:
    today = dt.date.today()
    if d == today:
        return "Today"
    if d == today - dt.timedelta(days=1):
        return "Yesterday"
    return d.strftime("%a %d %b")


def _parse_day(target: str | None) -> dt.date | None:
    t = (target or "").strip().lower()
    if t in ("today", "now"):
        return dt.date.today()
    if t == "yesterday":
        return dt.date.today() - dt.timedelta(days=1)
    try:
        return dt.date.fromisoformat(t)
    except ValueError:
        return None


def conversations_card(target: str | None = None) -> dict:
    folder = HOME / "conversations"
    day = _parse_day(target)
    if day is None:
        items = []
        for f in sorted(folder.glob("????-??-??.md"), reverse=True)[:30]:
            try:
                d = dt.date.fromisoformat(f.stem)
                lines = [m for m in map(_LINE.match, f.read_text(encoding="utf-8").splitlines()) if m]
            except (OSError, ValueError):
                continue
            asks = sum(1 for m in lines if m.group(2) not in ("Ultron", "Tool", "Claude"))
            span = f" · {lines[0].group(1)}–{lines[-1].group(1)}" if lines else ""
            items.append({"title": _day_name(d), "meta": f"{asks} exchange{'s' if asks != 1 else ''}{span}",
                          "act": f"conv:{d.isoformat()}"})
        blocks = [{"t": "list", "items": items}] if items else [{"t": "empty", "text": "No conversations saved yet."}]
        return {"label": "Conversations", "title": "Past conversations", "sub": f"{len(items)} days",
                "status": None, "blocks": blocks, "buttons": [], "refresh": 10.0}
    f = folder / f"{day.isoformat()}.md"
    chat = []
    try:
        for m in map(_LINE.match, f.read_text(encoding="utf-8").splitlines()[-400:]):
            if m:
                chat.append((m.group(1), m.group(2), m.group(3)))
    except OSError:
        pass
    asks = sum(1 for _, w, _ in chat if w not in ("Ultron", "Tool", "Claude"))
    live = day == dt.date.today()
    return {"label": "Conversations", "title": _day_name(day), "sub": f"{day:%A %d %B} · {asks} exchanges",
            "status": "live" if live else None, "status_text": "Live",
            "blocks": [{"t": "chat", "items": chat[-150:]}] if chat else [{"t": "empty", "text": "Nothing said that day."}],
            "buttons": [("All days", "conv:"), ("Open file", f"open:{f}")],
            "refresh": 3.0 if live else 60.0, "stick_bottom": True}


_claude = {"text": "", "at": 0.0, "busy": False}


def claude_usage() -> str:
    """Claude's usage label from the app (slow to read, so refreshed in the background once a minute)."""
    if time.monotonic() - _claude["at"] > 60 and not _claude["busy"]:
        _claude["busy"] = True

        def read():
            try:
                import improve
                _claude["text"] = improve.claude_usage_text().replace("Usage: ", "")
            except Exception:  # noqa: BLE001
                pass
            _claude["at"], _claude["busy"] = time.monotonic(), False
        threading.Thread(target=read, daemon=True).start()
    return _claude["text"]


def usage_card(target: str | None = None) -> dict:
    data = _json(HOME / "usage.json", {})
    today = data.get(dt.date.today().isoformat(), {})
    month = sum(v.get("total_tokens", 0) for k, v in data.items() if k.startswith(dt.date.today().strftime("%Y-%m")))
    blocks = [{"t": "stats", "items": [(_big(today.get("total_tokens", 0)), "Gemini today"),
                                        (str(today.get("requests", 0)), "Requests"),
                                        (str(today.get("sessions", 0)), "Sessions")]},
              {"t": "kv", "rows": [("Gemini this month", _big(month) + " tokens"),
                                   ("Quota refusals today", str(today.get("limit_hits", 0)))]}]
    label = claude_usage()
    bars = []
    for name, pct in re.findall(r"(5-hour|[Ww]eekly)[^%]*?(\d{1,3})%", label):
        bars.append(("Claude · " + ("5-hour limit" if name == "5-hour" else "weekly limit"), int(pct) / 100, f"{pct}%"))
    blocks.append({"t": "section", "text": "Claude"})
    if bars:
        blocks.append({"t": "bars", "items": bars})
    blocks.append({"t": "text", "text": label or "Reading Claude's usage…", "size": 11.5, "color": SUB})
    blocks.append({"t": "text", "text": "Google doesn't tell an API key how much free quota is left; AI Studio shows it.",
                   "size": 11.5, "color": DIM})
    return {"label": "Usage", "title": "Tokens & limits", "sub": dt.date.today().strftime("%A %d %B"),
            "status": "live", "status_text": "Live", "blocks": blocks,
            "buttons": [("Open AI Studio usage", "open:https://aistudio.google.com/usage")], "refresh": 15.0}


def night_card(target: str | None = None) -> dict:
    n = _json(HOME / "ui-night.json", {})
    rounds = n.get("rounds", [])
    try:
        on = bool(n.get("active")) and dt.datetime.now() < dt.datetime.fromisoformat(n.get("until", "2000-01-01"))
    except ValueError:
        on = False
    review = [r for r in rounds if r.get("branch")]
    items = []
    for r in reversed(rounds[-20:]):
        res = str(r.get("result") or "")
        state = "Building…" if not res else (f"To review · {r['branch']}" if r.get("branch") else "No change")
        target_png = r.get("after") or r.get("before") or ""
        items.append({"title": f"#{r.get('n')}  {r.get('title', '')}", "meta": state,
                      "dot": STATUS["working"] if not res else (STATUS["done"] if r.get("branch") else STATUS["failed"]),
                      "act": f"open:{target_png}" if target_png else None})
    blocks = [{"t": "stats", "items": [(str(len(rounds)), "Rounds"), (str(len(review)), "To review"),
                                        (str(len(rounds) - len(review)), "No change")]}]
    blocks += [{"t": "section", "text": "Rounds"}, {"t": "list", "items": items}] if items else \
        [{"t": "empty", "text": "No rounds yet. Say “improve your UI all night” to start."}]
    until = (n.get("until") or "")[11:16]
    return {"label": "Night shift", "title": "UI night shift",
            "sub": f"Running until {until}" if on else "Not running",
            "status": "live" if on else "idle", "status_text": "Running" if on else "Off", "blocks": blocks,
            "buttons": [("Review night", "panel:review"), ("Stop" if on else "Start", "panel:night")],
            "refresh": 5.0}


PROVIDERS = {"crew": crew_card, "conversations": conversations_card, "usage": usage_card, "night": night_card}
KINDS = {  # what people say -> widget
    "crew": "crew", "cli": "crew", "session": "crew", "agent": "crew", "agents": "crew", "gemini": "crew",
    "codex": "crew", "qwen": "crew", "vibe": "crew", "job": "crew",
    "conversations": "conversations", "conversation": "conversations", "chat": "conversations",
    "chats": "conversations", "history": "conversations", "transcript": "conversations",
    "usage": "usage", "tokens": "usage", "credits": "usage", "quota": "usage", "limits": "usage",
    "night": "night", "night shift": "night", "ui night": "night", "rounds": "night",
}


def resolve(kind: str, target: str | None = None) -> tuple[str, str | None]:
    k = (kind or "").lower().strip()
    if k in ("gemini", "codex", "qwen", "vibe") and not target:
        target = k
    for word, name in KINDS.items():
        if word in k:
            return name, target
    return "crew", target


def build(kind: str, target: str | None = None) -> dict:
    try:
        return PROVIDERS[kind](target)
    except Exception as e:  # noqa: BLE001
        return {"label": kind.title(), "title": "Couldn't load this", "sub": str(e)[:80], "status": "failed",
                "status_text": "Error", "blocks": [{"t": "empty", "text": str(e)[:300]}], "buttons": [], "refresh": 5.0}


# ====================================================================== layout

class Layout:
    """Draw operations in 1x pixels for the header, the (scrollable) body and the footer."""

    def __init__(self, card: dict):
        self.header, self.body, self.footer = [], [], []
        self.header_hits, self.body_hits, self.footer_hits = [], [], []
        inner = CW - 2 * PAD
        # ---- header
        ops, y = self.header, 16
        ops.append(("text", PAD, y, (card.get("label") or "").upper(), 10, 600, DIM, "la"))
        x1 = CW - PAD                                          # close ✕
        ops.append(("line", (x1 - 9, y + 1, x1 - 1, y + 9), SUB))
        ops.append(("line", (x1 - 9, y + 9, x1 - 1, y + 1), SUB))
        self.header_hits.append(((x1 - 18, y - 8, x1 + 6, y + 18), "close"))
        y += 20
        pill_w = 0
        if card.get("status"):
            col = STATUS.get(card["status"], STATUS["idle"])
            text = card.get("status_text") or card["status"].title()
            pill_w = tlen(text, 11.5, 500) + 30
            px = CW - PAD - pill_w
            ops.append(("rect", (px, y, CW - PAD, y + 24), 12, col + (34,), None))
            ops.append(("ellipse", (px + 10, y + 9, px + 16, y + 15), col + (255,)))
            ops.append(("text", px + 21, y + 12, text, 11.5, 500, col + (255,), "lm"))
        title = ellipsize(card.get("title") or "", 18, 600, inner - pill_w - 10)
        ops.append(("text", PAD, y + 1, title, 18, 600, INK, "la"))
        y += 30
        if card.get("sub"):
            ops.append(("text", PAD, y, ellipsize(card["sub"], 12, 400, inner), 12, 400, SUB, "la"))
            y += 22
        y += 8
        ops.append(("line", (0, y - 0.5, CW, y - 0.5), LINE))
        self.header_h = y
        # ---- body
        ops, y = self.body, 14
        for b in card.get("blocks", []):
            y = getattr(self, "_" + b["t"])(ops, b, y, inner)
        self.body_h = y + 6
        # ---- footer
        self.footer_h = 0
        if card.get("buttons"):
            ops, x = self.footer, PAD
            ops.append(("line", (0, 0.5, CW, 0.5), LINE))
            for label, act in card["buttons"]:
                w = tlen(label, 12, 500) + 28
                ops.append(("rect", (x, 12, x + w, 42), 15, (255, 255, 255, 16), (255, 255, 255, 26)))
                ops.append(("text", x + w / 2, 27, label, 12, 500, INK, "mm"))
                self.footer_hits.append(((x, 12, x + w, 42), act))
                x += w + 8
            self.footer_h = 54
        self.view_h = max(60, min(self.body_h, MAX_H - self.header_h - self.footer_h))
        self.h = self.header_h + self.view_h + self.footer_h

    # ---- blocks (each returns the next y)
    def _text(self, ops, b, y, inner):
        size, weight = b.get("size", 13), b.get("weight", 400)
        lh = round(size * 1.48)
        for ln in wrap(b.get("text", ""), size, weight, inner, b.get("max_lines")):
            ops.append(("text", PAD, y, ln, size, weight, b.get("color", SOFT), "la"))
            y += lh
        return y + 8

    def _kv(self, ops, b, y, inner):
        for i, (k, v) in enumerate(b["rows"]):
            if i:
                ops.append(("line", (PAD, y - 0.5, CW - PAD, y - 0.5), LINE))
            ops.append(("text", PAD, y + 14, k, 12, 400, SUB, "lm"))
            ops.append(("text", CW - PAD, y + 14, ellipsize(str(v), 12, 500, inner - 130), 12, 500, INK, "rm"))
            y += 28
        return y + 8

    def _section(self, ops, b, y, inner):
        y += 8
        ops.append(("text", PAD, y, b["text"].upper(), 10, 600, DIM, "la"))
        return y + 20

    def _log(self, ops, b, y, inner):
        lines = b["lines"]
        h = 12 + 17 * len(lines) + 6
        ops.append(("rect", (PAD, y, CW - PAD, y + h), 10, (255, 255, 255, 10), None))
        yy = y + 10
        for ln in lines:
            ops.append(("text", PAD + 12, yy, ellipsize(ln, 11.5, 400, inner - 24), 11.5, 400, (196, 196, 208, 255), "la"))
            yy += 17
        return y + h + 10

    def _stats(self, ops, b, y, inner):
        items = b["items"]
        cw = inner / max(1, len(items))
        for i, (val, label) in enumerate(items):
            x = PAD + i * cw
            ops.append(("text", x, y, ellipsize(str(val), 20, 600, cw - 8), 20, 600, INK, "la"))
            ops.append(("text", x, y + 28, ellipsize(label, 11.5, 400, cw - 8), 11.5, 400, SUB, "la"))
        return y + 56

    def _bars(self, ops, b, y, inner):
        for label, frac, right in b["items"]:
            ops.append(("text", PAD, y, label, 12, 500, INK, "la"))
            ops.append(("text", CW - PAD, y, right, 12, 400, SUB, "ra"))
            ops.append(("rect", (PAD, y + 22, CW - PAD, y + 27), 3, (255, 255, 255, 22), None))
            f = max(0.0, min(1.0, frac or 0))
            col = STATUS["done"] if f < 0.6 else (STATUS["interrupted"] if f < 0.85 else STATUS["failed"])
            if f > 0:
                ops.append(("rect", (PAD, y + 22, PAD + max(5, inner * f), y + 27), 3, col + (255,), None))
            y += 40
        return y + 4

    def _list(self, ops, b, y, inner):
        rh = 34 if b.get("compact") else 46
        for i, it in enumerate(b["items"]):
            if i:
                ops.append(("line", (PAD, y - 0.5, CW - PAD, y - 0.5), LINE))
            if it.get("selected"):
                ops.append(("rect", (PAD - 8, y + 2, CW - PAD + 8, y + rh - 2), 9, (255, 255, 255, 12), None))
            x = PAD
            if it.get("dot"):
                ops.append(("ellipse", (x, y + rh / 2 - 3.5, x + 7, y + rh / 2 + 3.5), it["dot"] + (255,)))
                x += 16
            right = CW - PAD - (14 if it.get("act") else 0)
            if b.get("compact"):
                ops.append(("text", x, y + rh / 2, it["title"], 12.5, 500, INK, "lm"))
                ops.append(("text", right, y + rh / 2, ellipsize(it.get("meta", ""), 11.5, 400, inner - 120),
                            11.5, 400, SUB, "rm"))
            else:
                ops.append(("text", x, y + 8, ellipsize(it["title"], 13, 500, right - x - 4), 13, 500, INK, "la"))
                ops.append(("text", x, y + 26, ellipsize(it.get("meta", ""), 11.5, 400, right - x - 4),
                            11.5, 400, SUB, "la"))
            if it.get("act"):
                cx, cy = CW - PAD - 4, y + rh / 2
                ops.append(("line", (cx - 3, cy - 4, cx + 1, cy), DIM))
                ops.append(("line", (cx + 1, cy, cx - 3, cy + 4), DIM))
                self.body_hits.append(((PAD - 8, y, CW - PAD + 8, y + rh), it["act"]))
            y += rh
        return y + 8

    def _chat(self, ops, b, y, inner):
        for tm, who, text in b["items"]:
            if who == "Tool":
                ops.append(("text", PAD, y, ellipsize("→ " + text, 11, 400, inner), 11, 400, DIM, "la"))
                y += 20
                continue
            col = WHO.get(who, SUB)
            ops.append(("text", PAD, y, who, 12, 600, col, "la"))
            ops.append(("text", PAD + tlen(who, 12, 600) + 8, y + 1, tm, 11, 400, DIM, "la"))
            y += 19
            for ln in wrap(text, 13, 400, inner, 12):
                ops.append(("text", PAD, y, ln, 13, 400, SOFT, "la"))
                y += 19
            y += 10
        return y

    def _empty(self, ops, b, y, inner):
        for ln in wrap(b["text"], 12.5, 400, inner - 20):
            ops.append(("text", CW / 2, y + 18, ln, 12.5, 400, SUB, "ma"))
            y += 19
        return y + 36


def paint(ops: list, h: int, y0: float = 0) -> Image.Image:
    """Paint the ops that fall inside [y0, y0+h) into a CW x h RGBA image (painted at 2x, scaled down)."""
    img = Image.new("RGBA", (CW * S, max(1, int(h)) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    top, bottom = y0 - 40, y0 + h + 40
    for op in ops:
        kind = op[0]
        if kind == "text":
            _, x, y, text, size, weight, col, anchor = op
            if top <= y <= bottom:
                d.text((x * S, (y - y0) * S), text, font=font(size, weight), fill=col, anchor=anchor)
        else:
            box = op[1]
            if box[3] < top or box[1] > bottom:
                continue
            bb = (box[0] * S, (box[1] - y0) * S, box[2] * S, (box[3] - y0) * S)
            if kind == "line":
                d.line(bb, fill=op[2], width=S)
            elif kind == "ellipse":
                d.ellipse(bb, fill=op[2])
            elif kind == "rect":
                d.rounded_rectangle(bb, radius=op[2] * S, fill=op[3], outline=op[4], width=S if op[4] else 0)
    return img.reduce(S) if S > 1 else img
