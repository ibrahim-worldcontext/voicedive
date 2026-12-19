"""Skydive-style floating widget: a per-pixel-alpha layered window (soft edges + glow).

Everything is drawn with numpy/Pillow into an RGBA buffer and pushed with
UpdateLayeredWindow, so fully transparent pixels are see-through and click-through.
"""
from __future__ import annotations

import ctypes
import os
import math
import queue
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from panel import PH, PW

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# ---------- Win32 plumbing ----------
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEX(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM),
                ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt", wintypes.POINT)]


user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       wintypes.DWORD, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
user32.LoadCursorW.restype = wintypes.HANDLE
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x8, 0x80, 0x08000000
WM_DESTROY, WM_TIMER, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE = 0x0002, 0x0113, 0x0201, 0x0202, 0x0200
WM_NCLBUTTONDOWN, HTCAPTION, WM_MOUSEACTIVATE, MA_NOACTIVATE, WM_CLOSE = 0x00A1, 2, 0x0021, 3, 0x0010
WM_SETCURSOR = 0x0020

# ---------- look ----------
W, H = 440, 176
PANEL_GAP = 4
HT = 176 + 4 + 318 + 4      # tall enough for the detail panel (only drawn when open)
CX, CY = W // 2, 70          # cloud centre
R = 27.0                      # cloud radius
PETALS = 7
INTER = Path(__file__).resolve().parent / "fonts" / "InterVariable.ttf"
FONT_PATH = INTER if INTER.exists() else Path(r"C:\Windows\Fonts\SegUIVar.ttf")
FONT_FALLBACK = Path(r"C:\Windows\Fonts\seguisb.ttf")

PALETTES = {  # highlight, body, rim, glow
    "listening":  ((255, 232, 240), (236, 52, 92), (120, 10, 40), (255, 60, 100)),
    "speaking":   ((255, 238, 244), (250, 66, 110), (140, 12, 48), (255, 80, 120)),
    "working":    ((255, 232, 240), (226, 48, 100), (120, 10, 40), (255, 60, 110)),
    "connecting": ((236, 240, 247), (180, 194, 216), (120, 138, 170), (140, 160, 196)),
    "error":      ((255, 242, 243), (255, 176, 184), (226, 82, 95), (255, 120, 135)),
    "muted":      ((236, 238, 242), (184, 189, 199), (122, 128, 142), (140, 146, 158)),
    "idle":       ((236, 228, 255), (150, 110, 255), (60, 20, 140), (130, 90, 255)),
}
WORDS = {"connecting": "Connecting", "listening": "Listening", "speaking": "Speaking",
         "working": "Working", "error": "Reconnecting", "muted": "Muted",
         "idle": "Idle — click the cloud to wake me"}


def _font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(str(FONT_PATH), size)
        try:
            axes = f.get_variation_axes()
            f.set_variation_by_axes([weight if "eight" in str(a.get("name", "")) else a.get("default", 14)
                                     for a in axes])
        except Exception:  # noqa: BLE001
            pass
        return f
    except OSError:
        return ImageFont.truetype(str(FONT_FALLBACK), size)


# pixel grid for the cloud (only the area around it, for speed)
_GX0, _GY0, _GS = int(CX - 72), int(CY - 66), 144
_yy, _xx = np.mgrid[_GY0:_GY0 + 132, _GX0:_GX0 + _GS].astype(np.float32) + 0.5
_CIRCLES = [(CX, CY, R * 0.78)] + [
    (CX + math.cos(-math.pi / 2 + i * 2 * math.pi / PETALS) * R * 0.56,
     CY + math.sin(-math.pi / 2 + i * 2 * math.pi / PETALS) * R * 0.56, R * 0.42) for i in range(PETALS)]


def _cloud_sdf(scale: float, rot: float = 0.0, wobble=None, sx: float = 1.0, sy: float = 1.0) -> np.ndarray:
    """Distance field of the cloud: a centre disc + PETALS discs, each petal free to morph
    (wobble[i] grows/shrinks it and pushes it out), the ring rotated by rot, squashed by sx/sy."""
    k = 1.3  # smooth-union softness (lower = more defined petals)
    x = (_xx - CX) / sx
    y = (_yy - CY) / sy
    acc = np.exp(-(np.hypot(x, y) - R * 0.78 * scale) / k)
    for i in range(PETALS):
        w = 0.0 if wobble is None else wobble[i]
        a = -math.pi / 2 + rot + i * 2 * math.pi / PETALS
        d = R * 0.56 * scale * (1 + 0.6 * w)
        r = R * 0.42 * scale * (1 + w)
        acc += np.exp(-(np.hypot(x - math.cos(a) * d, y - math.sin(a) * d) - r) / k)
    return -k * np.log(acc + 1e-9)


def _rot3(yaw: float, pitch: float, roll: float) -> np.ndarray:
    cy, sy, cp, sp, cr, sr = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], np.float32)
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], np.float32)
    Rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]], np.float32)
    return Rz @ Rx @ Ry


def _cloud3d(scale: float, yaw: float, pitch: float, roll: float, wobble) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A real 3D cloud: a centre sphere + a ring of PETALS spheres, rotated in 3D and projected.
    Returns (2D distance field for the silhouette/glow, blended surface normals (H,W,3), depth 0..1)."""
    M = _rot3(yaw, pitch, roll)
    spheres = [(np.zeros(3, np.float32), R * 0.74 * scale)]
    for i in range(PETALS):
        w = wobble[i]
        a = i * 2 * math.pi / PETALS
        d = R * 0.52 * scale * (1 + 0.6 * w)
        bump = 0.0
        spheres.append((np.array([math.cos(a) * d, math.sin(a) * d, bump], np.float32), R * 0.42 * scale * (1 + w)))
    k, kz = 1.3, 2.5
    acc = np.zeros_like(_xx)
    wsum = np.zeros_like(_xx)
    nsum = np.zeros(_xx.shape + (3,), np.float32)
    zsum = np.zeros_like(_xx)
    for c, r in spheres:
        px, py, pz = M @ c
        dx, dy = _xx - (CX + px), _yy - (CY + py)
        rr = np.hypot(dx, dy)
        acc += np.exp(-(rr - r) / k)
        inside = np.clip(1 - (dx * dx + dy * dy) / (r * r), 0.02, 1)
        dz = np.sqrt(inside)                                  # sphere surface height (unit)
        zsurf = pz + dz * r
        wgt = np.exp(-np.maximum(rr - r, 0) / 3.0) * np.exp((zsurf - R) / 6.0)
        n = np.stack([dx / r, dy / r, dz], -1)
        nsum += n * wgt[..., None]
        wsum += wgt
        zsum += zsurf * wgt
    sdf = -k * np.log(acc + 1e-9)
    nrm = nsum / np.maximum(wsum, 1e-9)[..., None]
    nrm /= np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-6)
    depth = np.clip((zsum / np.maximum(wsum, 1e-9)) / (R * 1.2 * scale) * 0.5 + 0.5, 0, 1)
    return sdf, nrm, depth, M


_LIGHT = np.array([-0.45, -0.62, 0.64], np.float32) / np.linalg.norm([-0.45, -0.62, 0.64])
_HALF = (_LIGHT + np.array([0, 0, 1], np.float32)) / np.linalg.norm(_LIGHT + np.array([0, 0, 1], np.float32))


ORB_R = 31.0      # orb radius (px) at scale 1 (numpy fallback)
GPU_R = 34.0      # orb radius (px) with the GPU renderer
OPAL_PX = 100     # the Opal blob's frame size (px); its glass is about two thirds of that
GPU_STATES = {    # shader look per state (glided between)
    "listening": dict(cDeep=(0.35, 0.12, 0.95), cLight=(0.35, 0.75, 1.0), cRim=(0.55, 0.45, 1.0),
                      cGlow=(0.45, 0.35, 1.0), plasma=0.8, membrane=1.0, swirl=0.0, frost=0.0, rimI=0.8,
                      glowI=0.55, wave=0.0),
    "speaking": dict(cDeep=(0.95, 0.12, 0.55), cLight=(1.0, 0.45, 0.25), cRim=(1.0, 0.30, 0.75),
                     cGlow=(1.0, 0.25, 0.65), plasma=1.5, membrane=0.5, swirl=0.0, frost=0.0, rimI=1.2,
                     glowI=0.9, wave=0.8),
    "working": dict(cDeep=(0.10, 0.30, 1.0), cLight=(0.2, 1.0, 0.7), cRim=(0.3, 0.75, 1.0),
                    cGlow=(0.2, 0.6, 1.0), plasma=1.0, membrane=0.3, swirl=1.0, frost=0.0, rimI=0.9,
                    glowI=0.7, wave=0.0),
    "connecting": dict(cDeep=(0.3, 0.32, 0.5), cLight=(0.5, 0.55, 0.7), cRim=(0.5, 0.55, 0.8),
                       cGlow=(0.4, 0.45, 0.7), plasma=0.4, membrane=0.6, swirl=0.0, frost=0.3, rimI=0.5,
                       glowI=0.35, wave=0.0),
    "idle": dict(cDeep=(0.55, 0.58, 0.85), cLight=(0.80, 0.85, 1.0), cRim=(0.80, 0.82, 1.0),
                 cGlow=(0.7, 0.72, 0.95), plasma=0.35, membrane=0.8, swirl=0.0, frost=0.8, rimI=0.5,
                 glowI=0.35, wave=0.0),
    "muted": dict(cDeep=(0.25, 0.25, 0.28), cLight=(0.45, 0.45, 0.5), cRim=(0.5, 0.5, 0.55),
                  cGlow=(0.3, 0.3, 0.33), plasma=0.1, membrane=0.6, swirl=0.0, frost=0.6, rimI=0.3,
                  glowI=0.15, wave=0.0),
    "error": dict(cDeep=(0.9, 0.05, 0.1), cLight=(1.0, 0.4, 0.3), cRim=(1.0, 0.2, 0.25),
                  cGlow=(1.0, 0.15, 0.2), plasma=1.0, membrane=0.4, swirl=0.0, frost=0.0, rimI=1.0,
                  glowI=0.8, wave=0.5),
}
CORE = {   # (deep liquid, light liquid) per state
    "listening": ((52, 36, 170), (222, 236, 255)), "speaking": ((112, 30, 196), (255, 222, 244)),
    "working": ((30, 56, 190), (196, 242, 255)), "connecting": ((70, 80, 120), (200, 210, 225)),
    "idle": ((140, 146, 196), (240, 242, 250)), "muted": ((64, 64, 72), (170, 170, 176)),
    "error": ((150, 20, 40), (255, 210, 214)),
}
NEON = {"listening": (150, 120, 255), "speaking": (255, 70, 190), "working": (90, 170, 255),
        "connecting": (150, 160, 200), "idle": (200, 210, 255), "muted": (150, 150, 160), "error": (255, 60, 70)}
GLASS = (18, 9, 16)                # smoked glass body
# Ultron's own thin-film spectrum: crimson -> magenta -> violet -> ice -> ember (not a full rainbow)
_IRID = np.array([(255, 40, 80), (255, 64, 196), (150, 86, 255), (110, 200, 255), (255, 140, 96), (255, 40, 80)],
                 np.float32)
IRID_SHIFT = {"idle": 0.42, "connecting": 0.55, "error": 0.0}          # cooler spectrum when idle
EMBER = {"listening": (214, 56, 74), "speaking": (240, 76, 92), "working": (200, 70, 130),
         "idle": (110, 120, 230), "connecting": (120, 140, 190), "error": (230, 40, 50), "muted": (60, 60, 66)}
_HOLO = np.array([(110, 214, 255), (186, 156, 255), (255, 140, 212), (255, 232, 130), (132, 244, 204),
                  (110, 214, 255)], np.float32)                 # ice, lilac, rose, butter, mint
HOLO_COOL = {"idle": 0.35, "connecting": 0.2}


def _bilinear(img: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
    h, w = img.shape
    sx = np.clip(sx, 0, w - 1.001)
    sy = np.clip(sy, 0, h - 1.001)
    x0, y0 = sx.astype(int), sy.astype(int)
    fx, fy = sx - x0, sy - y0
    a, b = img[y0, x0], img[y0, x0 + 1]
    c, d = img[y0 + 1, x0], img[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _holo(h, cool: float = 0.0, grey: bool = False) -> np.ndarray:
    """Pastel holographic colour for 0..1; 'cool' leans it towards ice/lilac."""
    t = (h % 1.0) * (len(_HOLO) - 1)
    i = np.floor(t).astype(int)
    f = (t - i)[..., None]
    c = _HOLO[i] * (1 - f) + _HOLO[np.minimum(i + 1, len(_HOLO) - 1)] * f
    if cool:
        c = c * (1 - cool) + np.array((170, 200, 255), np.float32) * cool
    if grey:
        c = c * 0.1 + c.mean(axis=-1, keepdims=True) * 0.9
    return c


MEMBRANES = [(0.80, 0.45, 0.40, 2.4, 0.9, 0.0), (-0.30, 0.85, 0.42, 2.0, -0.7, 2.1),
             (0.40, -0.30, 0.86, 2.8, 0.5, 4.2)]


def _irid(h: np.ndarray, grey: bool = False) -> np.ndarray:
    """Map 0..1 to Ultron's iridescent spectrum."""
    t = (h % 1.0) * (len(_IRID) - 1)
    i = np.floor(t).astype(int)
    f = (t - i)[..., None]
    c = _IRID[i] * (1 - f) + _IRID[np.minimum(i + 1, len(_IRID) - 1)] * f
    if grey:
        g = c.mean(axis=-1, keepdims=True)
        c = c * 0.15 + g * 0.85
    return c
# Cool tint that drifts across the orb for each state (body colour comes from PALETTES).
ORB_TINT = {
    "listening": (120, 70, 255), "speaking": (140, 80, 255), "working": (90, 110, 255),
    "connecting": (150, 170, 215), "idle": (80, 170, 255), "muted": (150, 155, 172), "error": (255, 150, 160),
}
# Ribbon planes: (axis x, y, z, warp frequency, speed, phase)
RIBBONS = [(0.80, 0.45, 0.40, 2.6, 0.9, 0.0), (-0.30, 0.85, 0.42, 2.2, -0.7, 2.1)]


# Spin speed (rad/s) and resting size for each state. Voice adds size and a little speed.
SPIN = {
    "listening": (0.35, 1.00), "speaking": (0.70, 1.00), "working": (2.20, 0.97),
    "connecting": (1.20, 0.94), "idle": (0.12, 0.90), "muted": (0.04, 0.90), "error": (0.0, 0.93),
}


# How the cloud moves in each state: rotation speed (rad/s), petal morph amount, morph speed,
# base scale, breathing amount, breathing speed, squash amount.
MOTION = {
    "listening":  (0.30, 0.06, 1.4, 1.00, 0.03, 1.7, 0.00),
    "speaking":   (0.55, 0.10, 3.2, 1.03, 0.04, 2.6, 0.03),
    "working":    (2.40, 0.12, 6.0, 0.97, 0.04, 5.0, 0.06),
    "connecting": (1.00, 0.05, 2.0, 0.95, 0.03, 2.0, 0.00),
    "idle":       (0.18, 0.14, 0.7, 1.00, 0.06, 0.9, 0.02),
    "muted":      (0.05, 0.02, 0.5, 0.92, 0.01, 1.0, 0.00),
    "error":      (0.10, 0.08, 9.0, 0.95, 0.02, 7.0, 0.04),
}


_DIST_C = np.hypot(_xx - CX, _yy - CY)
_ANG_C = np.arctan2(_yy - CY, _xx - CX)
_FADE = np.clip((62 - _DIST_C) / 18, 0, 1) ** 2   # glow fades out before the grid edge


def _glyph_mask(scale: float, tilt: float) -> np.ndarray:
    """Anti-aliased pointer glyph mask the size of the cloud grid."""
    ss = 4
    img = Image.new("L", (_GS * ss, 132 * ss), 0)
    d = ImageDraw.Draw(img)
    s = 10.5 * scale * ss
    ox, oy = (CX - _GX0) * ss, (CY - _GY0 + 1) * ss
    pts = [(-0.55, -0.8), (0.95, 0.0), (-0.55, 0.8), (-0.28, 0.0)]
    ca, sa = math.cos(tilt), math.sin(tilt)
    poly = [(ox + (x * ca - y * sa) * s, oy + (x * sa + y * ca) * s) for x, y in pts]
    d.polygon(poly, fill=255, outline=255, width=ss * 2)
    img = img.filter(ImageFilter.GaussianBlur(ss * 0.5))
    return np.asarray(img.resize((_GS, 132), Image.LANCZOS), dtype=np.float32) / 255.0


class EdgeGlow:
    """A click-through glow around the edges of the whole screen while VoiceDive works."""
    PAD = 0

    def __init__(self, hinst):
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | 0x20,  # 0x20 = click-through
            "VoiceDiveOverlay", "VoiceDive glow", WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
        self.memdc = gdi32.CreateCompatibleDC(None)
        self.bmp = None
        self.rect = None
        self.alpha = 0.0
        self.visible = False
        self.t = 0.0

    def _build(self, w: int, h: int) -> None:
        P, k = self.PAD, 3            # draw at 1/3 size, then scale up (the glow is soft anyway)
        W2, H2 = w + 2 * P, h + 2 * P
        ws, hs, ps = W2 // k + 1, H2 // k + 1, P / k
        yy, xx = np.mgrid[0:hs, 0:ws].astype(np.float32) + 0.5
        iw, ih = w / k, h / k
        dx = np.maximum(np.maximum(ps - xx, xx - (ps + iw)), 0)
        dy = np.maximum(np.maximum(ps - yy, yy - (ps + ih)), 0)
        outside = np.hypot(dx, dy)
        inside = np.minimum(np.minimum(xx - ps, (ps + iw) - xx), np.minimum(yy - ps, (ps + ih) - yy))
        d = np.maximum(inside, 0)
        alpha = np.clip(np.exp(-d / (16.0 / k)) * 0.85 + np.exp(-d / (55.0 / k)) * 0.25, 0, 1)
        ang = np.arctan2(yy - hs / 2, xx - ws / 2)
        t1 = (np.sin(ang) + 1) / 2
        t2 = (np.cos(ang * 2) + 1) / 2
        r = np.full_like(t1, 255)
        g = 30 + 70 * t1 * (1 - t2)
        bl = 40 + 30 * t2
        small = np.empty((hs, ws, 4), np.uint8)
        small[..., 0] = bl * alpha                      # premultiplied BGRA
        small[..., 1] = g * alpha
        small[..., 2] = r * alpha
        small[..., 3] = alpha * 255
        bgra = np.ascontiguousarray(np.asarray(
            Image.fromarray(small, "RGBA").resize((W2, H2), Image.BILINEAR)))
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=W2, biHeight=-H2,
                               biPlanes=1, biBitCount=32, biCompression=0)
        bits = ctypes.c_void_p()
        bmp = gdi32.CreateDIBSection(self.memdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, bgra.ctypes.data, W2 * H2 * 4)
        old = gdi32.SelectObject(self.memdc, bmp)
        if self.bmp:
            gdi32.DeleteObject(self.bmp)
        self.bmp, self.size = bmp, (W2, H2)

    def update(self, rect, want: bool, dt: float) -> None:
        self.t += dt
        self.alpha += ((1.0 if want and rect else 0.0) - self.alpha) * min(1, dt * 7)
        if want and rect:
            if rect != self.rect:
                self.rect = rect
                self._build(rect[2] - rect[0], rect[3] - rect[1])
        if self.alpha < 0.02 or not self.rect:
            if self.visible:
                user32.ShowWindow(self.hwnd, 0)
                self.visible = False
            return
        pulse = 0.78 + 0.22 * math.sin(self.t * 3.2)
        l, t = self.rect[0] - self.PAD, self.rect[1] - self.PAD
        pos, size, src = wintypes.POINT(l, t), wintypes.SIZE(*self.size), wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, int(255 * self.alpha * pulse), 1)
        user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self.memdc,
                                   ctypes.byref(src), 0, ctypes.byref(blend), 2)
        if not self.visible:
            user32.ShowWindow(self.hwnd, 4)
            self.visible = True


def _screen_rect():
    """The whole primary screen (taskbar included)."""
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def _window_rect(hwnd):
    """Visible bounds of a window (without the invisible resize border)."""
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
            return None
    if r.right - r.left < 50 or r.bottom - r.top < 50:
        return None
    return (r.left, r.top, r.right, r.bottom)


class Overlay:
    """Native widget. Call run() on the main thread; feed events through emit()."""

    def __init__(self, on_mute, on_quit, on_wake=None, on_unmute_mic=None):
        self.on_mute, self.on_quit, self.on_wake = on_mute, on_quit, on_wake
        self.on_unmute_mic = on_unmute_mic
        self.winmic_muted = False
        self.cards = None                     # floating widget cards (cards.py), made in run()
        self.idle = False
        self.activity = ""
        self.q: queue.Queue = queue.Queue()
        self.state, self.muted = "connecting", False
        self.user = self.ai = self.uS = self.aS = 0.0
        self.t, self.spin = 0.0, 0.0
        self.pal = np.array(PALETTES["connecting"], dtype=np.float32)
        self.caption: tuple[list, float] | None = None   # (segments, until)
        self.waves: list[list[float]] = []
        self.motion = np.array(MOTION["connecting"], np.float32)
        self.spin_v, self.size, self.size_v = 0.0, 0.94, 0.0
        self.boost, self.flow_t = 0.0, 0.0
        self.tint = np.array(ORB_TINT["connecting"], np.float32)
        self.ember_c = np.array(EMBER["connecting"], np.float32)
        self.core_a = np.array(CORE["connecting"][0], np.float32)
        self.core_b = np.array(CORE["connecting"][1], np.float32)
        self.ring_a = 0.0
        self._bg = None
        self._blur = None
        self._night, self._night_checked = False, 0.0
        self._rounds, self._max_rounds, self._crew_busy = [], 10, False
        from panel import Panel
        self.panel, self.panel_open, self.panel_a, self.panel_rect = Panel(), False, 0.0, (0, 0, 0, 0)
        self._frost, self._frost_t = None, 0.0
        self._gpu, self._gpu_failed, self._gp = None, False, {}
        self._opal = None
        self._panel_cache = None
        self._sct = None
        self._capture_ok = False
        self.label_a = 1.0
        self._hover_t = 0.0
        self._state_t = 0.0
        self._last_v = None
        self.rot = 0.0
        self.morph_t = 0.0
        self._wave_t = 0.0
        self._pill_cache: tuple | None = None
        self._glyph_cache: dict = {}
        self.font = _font(13, 600)
        self.font_dim = _font(13, 500)
        self.hwnd = None
        self._down = None
        self._dragging = False
        self.close_rect = (0, 0, 0, 0)
        self.glow: EdgeGlow | None = None
        self._glow_target = None
        self._work_until = 0.0
        self.pill_rect = (0, 0, 0, 0)

    # ----- thread-safe input -----
    def emit(self, event: str, data: dict | None = None) -> None:
        self.q.put((event, data or {}))

    # ----- events -----
    def _handle(self, ev: str, d: dict) -> None:
        now = time.monotonic()
        if ev == "level":
            if d["who"] == "user":
                self.user = d["v"]
            else:
                self.ai = d["v"]
        elif ev == "state":
            self.state = d["value"]
        elif ev == "muted":
            self.muted = d["value"]
            self.caption = None
        elif ev == "widget" and self.cards:
            self.cards.open(d.get("kind", "crew"), d.get("target"))
        elif ev == "widgets_close" and self.cards:
            self.cards.close_all()
        elif ev == "winmic":
            self.winmic_muted = d["muted"]
            self.caption = None
        elif ev == "you":
            self.caption = ([("q", d["text"])], now + (4.5 if d.get("final") else 2.5))
        elif ev == "action":
            if d["status"] == "running":
                self.caption = ([("dim", d["summary"] + "…")], now + 8)
            else:
                ok = d["status"] == "ok"
                self.caption = ([("ok" if ok else "bad", "✓ " if ok else "✕ "), ("txt", d["summary"])], now + 4.5)
        elif ev == "idle":
            self.idle = d["value"]
            self.caption = None
            if not self.idle:
                self.activity = ""
        elif ev == "activity":
            self.activity = d["text"]
        elif ev == "toast":
            self.caption = ([("dim", d["text"])], now + 3.5)
        elif ev == "error":
            self.state = "error"
            self.caption = ([("bad", d["text"])], now + 15)
        elif ev == "quit":
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    def _grab_bg(self) -> None:
        """What's on screen behind the widget (the widget itself is excluded from captures)."""
        if not self._capture_ok:
            return
        try:
            if self._sct is None:
                import mss
                self._sct = mss.mss()
            r = wintypes.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            hh = HT if self.panel_a > 0.01 else H
            g = self._sct.grab({"left": r.left, "top": r.top, "width": W, "height": hh})
            a = np.frombuffer(g.bgra, np.uint8).reshape(hh, W, 4)
            self._bg = a[..., 2::-1].astype(np.float32)
            self._blur = None
        except Exception:  # noqa: BLE001
            self._bg = None

    def _bg_grid(self, frosted: bool):
        if self._bg is None:
            return None
        grid = self._bg[_GY0:_GY0 + 132, _GX0:_GX0 + _GS]
        if not frosted:
            return grid
        if self._blur is None:
            img = Image.fromarray(grid.astype(np.uint8)).filter(ImageFilter.GaussianBlur(5))
            self._blur = np.asarray(img, np.float32)
        return self._blur

    def vstate(self) -> str:
        if self.idle:
            return "idle"
        return "muted" if (self.muted or self.winmic_muted) else self.state

    # ----- drawing -----
    def _segments(self) -> list:
        """Returns the coloured text pieces shown in the label."""
        if self.caption and time.monotonic() < self.caption[1]:
            return self.caption[0]
        self.caption = None
        if self.winmic_muted:
            return [("bad", "Mic muted in Windows"), ("dim", " · click to unmute")]
        if self.idle:
            return [("q", "Idle · "), ("dim", self.activity or "studying…")]
        if self._night_on() and self.activity:
            return [("q", "Night shift · "), ("dim", self.activity.replace("UI night ", ""))]
        return [("txt", WORDS.get(self.vstate(), "Listening"))]

    def _night_on(self) -> bool:
        """Is the UI night shift running? (checked every few seconds, not every frame)"""
        now = time.monotonic()
        if now - self._night_checked > 3:
            self._night_checked = now
            try:
                import crew
                import uinight
                self._night = uinight.active()
                st = uinight._load()
                self._rounds, self._max_rounds = st.get("rounds", []), uinight.MAX_ROUNDS
                self._crew_busy = bool(crew._running)
            except Exception:  # noqa: BLE001
                self._night = False
        return self._night

    # ---------- Opal (the Boss's own blob, pre-rendered per state; preferred when available) ----------
    def _opal_ready(self, v: str) -> bool:
        if self._opal is None and os.environ.get("VOICEDIVE_OPAL", "1") != "0":
            from opal import Opal
            self._opal = Opal(OPAL_PX)
        return bool(self._opal and self._opal.ok and self._opal.ready(v))

    def _opal_orb(self, scale: float, lvl: float, v: str):
        # live voice on top of the loop: a gentle swell (listening) or pulse (speaking)
        live = 1.0 + (lvl * 0.10 if v in ("listening", "speaking") else 0.0)
        img = self._opal.frame(v, self.t, scale * live, canvas=132)   # room to grow: no hard edge
        col = np.empty((132, _GS, 3), np.float32)
        col[:] = (20, 20, 26)
        cover = np.zeros((132, _GS), np.float32)
        col[:, 6:138] = img[..., :3]
        cover[:, 6:138] = img[..., 3] / 255
        rad = 44.0 * OPAL_PX / 132 * scale * live         # Opal's glass fills about two thirds of the frame
        sdf = np.sqrt((_xx - CX) ** 2 + (_yy - CY) ** 2) - rad
        return col, cover, sdf, rad

    # ---------- GPU orb (real ray-traced glass + plasma; falls back to the numpy renderer) ----------
    def _gpu_ready(self) -> bool:
        if self._gpu is None and not self._gpu_failed and os.environ.get("VOICEDIVE_GPU", "1") != "0":
            try:
                from gpuorb import GpuOrb
                self._gpu = GpuOrb(132, 2)
                import logging
                logging.getLogger("voicedive").info("GPU orb on %s", self._gpu.renderer)
            except Exception:  # noqa: BLE001
                self._gpu_failed = True
        return self._gpu is not None

    def _gpu_orb(self, scale: float, lvl: float, v: str):
        target = GPU_STATES.get(v, GPU_STATES["listening"])
        for k, val in target.items():                      # glide between states
            cur = self._gp.get(k, val)
            self._gp[k] = (np.asarray(cur, np.float32) + (np.asarray(val, np.float32) - cur) * 0.08)
        yaw = self.rot
        pitch = 0.55 * math.sin(self.t * 0.31) + self.rot * 0.37
        roll = 0.35 * math.sin(self.t * 0.23 + 1.1)
        rad = GPU_R * scale
        params = dict(self._gp, t=self.t, lvl=lvl, R=rad / 66.0, rot=_rot3(yaw, pitch, roll),
                      wave=float(self._gp["wave"]) * (0.4 + lvl))
        params["plasma"] = float(self._gp["plasma"]) * (1 + lvl * 0.8)
        params["glowI"] = float(self._gp["glowI"]) * (1 + lvl * 0.6)
        bg = None
        if self._bg is not None:
            frosted = v in ("idle", "muted")
            src = self._bg_grid(frosted)                   # (132, 144) grid around the orb
            bg = src[:, 6:138]
        img = self._gpu.render(params, bg)                 # (132, 132, 4)
        col = np.empty((132, _GS, 3), np.float32)
        col[:] = (20, 20, 26)
        cover = np.zeros((132, _GS), np.float32)
        col[:, 6:138] = img[..., :3]
        cover[:, 6:138] = img[..., 3] / 255
        sdf = np.sqrt((_xx - CX) ** 2 + (_yy - CY) ** 2) - rad
        return col, cover, sdf, rad

    def _halo(self, col, cover, sdf, rad, v):
        """Detail around the orb when resting: night-shift round ticks or a study progress arc,
        plus a small satellite orbiting while a crew member is working."""
        night = self._night_on()
        self.ring_a += ((1.0 if (v == "idle" or night) else 0.0) - self.ring_a) * 0.08
        if self.ring_a < 0.01 and not self._crew_busy:
            return col, cover
        dist = sdf + rad
        layer_c = np.zeros_like(col)
        layer_a = np.zeros(col.shape[:2], np.float32)

        def add(alpha, rgb):
            nonlocal layer_c, layer_a
            alpha = np.clip(alpha, 0, 1)
            layer_c = layer_c + (np.array(rgb, np.float32) - layer_c) * alpha[..., None]
            layer_a = np.maximum(layer_a, alpha)

        R1 = rad + 8.0
        if night and self.ring_a > 0.01:
            n = max(self._max_rounds, 1)
            add(np.exp(-((dist - R1) / 0.6) ** 2) * 0.10 * self.ring_a, (200, 205, 230))   # faint track
            for i in range(n):
                a = -math.pi / 2 + i * 2 * math.pi / n
                tx, ty = CX + math.cos(a) * R1, CY + math.sin(a) * R1
                d2 = (_xx - tx) ** 2 + (_yy - ty) ** 2
                if i < len(self._rounds):
                    r = self._rounds[i]
                    res = str(r.get("result") or "")
                    if not res:                                     # running: breathing white
                        rgb, k = (255, 255, 255), 0.6 + 0.4 * math.sin(self.t * 4)
                    elif r.get("branch"):
                        rgb, k = (140, 236, 190), 1.0                # made a change to review
                    else:
                        rgb, k = (255, 130, 140), 0.8                # nothing usable
                else:
                    rgb, k = (150, 150, 175), 0.35                   # still to come
                add(np.exp(-d2 / 2.2) * k * self.ring_a, rgb)
        elif self.ring_a > 0.01:
            ring = np.exp(-((dist - R1) / 0.85) ** 2)
            if "done" in (self.activity or ""):
                seg = np.full_like(ring, 0.38)
            else:
                ang = (np.arctan2(_yy - CY, _xx - CX) - self.t * 2.2) % (2 * math.pi)
                seg = np.clip(1 - ang / 1.6, 0, 1) ** 1.5 + 0.10
            add(ring * seg * self.ring_a, (205, 218, 255))
        if self._crew_busy:                                         # a crew member at work: orbiting spark
            for j, lag in enumerate((0.0, 0.18, 0.36, 0.54)):
                a = self.t * 1.7 - lag
                tx, ty = CX + math.cos(a) * (rad + 14), CY + math.sin(a) * (rad + 14) * 0.9
                add(np.exp(-((_xx - tx) ** 2 + (_yy - ty) ** 2) / (2.4 - j * 0.4)) * (0.95 - j * 0.25),
                    (150, 220, 255))
        m = layer_a * (1 - cover)
        col = col + (layer_c - col) * m[..., None]
        return col, np.maximum(cover, layer_a * 0.95)

    def _pill(self) -> tuple[Image.Image, int, int]:
        segs = self._segments()
        key = repr(segs)
        if self._pill_cache and self._pill_cache[0] == key:
            return self._pill_cache[1:]
        colors = {"q": (207, 230, 255), "ok": (126, 226, 168), "bad": (255, 138, 149),
                  "dim": (255, 255, 255, 160), "txt": (255, 255, 255)}
        # shorten long text to fit
        maxw = 330
        texts = [t for _, t in segs]
        while sum(self.font.getlength(t) for t in texts) > maxw and len(texts[-1]) > 4:
            texts[-1] = texts[-1][:-2].rstrip() + "…" if not texts[-1].endswith("…") else texts[-1][:-2] + "…"
        tw = int(sum(self.font.getlength(t) for t in texts))
        ph, pad_l, btn = 28, 13, 18
        pw = pad_l + tw + 8 + btn + 5
        S = 3
        img = Image.new("RGBA", ((pw + 16) * S, (ph + 16) * S), (0, 0, 0, 0))
        # soft shadow
        sh = Image.new("L", img.size, 0)
        ImageDraw.Draw(sh).rounded_rectangle((8 * S, 9 * S, (8 + pw) * S, (9 + ph) * S), radius=ph // 2 * S, fill=70)
        sh = sh.filter(ImageFilter.GaussianBlur(5 * S))
        img.paste((0, 0, 0, 255), (0, 0), sh)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((8 * S, 8 * S, (8 + pw) * S, (8 + ph) * S), radius=ph // 2 * S,
                            fill=(20, 20, 24, 236), outline=(255, 255, 255, 22), width=S)
        big = _font(13 * S, 600)
        x = (8 + pad_l) * S
        for (kind, _), t in zip(segs, texts):
            d.text((x, (8 + ph / 2) * S), t, font=big, fill=colors[kind], anchor="lm")
            x += big.getlength(t)
        bx, by = (8 + pw - 5 - btn) * S, (8 + (ph - btn) / 2) * S
        d.ellipse((bx, by, bx + btn * S, by + btn * S), fill=(233, 236, 242, 255))
        c, r = (bx + btn * S / 2, by + btn * S / 2), 3.2 * S
        for sx in (1, -1):
            d.line((c[0] - r, c[1] - r * sx, c[0] + r, c[1] + r * sx), fill=(21, 22, 27, 255), width=int(1.8 * S))
        img = img.resize((pw + 16, ph + 16), Image.LANCZOS)
        self._pill_cache = (key, img, pw, ph)
        return img, pw, ph

    def _glyph(self, scale: float, tilt: float) -> np.ndarray:
        key = (round(scale, 2), round(tilt, 2))
        g = self._glyph_cache.get(key)
        if g is None:
            if len(self._glyph_cache) > 400:
                self._glyph_cache.clear()
            g = self._glyph_cache[key] = _glyph_mask(scale, tilt)
        return g

    def render(self) -> np.ndarray:
        dt = 1 / 25
        self.t += dt
        self.uS += (self.user - self.uS) * 0.35
        self.aS += (self.ai - self.aS) * 0.35
        v = self.vstate()
        self.pal += (np.array(PALETTES[v], dtype=np.float32) - self.pal) * 0.12
        self.ember_c += (np.array(EMBER.get(v, EMBER["listening"]), np.float32) - self.ember_c) * 0.08
        raw = min(1.0, self.ai * 6) if v == "speaking" else 0.0 if v == "muted" else min(1.0, self.uS * 10)
        self.boost += (raw - self.boost) * (0.7 if raw > self.boost else 0.35)    # follows each syllable
        lvl = self.boost
        self.spin += 0.09 if v == "working" else 0.03 if v == "connecting" else 0.01 + lvl * 0.02

        if lvl > 0.15 and self.t - self._wave_t > 0.28:
            self.waves.append([0.12, min(1.0, lvl * 1.4)])
            self._wave_t = self.t
        for w in self.waves:
            w[0] += 0.035
        self.waves = [w for w in self.waves if w[0] < 1]

        hi, body, rim, glow = self.pal
        # ---- motion: a solid shape, no morphing. Spin speed and size ride on damped springs,
        # so every change (state, voice) flows in with a little inertia instead of snapping. ----
        spin_target, size_target = SPIN.get(v, SPIN["listening"])
        self.spin_v += (spin_target * (1 + lvl * 0.8) - self.spin_v) * 0.035     # eased acceleration
        self.rot += self.spin_v * dt
        pump = lvl * (0.30 if v == "speaking" else 0.12)                          # big pulse when it talks
        target = size_target + pump + math.sin(self.t * 0.9) * 0.010             # slow breath + voice
        self.size_v += (target - self.size) * 0.22 - self.size_v * 0.38          # quick, springy, settles fast
        self.size += self.size_v
        scale = self.size
        wob = [0.0] * PETALS
        if self._opal_ready(v):
            col, cover, sdf, rad = self._opal_orb(scale, lvl, v)
        elif self._gpu_ready():
            col, cover, sdf, rad = self._gpu_orb(scale, lvl, v)
        else:
            # ---- Ultron's core: a glass shell around a two-tone liquid with a glossy S-shaped
            # interface (yin-yang style), neon rim when speaking, iridescent swirl when working,
            # frosted pearl when resting. The shell refracts whatever is behind it. ----
            yaw = self.rot
            pitch = 0.55 * math.sin(self.t * 0.31) + self.rot * 0.37
            roll = 0.35 * math.sin(self.t * 0.23 + 1.1)
            M = _rot3(yaw, pitch, roll)
            rad = ORB_R * scale
            x, y = (_xx - CX) / rad, (_yy - CY) / rad
            r2 = x * x + y * y
            sdf = np.sqrt(r2) * rad - rad
            cover = np.clip(0.5 - sdf / 1.1, 0, 1)
            ins = r2 < 1.02
            xi, yi, r2i = x[ins], y[ins], r2[ins]
            rr = np.sqrt(np.clip(r2i, 0, 1))
            zi = np.sqrt(np.clip(1 - r2i, 0, 1))
            fres = 1 - zi
            ft = self.flow_t
            self.flow_t += dt * (0.30 + lvl * 1.4 + (0.9 if v == "working" else 0.0))
            A, B = (np.array(c_, np.float32) for c_ in CORE.get(v, CORE["listening"]))
            self.core_a += (A - self.core_a) * 0.08
            self.core_b += (B - self.core_b) * 0.08
            A, B = self.core_a, self.core_b

            # liquid core (a slightly smaller sphere inside the shell)
            CR = 0.86
            inside = rr < CR
            zc = np.sqrt(np.clip(1 - (r2i / (CR * CR)), 0, 1))
            o = np.stack([xi / CR, yi / CR, zc], -1) @ M
            ox, oy, oz = o[:, 0], o[:, 1], o[:, 2]
            wave = (0.32 + lvl * 0.25) * np.sin(ox * 2.3 + ft * 1.1) + lvl * 0.10 * np.sin(ox * 7 - self.t * 9)
            f = oy - wave                                                # S-shaped interface between the liquids
            side = np.clip(0.5 + f / 0.06, 0, 1)[:, None]                # soft but crisp boundary
            deep = A[None, :] * (0.45 + 0.85 * np.exp(-(f ** 2) / 0.12))[:, None]       # glows near the lip
            light = B[None, :] + (_holo((oy * 0.5 + ox * 0.3 + ft * 0.03) % 1.0, 0.0, v == "muted")
                                  - B[None, :]) * 0.38                   # pearl with a holographic tint
            liquid = deep + (light - deep) * side
            liquid = liquid * (0.58 + 0.42 * zc[:, None]) * (1 - 0.22 * np.clip(yi, 0, 1))[:, None]
            lip = np.exp(-(f / 0.045) ** 2) * (0.55 + 0.45 * zc)          # glossy lip where the liquids meet
            lip_c = _holo((ox * 0.6 + ft * 0.05) % 1.0, 0.0, v == "muted")
            liquid = liquid + (np.minimum(lip_c * 0.6 + 120, 255) - liquid) * lip[:, None]
            if v == "working":                                           # iridescent fibres swirling inside
                ang = np.arctan2(oy, ox)
                fib = (0.5 + 0.5 * np.sin(ang * 7 + np.sqrt(ox * ox + oy * oy) * 16 - self.t * 5.5)) ** 18
                liquid = liquid + (_holo((ang / 6.283 + ft * 0.1) % 1.0) - liquid) * (fib * 0.45 * zc)[:, None]
            spec = np.exp(-(((xi / CR + 0.32) / 0.22) ** 2 + ((yi / CR + 0.42) / 0.12) ** 2)) * 0.35
            liquid = liquid + (255 - liquid) * spec[:, None]

            # glass shell: refracted screen behind it at the rim, iridescent skin, highlights
            bg = self._bg_grid(v in ("idle", "muted"))
            if bg is not None:
                refr = []
                for ch, disp in enumerate((1.0, 1.07, 1.14)):
                    bend = rad * 0.42 * disp * (1 - zi) ** 0.6
                    sx = CX + xi * rad * 0.55 + xi * bend - _GX0
                    sy = CY + yi * rad * 0.55 + yi * bend - _GY0
                    refr.append(_bilinear(bg[..., ch], sx, sy))
                shell = np.stack(refr, -1) * 1.05 + 8
            else:
                shell = np.empty(xi.shape + (3,), np.float32)
                shell[:] = (40, 40, 48)
            skin_h = (np.arctan2(yi, xi) / 6.283 + ft * 0.04) % 1.0
            shell = shell + (_holo(skin_h, 0.0, v == "muted") - shell) * (0.25 + 0.55 * fres ** 1.5)[:, None]
            liquid = liquid * (1 - 0.22 * side) + shell * 0.22 * side
            edge_mix = np.clip((rr - (CR - 0.03)) / 0.06, 0, 1)[:, None]  # soft seam between core and shell
            c = liquid * (1 - edge_mix) + shell * edge_mix
            # neon rim light (strong when speaking, a whisper otherwise)
            neon = np.exp(-((rr - 0.97) / 0.035) ** 2) * (0.25 + (0.9 * lvl if v == "speaking" else 0.15 * lvl))
            c = c + (np.array(NEON.get(v, NEON["listening"]), np.float32) - c) * np.clip(neon, 0, 1)[:, None]
            hl = np.exp(-(((xi + 0.30 + 0.1 * yi * yi) / 0.16) ** 2 + ((yi + 0.55) / 0.06) ** 2)) * 0.6
            c = c + (255 - c) * hl[:, None]
            if v in ("idle", "muted"):                                   # frosted pearl
                c = c * 0.55 + np.array((226, 230, 240), np.float32) * 0.45 if v == "idle" else c

            col = np.empty(x.shape + (3,), np.float32)
            col[:] = (236, 239, 246)
            col[ins] = np.clip(c, 0, 255)

        # resting / night shift detail around the orb
        col, cover = self._halo(col, cover, sdf, rad, v)
        cover = cover * (0.99 if self._bg is not None else 0.96)
        glow = np.array((214, 222, 255), np.float32)
        # glow outside the cloud
        g_alpha = (np.exp(-np.maximum(sdf, 0) / (6 + lvl * 4)) * (0.10 + lvl * 0.20) * (1 - cover)
                   * _FADE) * (0.0 if (self._gpu or self._opal) else 1.0)
        # a soft contact shadow under the orb, so it sits on the screen like an object
        sh_a = (np.exp(-(((_xx - CX) / (rad * 0.78)) ** 2 + ((_yy - (CY + rad * 1.04)) / (rad * 0.20)) ** 2))
                * 0.26 * (1 - cover) * (1 - g_alpha))
        out_a = cover + g_alpha + sh_a
        out_rgb = (col * cover[..., None] + glow * g_alpha[..., None]) / np.maximum(out_a, 1e-6)[..., None]

        frame = np.zeros((H, W, 4), np.float32)
        frame[_GY0:_GY0 + 132, _GX0:_GX0 + _GS, :3] = out_rgb
        frame[_GY0:_GY0 + 132, _GX0:_GX0 + _GS, 3] = np.clip(out_a, 0, 1) * 255

        # label pill: shown when it has something to say (captions, actions, any state other than
        # plain listening, the first seconds after a change, or while the mouse is over the widget)
        if v != self._last_v:
            self._last_v, self._state_t = v, self.t
        now = time.monotonic()
        want = (self.caption is not None or v != "listening" or self.t - self._state_t < 3.0
                or now - self._hover_t < 2.5 or (self._night_on() and bool(self.activity)) or self.panel_open)
        self.label_a += ((1.0 if want else 0.0) - self.label_a) * (0.25 if want else 0.08)
        pill, pw, ph = self._pill()
        px, py = CX - (pw + 16) // 2, int(CY + 40)
        p = np.asarray(pill, dtype=np.float32)
        hh, ww = p.shape[:2]
        dst = frame[py:py + hh, px:px + ww]
        pa = p[..., 3:4] / 255 * self.label_a
        if self._bg is not None and self.label_a > 0.01:
            behind = Image.fromarray(self._bg[py:py + hh, px:px + ww].astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(6))
            frost = np.asarray(behind, np.float32) * 0.30 + np.array((16, 16, 20), np.float32) * 0.70
            m = np.clip((p[..., 3:4] / 255 - 0.3) / 0.4, 0, 1) * self.label_a        # the pill's body
            da0 = dst[..., 3:4] / 255
            oa0 = m + da0 * (1 - m)
            dst[..., :3] = (frost * m + dst[..., :3] * da0 * (1 - m)) / np.maximum(oa0, 1e-6)
            dst[..., 3:4] = oa0 * 255
            is_fill = (p[..., 3:4] > 200) & (p[..., :3].max(axis=-1, keepdims=True) < 60)
            pa = pa * np.where(is_fill, 0.35, 1.0)                # frost shows through the fill, text stays crisp
        da = dst[..., 3:4] / 255
        oa = pa + da * (1 - pa)
        dst[..., :3] = (p[..., :3] * pa + dst[..., :3] * da * (1 - pa)) / np.maximum(oa, 1e-6)
        dst[..., 3:4] = oa * 255
        self.pill_rect = (px + 8, py + 8, px + 8 + pw, py + 8 + ph)
        self.close_rect = (px + 8 + pw - 5 - 18 - 4, py + 8, px + 8 + pw, py + 8 + ph)
        return self._with_panel(frame)

    def _with_panel(self, frame: np.ndarray) -> np.ndarray:
        """Drop-down detail panel under the label (frosted glass), when opened."""
        self.panel_a += ((1.0 if self.panel_open else 0.0) - self.panel_a) * 0.22
        if self.panel_a < 0.01:
            return frame
        self.panel.refresh(self.vstate(), self.activity, " ".join(t for _, t in self._segments()))
        img = np.asarray(self.panel.image(), np.float32)
        big = np.zeros((HT, W, 4), np.float32)
        big[:H] = frame
        px = (W - PW) // 2
        py = H + PANEL_GAP - int((1 - self.panel_a) * 12)                 # slides down as it opens
        self.panel_rect = (px, py, px + PW, py + PH)
        key = (id(self.panel._img), self._frost_t, round(self.panel_a, 2), py)
        if self._panel_cache is not None and self._panel_cache[0] == key:
            big[py:py + PH, px:px + PW] = self._panel_cache[1]           # unchanged: reuse the composite
            return big
        dst = big[py:py + PH, px:px + PW]
        pa = img[..., 3:4] / 255 * self.panel_a
        if self._bg is not None and self._bg.shape[0] >= py + PH:
            if self._frost is None or time.monotonic() - self._frost_t > 0.5 or self._frost.shape[0] != PH:
                behind = Image.fromarray(self._bg[py:py + PH, px:px + PW].astype(np.uint8)).reduce(4).filter(
                    ImageFilter.GaussianBlur(3)).resize((PW, PH), Image.BILINEAR)
                self._frost = np.asarray(behind, np.float32) * 0.28 + np.array((14, 14, 18), np.float32) * 0.72
                self._frost_t = time.monotonic()
            frost = self._frost
            shape = np.clip(img[..., 3:4] / 255 * 1.4, 0, 1) * self.panel_a
            dst[..., :3] = frost
            dst[..., 3:4] = shape * 255
            pa = pa * 0.75
        da = dst[..., 3:4] / 255
        oa = pa + da * (1 - pa)
        dst[..., :3] = (img[..., :3] * pa + dst[..., :3] * da * (1 - pa)) / np.maximum(oa, 1e-6)
        dst[..., 3:4] = oa * 255
        self._panel_cache = (key, dst.copy())
        return big

    # ----- window -----
    def _present(self, frame: np.ndarray) -> None:
        h = frame.shape[0]
        a = frame[..., 3:4] / 255.0
        bgra = np.empty((h, W, 4), np.uint8)
        bgra[..., 0] = (frame[..., 2:3] * a)[..., 0]  # premultiplied
        bgra[..., 1] = (frame[..., 1:2] * a)[..., 0]
        bgra[..., 2] = (frame[..., 0:1] * a)[..., 0]
        bgra[..., 3] = frame[..., 3]
        ctypes.memmove(self._bits, bgra.ctypes.data, W * h * 4)
        size, src = wintypes.SIZE(W, h), wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        user32.UpdateLayeredWindow(self.hwnd, None, None, ctypes.byref(size), self._memdc,
                                   ctypes.byref(src), 0, ctypes.byref(blend), 2)  # ULW_ALPHA

    def _drive_glow(self) -> None:
        if not self.glow:
            return
        now = time.monotonic()
        if self.vstate() == "working":
            self._work_until = now + 1.0
        want = now < self._work_until
        self.glow.update(_screen_rect(), want, 1 / 30)

    def _in(self, rect, x, y) -> bool:
        return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

    def _on_cloud(self, x, y) -> bool:
        return math.hypot(x - CX, y - CY) <= ORB_R * 1.1

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TIMER:
            try:
                while True:
                    self._handle(*self.q.get_nowait())
            except queue.Empty:
                pass
            self._grab_bg()
            self._present(self.render())
            self._drive_glow()
            if self.cards:
                self.cards.tick()
            return 0
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE  # never steal focus from your apps
        if msg == WM_LBUTTONDOWN:
            x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value
            self._down = (x, y)
            return 0
        if msg == WM_MOUSEMOVE:
            self._hover_t = time.monotonic()
        if msg == WM_MOUSEMOVE and self._down and (wparam & 1):
            x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short((lparam >> 16) & 0xFFFF).value
            if abs(x - self._down[0]) + abs(y - self._down[1]) > 4:
                self._down = None
                user32.ReleaseCapture()
                user32.SendMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)  # drag the widget
            return 0
        if msg == WM_LBUTTONUP:
            if self._down:
                x, y = self._down
                self._down = None
                if self._in(self.close_rect, x, y):
                    self.on_quit()
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                elif self.panel_open and self._in(self.panel_rect, x, y):
                    act = self.panel.hit(x - self.panel_rect[0], y - self.panel_rect[1])
                    if act and act.startswith("w:") and self.cards:
                        self.cards.open(act[2:])                   # a section of the panel -> its widget
                    elif act:
                        import threading as _th
                        _th.Thread(target=self.panel.run, args=(act,), daemon=True).start()
                elif self.winmic_muted and self.on_unmute_mic and (self._in(self.pill_rect, x, y) or self._on_cloud(x, y)):
                    self.on_unmute_mic()                           # the Boss's click turns the Windows mic back on
                elif self._in(self.pill_rect, x, y):
                    self.panel_open = not self.panel_open          # the label opens the detail panel
                elif self._on_cloud(x, y):
                    if self.idle and self.on_wake:
                        self.on_wake()
                    else:
                        self.on_mute()
            return 0
        if msg == WM_SETCURSOR:
            user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(32649)))  # hand
            return 1
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self) -> None:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            pass
        hinst = kernel32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSEX(cbSize=ctypes.sizeof(WNDCLASSEX), lpfnWndProc=self._proc, hInstance=hinst,
                        lpszClassName="VoiceDiveOverlay")
        user32.RegisterClassExW(ctypes.byref(wc))
        sw = user32.GetSystemMetrics(0)
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            "VoiceDiveOverlay", "VoiceDive", WS_POPUP, (sw - W) // 2, 0, W, H, None, None, hinst, None)

        try:
            self.glow = EdgeGlow(hinst)
        except Exception:  # noqa: BLE001
            self.glow = None
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # keep widget above glow
        # WDA_EXCLUDEFROMCAPTURE: the glass lens samples the screen behind it, so the widget (and the
        # edge glow) must not appear in that capture. Side effect: they don't show in screenshots.
        if os.environ.get("VOICEDIVE_LENS", "1") != "0":          # set VOICEDIVE_LENS=0 to turn the lens off
            self._capture_ok = bool(user32.SetWindowDisplayAffinity(self.hwnd, 0x11))
            if self.glow:
                user32.SetWindowDisplayAffinity(self.glow.hwnd, 0x11)
        import logging
        logging.getLogger("voicedive").info("LENS %s", "on" if self._capture_ok else "off")
        try:
            from cards import Cards
            self.cards = Cards(hinst, lens=os.environ.get("VOICEDIVE_LENS", "1") != "0")
        except Exception:  # noqa: BLE001
            logging.getLogger("voicedive").exception("widget cards unavailable")
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=W, biHeight=-HT,
                               biPlanes=1, biBitCount=32, biCompression=0)
        self._memdc = gdi32.CreateCompatibleDC(None)
        self._bits = ctypes.c_void_p()
        self._bmp = gdi32.CreateDIBSection(self._memdc, ctypes.byref(bmi), 0, ctypes.byref(self._bits), None, 0)
        gdi32.SelectObject(self._memdc, self._bmp)

        self._present(self.render())
        user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        user32.SetTimer(self.hwnd, 1, 40, None)  # 25 fps: smooth, lighter on the CPU
        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
