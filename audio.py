"""Microphone capture (16 kHz) and speaker playback (24 kHz), both int16 mono."""
from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd

MIC_RATE = 16000
SPK_RATE = 24000
MIC_BLOCK = 800  # 50 ms


def _rms(pcm: np.ndarray) -> float:
    if pcm.size == 0:
        return 0.0
    return float(np.sqrt(np.mean((pcm.astype(np.float32) / 32768.0) ** 2)))


def reset_audio_system() -> None:
    """Re-scan devices so a changed default mic/speaker is picked up."""
    try:
        sd._terminate()
        sd._initialize()
    except Exception:  # noqa: BLE001
        pass


class Mic:
    def __init__(self, on_chunk: Callable[[bytes, float], None]):
        self.on_chunk = on_chunk
        self.stream: sd.InputStream | None = None
        self.failed = False

    def _cb(self, indata, frames, t, status):
        pcm = indata[:, 0].copy()
        self.on_chunk(pcm.tobytes(), _rms(pcm))

    def _finished(self):
        self.failed = True

    def start(self) -> None:
        self.failed = False
        self.stream = sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="int16",
                                     blocksize=MIC_BLOCK, callback=self._cb,
                                     finished_callback=self._finished)
        self.stream.start()

    @property
    def healthy(self) -> bool:
        try:
            return self.stream is not None and self.stream.active and not self.failed
        except Exception:  # noqa: BLE001  (stream died with the audio system)
            return False

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.abort()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
            self.stream = None

    def restart(self) -> None:
        self.stop()
        reset_audio_system()
        self.start()


class Speaker:
    def __init__(self, on_level: Callable[[float], None] | None = None):
        self.on_level = on_level or (lambda _l: None)
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._last_audio = 0.0
        self.stream: sd.OutputStream | None = None
        self.failed = False

    def _cb(self, outdata, frames, t, status):
        need = frames * 2
        with self._lock:
            chunk = bytes(self._buf[:need])
            del self._buf[:need]
        if chunk:
            self._last_audio = time.monotonic()
        if len(chunk) < need:
            chunk += b"\x00" * (need - len(chunk))
        pcm = np.frombuffer(chunk, dtype=np.int16)
        outdata[:, 0] = pcm
        self.on_level(_rms(pcm))

    def _finished(self):
        self.failed = True

    def start(self) -> None:
        self.failed = False
        self.stream = sd.OutputStream(samplerate=SPK_RATE, channels=1, dtype="int16",
                                      blocksize=1200, callback=self._cb,
                                      finished_callback=self._finished)
        self.stream.start()

    @property
    def healthy(self) -> bool:
        try:
            return self.stream is not None and self.stream.active and not self.failed
        except Exception:  # noqa: BLE001  (stream died with the audio system)
            return False

    def play(self, pcm: bytes) -> None:
        with self._lock:
            self._buf.extend(pcm)

    def flush(self) -> None:
        with self._lock:
            self._buf.clear()

    @property
    def is_playing(self) -> bool:
        with self._lock:
            pending = len(self._buf) > 0
        return pending or (time.monotonic() - self._last_audio) < 0.35

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.abort()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
            self.stream = None

    def restart(self) -> None:
        self.stop()
        reset_audio_system()
        self.start()
