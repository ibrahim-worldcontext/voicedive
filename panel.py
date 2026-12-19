"""Detail panel that drops down when you click Ultron's label: what it's doing, the recent
conversation, the night shift (with review links), crew and usage, and a few quick actions."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HOME = Path.home() / "Documents" / "VoiceDive"
PW, PH = 380, 318                     # panel size (px)
S = 2                                 # drawn at 2x, then downscaled (crisp text)
_INTER = Path(__file__).resolve().parent / "fonts" / "InterVariable.ttf"
_FONT = _INTER if _INTER.exists() else Path(r"C:\Windows\Fonts\SegUIVar.ttf")


def _font(size: int, weight: int = 500):
    try:
        f = ImageFont.truetype(str(_FONT), size * S)
        try:
            axes = f.get_variation_axes()
            f.set_variation_by_axes([weight if "eight" in str(a.get("name", "")) else a.get("default", 14)
                                     for a in axes])
        except Exception:  # noqa: BLE001
            pass
        return f
    except OSError:
        return ImageFont.load_default()


F_CAP, F_BODY, F_TITLE, F_BTN = _font(9, 650), _font(11, 450), _font(13, 650), _font(10, 600)


def _ellipsize(d: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


class Panel:
    def __init__(self):
        self.data: dict = {}
        self._at = 0.0
        self._claude = ""
        self._claude_at = 0.0
        self.hits: list[tuple[tuple[int, int, int, int], str]] = []
        self._img = None
        self._key = None

    # ---------- data (cheap file reads, refreshed every ~1.5 s while open) ----------
    def refresh(self, state: str, activity: str, caption: str) -> None:
        now = time.monotonic()
        if now - self._at < 1.5 and self.data:
            self.data.update(state=state, activity=activity, caption=caption)
            return
        self._at = now
        conv = []
        f = HOME / "conversations" / f"{dt.date.today():%Y-%m-%d}.md"
        try:
            for line in f.read_text(encoding="utf-8").splitlines()[-40:]:
                m = re.match(r"- (\d\d:\d\d):\d\d \*\*(\w+):\*\* (.*)", line)
                if m and m.group(2) in ("Boss", "Ultron", "Tool", "Claude"):
                    conv.append((m.group(1), m.group(2), m.group(3)))
        except OSError:
            pass
        try:
            night = json.loads((HOME / "ui-night.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            night = {}
        try:
            usage = json.loads((HOME / "usage.json").read_text(encoding="utf-8")).get(dt.date.today().isoformat(), {})
        except (OSError, ValueError):
            usage = {}
        try:
            import crew
            busy = sorted(crew._running)
        except Exception:  # noqa: BLE001
            busy = []
        if now - self._claude_at > 60:                      # reading Claude's label is slow: in background
            self._claude_at = now
            threading.Thread(target=self._read_claude, daemon=True).start()
        self.data = {"state": state, "activity": activity, "caption": caption, "conv": conv[-4:],
                     "night": night, "usage": usage, "busy": busy}

    def _read_claude(self) -> None:
        try:
            import improve
            self._claude = improve.claude_usage_text().replace("Usage: ", "")
        except Exception:  # noqa: BLE001
            pass

    # ---------- drawing ----------
    def image(self) -> Image.Image:
        key = json.dumps(self.data, default=str) + self._claude
        if key == self._key and self._img is not None:
            return self._img
        self._key = key
        d0 = self.data
        img = Image.new("RGBA", (PW * S, PH * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, PW * S - 1, PH * S - 1), radius=16 * S, fill=(18, 18, 24, 214),
                            outline=(255, 255, 255, 26), width=S)
        hits: list = []
        x0, y = 16 * S, 14 * S
        inner = (PW - 32) * S
        white, dim, faint = (244, 244, 248, 255), (180, 182, 196, 255), (120, 122, 140, 255)
        accent = {"speaking": (255, 110, 200), "working": (120, 190, 255), "idle": (190, 200, 255),
                  "muted": (150, 150, 160)}.get(d0.get("state"), (160, 140, 255))

        # header
        d.ellipse((x0, y + 4 * S, x0 + 8 * S, y + 12 * S), fill=accent + (255,))
        d.text((x0 + 14 * S, y), "Ultron", font=F_TITLE, fill=white)
        d.text((x0 + 70 * S, y + 2 * S), (d0.get("state") or "").title(), font=F_BODY, fill=dim)
        d.text((PW * S - 16 * S, y + 2 * S), dt.datetime.now().strftime("%H:%M"), font=F_BODY, fill=faint, anchor="ra")
        y += 26 * S

        def section(title: str, action: str | None = None):
            nonlocal y
            d.text((x0, y), title.upper(), font=F_CAP, fill=faint)
            if action:                                      # opens the matching widget card
                cx, cy = x0 + inner - 3 * S, y + 5 * S
                d.line((cx - 3 * S, cy - 4 * S, cx + S, cy), fill=faint, width=S)
                d.line((cx + S, cy, cx - 3 * S, cy + 4 * S), fill=faint, width=S)
                hits.append(((x0 // S, y // S, (x0 + inner) // S, (y + 13 * S) // S), action))
            y += 15 * S

        def line(text: str, fill=dim, indent=0, font=F_BODY, action: str | None = None):
            nonlocal y
            t = _ellipsize(d, text, font, inner - indent)
            d.text((x0 + indent, y), t, font=font, fill=fill)
            if action:
                hits.append(((x0 // S, y // S, (x0 + inner) // S, (y + 16 * S) // S), action))
            y += 17 * S

        section("Now")
        line(d0.get("activity") or d0.get("caption") or "Listening", fill=white)
        y += 4 * S

        section("Conversation", "w:conversations")
        conv = d0.get("conv") or []
        if not conv:
            line("Nothing yet today", fill=faint)
        for tm, who, text in conv:
            col = {"Boss": white, "Ultron": (215, 200, 255, 255), "Tool": faint, "Claude": (160, 220, 255, 255)}[who]
            line(f"{tm}  {who}: {text}", fill=col)
        y += 4 * S

        n = d0.get("night") or {}
        rounds = n.get("rounds", [])
        on = bool(n.get("active")) and dt.datetime.now() < dt.datetime.fromisoformat(n.get("until", "2000-01-01"))
        section("Night shift" + (f" · until {n['until'][11:16]} · {len(rounds)} round{'s' if len(rounds) != 1 else ''}" if on else " · off"),
                "w:night")
        for r in rounds[-3:]:
            res = str(r.get("result") or "")
            colr = (255, 255, 255, 255) if not res else ((140, 236, 190, 255) if r.get("branch")
                                                         else (255, 130, 140, 255))
            cy_ = y + 8 * S                                     # status dot: white = running,
            d.ellipse((x0 + S, cy_ - 3 * S, x0 + 7 * S, cy_ + 3 * S), fill=colr)   # green = to review, red = none
            target = r.get("after") or r.get("before") or ""
            line(f"#{r.get('n')}  {r.get('title', '')}", fill=dim, indent=14 * S,
                 action=f"open:{target}" if target else None)
        if on and not rounds:
            line("Waiting for the first round…", fill=faint)
        y += 4 * S

        section("Crew & usage", "w:crew")
        busy = d0.get("busy") or []
        tok = (d0.get("usage") or {}).get("total_tokens", 0)
        line(f"Gemini CLI: {'working' if busy else 'idle'}   ·   Gemini today: {tok / 1e6:.1f}M tokens",
             action="w:crew")
        if self._claude:
            line(f"Claude: {self._claude}", fill=faint, action="w:usage")

        # buttons
        by = PH * S - 40 * S
        bx = x0
        for label, act in (("Watch crew", "watch"), ("Stop night shift" if on else "Start night shift", "night"),
                           ("Review night", "review")):
            w = int(d.textlength(label, font=F_BTN)) + 22 * S
            d.rounded_rectangle((bx, by, bx + w, by + 26 * S), radius=13 * S, fill=(255, 255, 255, 22),
                                outline=(255, 255, 255, 40), width=S)
            d.text((bx + w // 2, by + 13 * S), label, font=F_BTN, fill=white, anchor="mm")
            hits.append(((bx // S, by // S, (bx + w) // S, (by + 26 * S) // S), act))
            bx += w + 8 * S
        self.hits = hits
        self._img = img.resize((PW, PH), Image.LANCZOS)
        return self._img

    def hit(self, x: int, y: int) -> str | None:
        for (a, b, c, e), act in self.hits:
            if a <= x <= c and b <= y <= e:
                return act
        return None

    @staticmethod
    def run(action: str) -> None:
        """Carry out a click in the panel."""
        if action.startswith("open:"):
            p = action[5:]
            if p and os.path.exists(p):
                os.startfile(p)
        elif action == "watch":
            import tools
            tools.watch_crew("gemini")
        elif action == "night":
            import uinight
            if uinight.active():
                uinight.stop()
            else:
                uinight.start()
        elif action == "review":
            import uinight
            sheet = uinight.review_sheet()                 # every round: before | after, one picture
            target = sheet if sheet else HOME / "ui-night"
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            os.startfile(str(target))
