"""Only forward mic audio while someone is talking (saves most audio tokens)."""
from __future__ import annotations

from collections import deque


class SpeechGate:
    def __init__(self, threshold: float = 0.018, preroll: int = 6, hang: int = 16,
                 adapt: bool = False, ratio: float = 2.5):
        self.base = threshold           # RMS level counted as speech in a quiet room
        self.adapt = adapt              # track steady background sound (music, fans)
        self.ratio = ratio              # speech must be this much louder than background
        self.floor = 0.0
        self.preroll = deque(maxlen=preroll)  # chunks kept from just before speech
        self.hang = hang                # chunks to keep sending after speech stops
        self._left = 0
        self._ended = False
        self._open_for = 0

    @property
    def threshold(self) -> float:
        return max(self.base, self.floor * self.ratio)

    def feed(self, chunk: bytes, level: float) -> list[bytes]:
        if self.adapt:
            # Rise slowly (much slower while a sentence is open, so your own voice
            # doesn't cut itself off), fall fast: only steady sound raises the bar.
            self._open_for = self._open_for + 1 if self._left else 0
            rising = level > self.floor
            if rising and self._left and self._open_for < 160:  # <8 s open: likely a sentence
                k = 0.0
            else:
                k = 0.03 if rising else 0.2
            self.floor += (level - self.floor) * k
        if level >= self.threshold:
            out = list(self.preroll) + [chunk] if self._left == 0 else [chunk]
            self.preroll.clear()
            self._left = self.hang
            return out
        if self._left > 0:
            self._left -= 1
            if self._left == 0:
                self._ended = True
            return [chunk]
        self.preroll.append(chunk)
        return []

    @property
    def open(self) -> bool:
        """True while a sentence is being sent."""
        return self._left > 0

    def just_ended(self) -> bool:
        ended, self._ended = self._ended, False
        return ended
