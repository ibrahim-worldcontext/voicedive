"""Voiceprints: who is speaking? Runs offline (WeSpeaker ResNet34, ONNX, ~30 ms per sentence).

Enroll the Boss once (~30 s of speech) -> a 256-number voiceprint saved on this PC.
Each sentence is then compared to it (cosine similarity); above THRESHOLD = the Boss.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent / "models" / "voxceleb_resnet34_LM.onnx"
VOICES = Path(os.environ.get("VOICEDIVE_VOICES") or Path.home() / "Documents" / "VoiceDive" / "voices")
RATE = 16000
THRESHOLD = 0.45          # cosine similarity needed to count as a known person
ADAPT_ABOVE = 0.62        # very confident matches slowly refresh the voiceprint (new mic/room)
GROW_BELOW = 0.80         # ...and a confident match that sounds different (mood, accent) becomes its own sample
AUTHOR_MARGIN = 0.08      # the Boss wins near-ties: a look-alike voiceprint can't steal his sentences
MIN_SECONDS = 1.0         # shorter snippets are too unreliable to judge
ENROLL_SECONDS = 30.0


# ---------- features: Kaldi-style 80-dim log-mel filterbank (what WeSpeaker expects) ----------

def _mel(f):
    return 1127.0 * np.log(1.0 + f / 700.0)


def _mel_banks(n_mels=80, n_fft=512, rate=RATE, low=20.0, high=None):
    high = high or rate / 2
    bins = n_fft // 2
    fft_mel = _mel(np.arange(bins) * rate / n_fft)
    lo, hi = _mel(low), _mel(high)
    centers = np.linspace(lo, hi, n_mels + 2)
    banks = np.zeros((n_mels, bins + 1), np.float32)
    for m in range(n_mels):
        l, c, r = centers[m], centers[m + 1], centers[m + 2]
        up = (fft_mel - l) / (c - l)
        down = (r - fft_mel) / (r - c)
        banks[m, :bins] = np.maximum(0, np.minimum(up, down))
    return banks


_BANKS = _mel_banks()
_WIN = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85   # povey window


def fbank(pcm16: np.ndarray) -> np.ndarray:
    x = pcm16.astype(np.float32)                       # int16 scale, as WeSpeaker uses
    n = 1 + (len(x) - 400) // 160
    if n < 1:
        return np.zeros((0, 80), np.float32)
    idx = np.arange(400)[None, :] + 160 * np.arange(n)[:, None]
    frames = x[idx]
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames = np.concatenate([frames[:, :1], frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1)
    frames *= _WIN
    spec = np.abs(np.fft.rfft(frames, n=512)) ** 2
    feats = np.log(np.maximum(spec @ _BANKS.T, 1.1920929e-07))
    return (feats - feats.mean(axis=0, keepdims=True)).astype(np.float32)   # mean normalisation


# ---------- model ----------

class Voiceprints:
    def __init__(self, model: Path = MODEL, store: Path = VOICES):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        self.store = Path(store)
        self._lock = threading.Lock()
        self.people: dict[str, dict] = {}
        self.last_embedding = None
        self._load()

    def embed(self, pcm16: np.ndarray) -> np.ndarray | None:
        if len(pcm16) < MIN_SECONDS * RATE:
            return None
        feats = fbank(pcm16)[None]
        with self._lock:
            e = self.sess.run(None, {"feats": feats})[0][0]
        return e / (np.linalg.norm(e) + 1e-9)

    # ----- people -----
    def _load(self) -> None:
        meta = self.store / "people.json"
        try:
            self.people = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.people = {}
        for name, p in self.people.items():
            f = self.store / f"{name}.npy"
            v = np.load(f) if f.exists() else None
            p["vecs"] = None if v is None else np.atleast_2d(v).astype(np.float32)   # one row per voice sample
            p["vec"] = None if v is None else p["vecs"][0]
            if name == "boss":
                p["role"] = "author"     # repair voiceprints saved with the wrong role

    def _save(self) -> None:
        self.store.mkdir(parents=True, exist_ok=True)
        meta = {n: {k: v for k, v in p.items() if k not in ("vec", "vecs", "updates")} for n, p in self.people.items()}
        (self.store / "people.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        for n, p in self.people.items():
            if p.get("vecs") is not None:
                np.save(self.store / f"{n}.npy", p["vecs"])

    def enroll(self, name: str, pcm16: np.ndarray, role: str) -> dict:
        """Average embeddings of 3-second windows for a stable voiceprint."""
        win = 3 * RATE
        vecs = [v for i in range(0, max(1, len(pcm16) - win + 1), win // 2)
                if (v := self.embed(pcm16[i:i + win])) is not None]
        if len(vecs) < 3:
            return {"ok": False, "summary": "Not enough clear speech to learn the voice"}
        v = np.mean(vecs, axis=0)
        v /= np.linalg.norm(v)
        if name == "boss":
            role = "author"          # the Boss is always the author, whatever was asked
        old = self.people.get(name, {}).get("vecs")
        vecs = v[None] if old is None else np.vstack([old, v[None]])[-12:]   # keep up to 12 samples
        self.people[name] = {"role": role, "vec": vecs[0], "vecs": vecs}
        self._save()
        extra = f" (sample {len(vecs)})" if len(vecs) > 1 else ""
        return {"ok": True, "summary": f"Learned {name}'s voice{extra} ({role})"}

    def add_sample(self, name: str, emb: np.ndarray) -> dict:
        """'That was me': remember this way of speaking (accent, mood, distance) too."""
        p = self.people.get(name)
        if p is None or p.get("vecs") is None:
            return {"ok": False, "summary": f"I don't know {name}'s voice yet"}
        e = emb / (np.linalg.norm(emb) + 1e-9)
        p["vecs"] = np.vstack([p["vecs"], e[None]])[-12:]
        self._save()
        return {"ok": True, "summary": f"Added that to {name}'s voice ({len(p['vecs'])} samples)"}

    def set_role(self, name: str, role: str) -> dict:
        if name not in self.people:
            return {"ok": False, "summary": f"I don't know {name}'s voice yet"}
        if self.people[name]["role"] == "author" and role != "author":
            return {"ok": False, "summary": "The Boss's own voice can't be demoted"}
        self.people[name]["role"] = role
        self._save()
        return {"ok": True, "summary": f"{name} is now {role}"}

    @property
    def has_author(self) -> bool:
        return any(p["role"] == "author" and p.get("vecs") is not None for p in self.people.values())

    author_name: str | None = None
    author_score: float = -1.0

    def identify(self, pcm16: np.ndarray) -> tuple[str | None, str, float]:
        """-> (name or None, role, similarity). role: author / coauthor / ignored / guest / unknown."""
        e = self.embed(pcm16)
        if e is None or not self.people:
            return None, "unknown", 0.0
        self.last_embedding = e
        scores = {}
        for n, p in self.people.items():
            if p.get("vecs") is not None:
                sims = p["vecs"] @ e
                i = int(np.argmax(sims))
                scores[n] = (float(sims[i]), i)
        if not scores:
            return None, "unknown", 0.0
        author = next((n for n in scores if self.people[n]["role"] == "author"), None)
        self.author_name = author
        self.author_score = scores[author][0] if author else -1.0
        best = max(scores, key=lambda n: scores[n][0])
        if (author and best != author and scores[author][0] >= THRESHOLD
                and scores[best][0] - scores[author][0] < AUTHOR_MARGIN):
            best = author
        score, row = scores[best]
        if score < THRESHOLD:
            return None, "guest", score
        if score >= ADAPT_ABOVE:
            p = self.people[best]
            if score < GROW_BELOW and len(p["vecs"]) < 12:
                p["vecs"] = np.vstack([p["vecs"], e[None]])     # a new way of speaking: keep it too
                self._save()
            else:                                               # familiar: gently refresh the closest sample
                v = 0.97 * p["vecs"][row] + 0.03 * e
                p["vecs"][row] = v / np.linalg.norm(v)
                p["updates"] = p.get("updates", 0) + 1
                if p["updates"] % 10 == 0:
                    self._save()
        return best, self.people[best]["role"], score
