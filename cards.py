"""Floating widget cards: frosted-glass windows that show widgets.py cards on screen.

Each card is its own layered window: always on top, never takes focus, draggable by its header,
scrolls with the mouse wheel, and refreshes its data on its own schedule. They run on the widget's UI
thread (Overlay calls tick() from its timer), so no extra threads touch Win32.
"""
from __future__ import annotations

import ctypes
import json
import os
import threading
import time
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import overlay as ov
import widgets as wg

M = 16                                   # room around the card for its soft shadow
RADIUS = 18
WM_MOUSEWHEEL = 0x020A
WM_LBUTTONDOWN = 0x0201
CLASS = "UltronCard"


def _round_mask(w: int, h: int, r: int) -> Image.Image:
    big = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=r * 2, fill=255)
    return big.resize((w, h), Image.LANCZOS)


_shadows: dict = {}


def _shadow(ww: int, wh: int) -> Image.Image:
    if (ww, wh) not in _shadows:
        sh = Image.new("L", (ww, wh), 0)
        ImageDraw.Draw(sh).rounded_rectangle((M, M + 5, ww - M, wh - M + 5), radius=RADIUS, fill=120)
        sh = sh.filter(ImageFilter.GaussianBlur(9))
        img = Image.new("RGBA", (ww, wh), (0, 0, 0, 0))
        img.putalpha(sh)
        _shadows[(ww, wh)] = img
    return _shadows[(ww, wh)]


def compose(lay: "wg.Layout", scroll: float, behind: Image.Image | None, cache: dict) -> Image.Image:
    """The whole card window (shadow, frosted glass, content) as an RGBA image. The text layer is cached,
    so a refresh of the frosted background alone is cheap."""
    ww, wh = wg.CW + 2 * M, int(lay.h) + 2 * M
    cw, ch = wg.CW, int(lay.h)
    if cache.get("mask_h") != ch:
        mask = _round_mask(cw, ch, RADIUS)
        cache["mask_h"], cache["mask"] = ch, mask
        cache["mask_glass"] = mask.point(lambda v: v * 250 // 255)
        cache["mask_solid"] = mask
    mask = cache["mask"]
    ck = (id(lay), round(scroll, 1))
    if cache.get("ck") != ck:
        layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        if cache.get("hk") != id(lay):
            cache["hk"], cache["header"] = id(lay), wg.paint(lay.header, lay.header_h)
            cache["footer"] = wg.paint(lay.footer, lay.footer_h) if lay.footer_h else None
        layer.alpha_composite(cache["header"], (0, 0))
        layer.alpha_composite(wg.paint(lay.body, lay.view_h, scroll), (0, int(lay.header_h)))
        if cache.get("footer") is not None:
            layer.alpha_composite(cache["footer"], (0, int(lay.header_h + lay.view_h)))
        d = ImageDraw.Draw(layer)
        if lay.body_h > lay.view_h + 1:                 # slim scroll thumb
            th = max(28, lay.view_h * lay.view_h / lay.body_h)
            ty = lay.header_h + (lay.view_h - th) * (scroll / max(1, lay.body_h - lay.view_h))
            d.rounded_rectangle((cw - 7, ty + 4, cw - 4, ty + th - 4), radius=2, fill=(255, 255, 255, 48))
        d.rounded_rectangle((0, 0, cw - 1, ch - 1), radius=RADIUS, outline=(255, 255, 255, 24), width=1)
        content = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        content.paste(layer, (0, 0), mask)               # keep it inside the rounded corners
        cache["ck"], cache["content"] = ck, content
    out = _shadow(ww, wh).copy()
    if behind is not None:                              # frosted glass: blur what's behind, then tint it
        g = behind.crop((M, M, M + cw, M + ch)).reduce(4).filter(ImageFilter.GaussianBlur(4))
        g = g.resize((cw, ch), Image.BILINEAR)
        glass = Image.blend(g, Image.new("RGB", (cw, ch), (15, 15, 19)), 0.80).convert("RGBA")
        glass.putalpha(cache["mask_glass"])
    else:
        glass = Image.new("RGBA", (cw, ch), (19, 19, 24, 0))
        glass.putalpha(cache["mask_solid"])
    out.alpha_composite(glass, (M, M))
    out.alpha_composite(cache["content"], (M, M))
    return out


class Card:
    def __init__(self, mgr: "Cards", kind: str, target: str | None, x: int, y: int):
        self.mgr, self.kind, self.target = mgr, kind, target
        self.x, self.y = x, y
        self.card, self.key, self.lay = None, None, None
        self.scroll = self.scroll_to = 0.0
        self.next_data = 0.0
        self.next_frost = 0.0
        self.behind = None
        self.cache: dict = {}
        self.dirty = True
        self.size = (0, 0)
        self.hwnd = ov.user32.CreateWindowExW(
            ov.WS_EX_LAYERED | ov.WS_EX_TOPMOST | ov.WS_EX_TOOLWINDOW | ov.WS_EX_NOACTIVATE,
            CLASS, "Ultron widget", ov.WS_POPUP, x, y, 10, 10, None, None, mgr.hinst, None)
        if mgr.lens:
            ov.user32.SetWindowDisplayAffinity(self.hwnd, 0x11)   # so the frost sees what's behind, not itself
        self.memdc = ov.gdi32.CreateCompatibleDC(None)
        self.bmp, self.bits = None, ctypes.c_void_p()
        self.shown = False

    # ----- data and drawing
    def set_target(self, target: str | None) -> None:
        self.target = target
        self.next_data = 0.0
        self.scroll = self.scroll_to = 0.0
        self.key = None

    def tick(self, now: float) -> None:
        if now >= self.next_data:
            card = wg.build(self.kind, self.target)
            self.next_data = now + float(card.get("refresh", 3.0))
            key = json.dumps(card, default=str)
            if key != self.key:
                at_bottom = self.lay is not None and self.scroll_to >= self.lay.body_h - self.lay.view_h - 4
                first = self.key is None
                self.key, self.card, self.lay = key, card, wg.Layout(card)
                self.cache.pop("hk", None)
                self.cache.pop("ck", None)
                limit = max(0.0, self.lay.body_h - self.lay.view_h)
                if card.get("stick_bottom") and (first or at_bottom):
                    self.scroll = self.scroll_to = limit
                self.scroll_to = min(self.scroll_to, limit)
                self.scroll = min(self.scroll, limit)
                self.dirty = True
        if self.mgr.capture and now >= self.next_frost:
            self.next_frost = now + 1.5
            self._grab()
            self.dirty = True
        if abs(self.scroll_to - self.scroll) > 0.5:        # eased scrolling
            self.scroll += (self.scroll_to - self.scroll) * 0.35
            self.dirty = True
        elif self.scroll != self.scroll_to:
            self.scroll = self.scroll_to
            self.dirty = True
        if self.dirty and self.lay is not None:
            self.dirty = False
            self._present(compose(self.lay, self.scroll, self.behind, self.cache))

    def _grab(self) -> None:
        if self.lay is None:
            return
        try:
            r = wintypes.RECT()
            ov.user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            ww, wh = wg.CW + 2 * M, int(self.lay.h) + 2 * M
            g = self.mgr.sct.grab({"left": r.left, "top": r.top, "width": ww, "height": wh})
            self.behind = Image.frombuffer("RGB", g.size, g.bgra, "raw", "BGRX")
        except Exception:  # noqa: BLE001
            self.behind = None

    def _present(self, img: Image.Image) -> None:
        w, h = img.size
        if (w, h) != self.size:
            bmi = ov.BITMAPINFOHEADER(biSize=ctypes.sizeof(ov.BITMAPINFOHEADER), biWidth=w, biHeight=-h,
                                      biPlanes=1, biBitCount=32, biCompression=0)
            bmp = ov.gdi32.CreateDIBSection(self.memdc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
            ov.gdi32.SelectObject(self.memdc, bmp)
            if self.bmp:
                ov.gdi32.DeleteObject(self.bmp)
            self.bmp, self.size = bmp, (w, h)
        a = np.asarray(img, np.uint16)
        bgra = np.empty((h, w, 4), np.uint8)
        al = a[..., 3]
        bgra[..., 0] = a[..., 2] * al // 255           # premultiplied
        bgra[..., 1] = a[..., 1] * al // 255
        bgra[..., 2] = a[..., 0] * al // 255
        bgra[..., 3] = al
        ctypes.memmove(self.bits, bgra.ctypes.data, w * h * 4)
        size, src = wintypes.SIZE(w, h), wintypes.POINT(0, 0)
        blend = ov.BLENDFUNCTION(0, 0, 255, 1)
        ov.user32.UpdateLayeredWindow(self.hwnd, None, None, ctypes.byref(size), self.memdc,
                                      ctypes.byref(src), 0, ctypes.byref(blend), 2)
        if not self.shown:
            ov.user32.ShowWindow(self.hwnd, 4)          # SW_SHOWNOACTIVATE
            self.shown = True

    # ----- input
    def hit(self, x: int, y: int) -> str | None:
        if self.lay is None:
            return None
        cx, cy = x - M, y - M
        lay = self.lay
        for (a, b, c, d), act in lay.header_hits:
            if a <= cx <= c and b <= cy <= d:
                return act
        by = cy - lay.header_h
        if 0 <= by <= lay.view_h:
            for (a, b, c, d), act in lay.body_hits:
                if a <= cx <= c and b <= by + self.scroll <= d:
                    return act
        fy = cy - lay.header_h - lay.view_h
        if 0 <= fy <= lay.footer_h:
            for (a, b, c, d), act in lay.footer_hits:
                if a <= cx <= c and b <= fy <= d:
                    return act
        if 0 <= cy <= lay.header_h:
            return "drag"
        return None

    def wheel(self, delta: int) -> None:
        if self.lay is None:
            return
        limit = max(0.0, self.lay.body_h - self.lay.view_h)
        self.scroll_to = max(0.0, min(limit, self.scroll_to - delta / 120 * 60))

    def destroy(self) -> None:
        ov.user32.DestroyWindow(self.hwnd)
        if self.bmp:
            ov.gdi32.DeleteObject(self.bmp)
        ov.gdi32.DeleteDC(self.memdc)


class Cards:
    """All open widget cards. Lives on the overlay's UI thread."""

    def __init__(self, hinst, lens: bool = True):
        self.hinst, self.lens = hinst, lens
        self.capture = lens
        self.cards: dict[str, Card] = {}
        self.by_hwnd: dict[int, Card] = {}
        self._proc = ov.WNDPROC(self._wndproc)
        wc = ov.WNDCLASSEX(cbSize=ctypes.sizeof(ov.WNDCLASSEX), lpfnWndProc=self._proc, hInstance=hinst,
                           lpszClassName=CLASS)
        ov.user32.RegisterClassExW(ctypes.byref(wc))
        self.sct = None
        if self.capture:
            try:
                import mss
                self.sct = mss.mss()
            except Exception:  # noqa: BLE001
                self.capture = False

    def _slot(self) -> tuple[int, int]:
        """Where a new card goes: right of the orb, then left of it, then cascading."""
        sw = ov.user32.GetSystemMetrics(0)
        ww = wg.CW + 2 * M
        slots = [(sw // 2 + 230, 4), (sw // 2 - 230 - ww, 4), (sw // 2 + 230 + ww - 20, 4),
                 (sw // 2 - 230 - 2 * ww + 20, 4)]
        taken = {(c.x, c.y) for c in self.cards.values()}
        for s in slots:
            if s not in taken and 0 <= s[0] <= sw - ww:
                return s
        n = len(self.cards)
        return (sw // 2 + 230 - 24 * n, 4 + 30 * n)

    def open(self, kind: str, target: str | None = None) -> None:
        kind, target = wg.resolve(kind, target)
        c = self.cards.get(kind)
        if c is None:
            x, y = self._slot()
            c = self.cards[kind] = Card(self, kind, target, x, y)
            self.by_hwnd[c.hwnd] = c
        else:
            c.set_target(target)
            ov.user32.SetWindowPos(c.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        c.tick(time.monotonic())

    def close(self, c: Card) -> None:
        self.cards.pop(c.kind, None)
        self.by_hwnd.pop(c.hwnd, None)
        c.destroy()

    def close_all(self) -> None:
        for c in list(self.cards.values()):
            self.close(c)

    def tick(self) -> None:
        now = time.monotonic()
        for c in list(self.cards.values()):
            try:
                c.tick(now)
            except Exception:  # noqa: BLE001
                import logging
                logging.getLogger("voicedive").exception("widget %s failed", c.kind)
                self.close(c)

    def action(self, c: Card, act: str) -> None:
        if act == "close":
            self.close(c)
        elif act.startswith("crew:"):
            c.set_target(act[5:])
        elif act.startswith("conv:"):
            c.set_target(act[5:] or None)
        elif act.startswith("open:"):
            p = act[5:]
            if p.startswith("http") or os.path.exists(p):
                threading.Thread(target=os.startfile, args=(p,), daemon=True).start()
        elif act.startswith("watch:"):
            import tools
            threading.Thread(target=tools.watch_crew, args=(act[6:],), daemon=True).start()
        elif act.startswith("panel:"):
            import panel
            threading.Thread(target=panel.Panel.run, args=(act[6:],), daemon=True).start()
            c.next_data = 0.0

    def _wndproc(self, hwnd, msg, wparam, lparam):
        c = self.by_hwnd.get(hwnd)
        if c is not None:
            if msg == ov.WM_MOUSEACTIVATE:
                return ov.MA_NOACTIVATE
            if msg == WM_LBUTTONDOWN:
                x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value
                act = c.hit(x, y)
                if act == "drag":
                    ov.user32.ReleaseCapture()
                    ov.user32.SendMessageW(hwnd, ov.WM_NCLBUTTONDOWN, ov.HTCAPTION, 0)
                    r = wintypes.RECT()
                    ov.user32.GetWindowRect(hwnd, ctypes.byref(r))
                    c.x, c.y = r.left, r.top
                    c.next_frost = 0.0
                elif act:
                    self.action(c, act)
                return 0
            if msg == WM_MOUSEWHEEL:
                c.wheel(ctypes.c_short((wparam >> 16) & 0xFFFF).value)
                return 0
        return ov.user32.DefWindowProcW(hwnd, msg, wparam, lparam)
