"""Robotic voice effect applied on this PC to the assistant's speech (24 kHz int16 mono).

An original effect, not a copy of anyone's voice: two short metallic comb echoes, a slow
ring-modulated growl, a little low-end weight and soft saturation. Stateful, so audio can
be fed in any chunk sizes without clicks.
"""
from __future__ import annotations

import math

import numpy as np

RATE = 24000


class RobotVoice:
    def __init__(self, amount: float = 0.6, rate: int = RATE):
        self.amount = amount
        self.rate = rate
        self.d1 = int(0.0085 * rate)   # 8.5 ms comb
        self.d2 = int(0.0132 * rate)   # 13.2 ms comb
        self.hist = np.zeros(max(self.d1, self.d2), np.float32)
        self.n = 0                      # running sample index for the modulator
        self.ring_hz = 48.0
        self.lp = 0.0                   # one-pole low-pass state (for low-end weight)

    def process(self, pcm: bytes) -> bytes:
        if self.amount <= 0 or not pcm:
            return pcm
        x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
        n = len(x)
        buf = np.concatenate([self.hist, x])
        off = len(self.hist)
        k = self.amount
        y = x + 0.55 * k * buf[off - self.d1: off - self.d1 + n] + 0.4 * k * buf[off - self.d2: off - self.d2 + n]
        t = (np.arange(n) + self.n) / self.rate
        ring = np.sin(2 * math.pi * self.ring_hz * t).astype(np.float32)
        y = y * (1 - 0.35 * k) + y * ring * 0.35 * k
        # low-end weight: add a bit of low-passed signal
        a = 0.06
        low = np.empty(n, np.float32)
        s = self.lp
        for i in range(n):  # cheap: chunks are small
            s += a * (y[i] - s)
            low[i] = s
        self.lp = float(s)
        y = y + low * 0.8 * k
        y = np.tanh(y * 1.3) / 1.3 * 0.92
        self.hist = buf[-len(self.hist):].copy()
        self.n += n
        return (np.clip(y, -0.999, 0.999) * 32767).astype(np.int16).tobytes()
