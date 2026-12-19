"""Opal: the Boss's own blob (made in Codex). Plays its per-state animation loops in the widget.

The transparent VP9 loops in assets/opal are decoded once with FFmpeg (keeping the alpha channel)
to the widget's size, cached as .npy, then played back frame by frame. Ultron's live voice level
adds a gentle size pulse on top, and state changes crossfade.
"""
from __future__ import annotations

import glob
import os
import subprocess
import threading
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parent / "assets" / "opal"
CACHE = Path.home() / "Documents" / "VoiceDive" / "opal-cache"
FPS = 30
CLIP = {"listening": "listening", "speaking": "speaking", "working": "working", "idle": "idle",
        "muted": "muted", "connecting": "idle", "error": "working"}


def _ffmpeg() -> str | None:
    found = glob.glob(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages" /
                          "Gyan.FFmpeg*" / "ffmpeg-*" / "bin" / "ffmpeg.exe"))
    if found:
        return found[0]
    from shutil import which
    return which("ffmpeg")


class Opal:
    def __init__(self, size: int = 132):
        self.size = size
        self.clips: dict[str, np.ndarray] = {}
        self.ff = _ffmpeg()
        self.ok = self.ff is not None and ASSETS.exists()
        self.prev, self.cur, self.fade = None, None, 1.0
        if self.ok:
            threading.Thread(target=self._load_all, daemon=True).start()

    def _load_all(self) -> None:
        for name in ("idle", "listening", "speaking", "working", "muted"):
            try:
                self.clips[name] = self._load(name)
            except Exception:  # noqa: BLE001
                pass

    def _load(self, name: str) -> np.ndarray:
        CACHE.mkdir(parents=True, exist_ok=True)
        src = ASSETS / f"{name}.webm"
        cache = CACHE / f"{name}-{self.size}-{int(src.stat().st_mtime)}.npy"
        if cache.exists():
            return np.load(cache)
        raw = subprocess.run([self.ff, "-hide_banner", "-loglevel", "error", "-c:v", "libvpx-vp9", "-i", str(src),
                              "-vf", f"fps={FPS},scale={self.size}:{self.size}:flags=lanczos",
                              "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                             capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, self.size, self.size, 4).copy()
        np.save(cache, frames)
        return frames

    def ready(self, state: str) -> bool:
        return CLIP.get(state, "idle") in self.clips

    def frame(self, state: str, t: float, scale: float, canvas: int | None = None) -> np.ndarray:
        """(canvas, canvas, 4) float32 straight RGBA for this moment, crossfaded and scaled.
        The loop is first placed on the bigger canvas, so growing never clips its glow at the frame's edge."""
        clip = CLIP.get(state, "idle")
        if clip != self.cur:
            self.prev, self.cur, self.fade = self.cur, clip, 0.0
        self.fade = min(1.0, self.fade + 0.09)               # ~0.45 s crossfade at 25 fps
        cur = self._pick(clip, t)
        if self.prev and self.prev in self.clips and self.fade < 1.0:
            old = self._pick(self.prev, t)
            k = self.fade
            a = cur[..., 3:4] / 255 * k + old[..., 3:4] / 255 * (1 - k)
            rgb = (cur[..., :3] * (cur[..., 3:4] / 255) * k + old[..., :3] * (old[..., 3:4] / 255) * (1 - k)) \
                / np.maximum(a, 1e-6)
            cur = np.concatenate([rgb, a * 255], -1)
        if canvas and canvas > self.size:
            pad = np.zeros((canvas, canvas, 4), np.float32)
            o = (canvas - self.size) // 2
            pad[o:o + self.size, o:o + self.size] = cur
            cur = pad
        if abs(scale - 1.0) > 0.01:
            cur = _zoom(cur, scale)
        return cur

    def _pick(self, clip: str, t: float) -> np.ndarray:
        frames = self.clips[clip]
        return frames[int(t * FPS) % len(frames)].astype(np.float32)


def _zoom(img: np.ndarray, s: float) -> np.ndarray:
    """Scale around the centre, keeping the same canvas size."""
    from PIL import Image
    n = img.shape[0]
    m = max(2, int(round(n * s)))
    a = img[..., 3:4] / 255
    pm = np.concatenate([img[..., :3] * a, img[..., 3:4]], -1).clip(0, 255).astype(np.uint8)
    big = np.asarray(Image.fromarray(pm, "RGBA").resize((m, m), Image.BILINEAR), np.float32)
    out = np.zeros((n, n, 4), np.float32)
    if m >= n:
        o = (m - n) // 2
        out = big[o:o + n, o:o + n]
    else:
        o = (n - m) // 2
        out[o:o + m, o:o + m] = big
    al = out[..., 3:4] / 255
    out[..., :3] = out[..., :3] / np.maximum(al, 1e-6)
    return out
