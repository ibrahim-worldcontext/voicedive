"""Screen frames for the voice model to look at."""
from __future__ import annotations

import io

import mss
from PIL import Image


def grab_jpeg(max_side: int = 1024, quality: int = 60) -> bytes:
    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality)
    return out.getvalue()
