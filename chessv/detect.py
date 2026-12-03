"""Per-square features from a rectified board frame.

Two signals per square, both vectorised over the whole image:

* ``pf``  "piece fraction" — share of pixels whose colour differs clearly from the
  colour of the (empty) square.  Empty square ≈ 0, piece ≈ 0.3–0.9, hand on the
  board ≈ 1.0.
* ``pv``  mean V (brightness) of those pixels — separates light wood from dark wood.

Both are computed against the *typical* colour of light and dark squares in the same
frame, so a change in exposure does not matter.
"""
from __future__ import annotations

import cv2
import numpy as np

from .board import N, SQ, W

_TILE = np.array([[1 if (i + j) % 2 else 0 for j in range(N)] for i in range(N)], bool)
LIGHT_MASK = np.kron(_TILE, np.ones((SQ, SQ), bool))
DARK_MASK = ~LIGHT_MASK


def _mode(vals: np.ndarray, lo: int, hi: int, step: int = 3) -> float:
    h, _ = np.histogram(vals, bins=np.arange(lo, hi, step))
    if h.sum() == 0:
        return float(lo)
    return float(lo + int(np.argmax(h)) * step + step / 2)


def otsu(values: np.ndarray) -> float:
    v = values[np.isfinite(values)]
    if v.size == 0:
        return 0.5
    v8 = np.clip(v * 255.0 / max(v.max(), 1e-6), 0, 255).astype(np.uint8).reshape(-1, 1)
    t, _ = cv2.threshold(v8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return float(t) * max(v.max(), 1e-6) / 255.0


def frame_features(img: np.ndarray, dist_thr: float = 45.0):
    """Return (pf, pv, skinfrac) for one rectified frame, each N x N."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    H = hsv[:, :, 0]
    S = hsv[:, :, 1].astype(np.float32)
    V = hsv[:, :, 2].astype(np.float32)

    sub = slice(None, None, 3)
    Vl = _mode(V[LIGHT_MASK][sub], 110, 256)
    Sl = _mode(S[LIGHT_MASK][sub], 10, 160)
    Vd = _mode(V[DARK_MASK][sub], 20, 160)
    Sd = _mode(S[DARK_MASK][sub], 0, 120)

    v0 = np.where(LIGHT_MASK, Vl, Vd)
    s0 = np.where(LIGHT_MASK, Sl, Sd)
    dist = np.abs(V - v0) / 2.0 + np.abs(S - s0)
    m = dist > dist_thr

    blocks = m.reshape(N, SQ, N, SQ)
    pf = blocks.mean(axis=(1, 3)).astype(np.float32)
    cnt = blocks.sum(axis=(1, 3))
    vsum = (V * m).reshape(N, SQ, N, SQ).sum(axis=(1, 3))
    with np.errstate(invalid="ignore", divide="ignore"):
        pv = np.where(cnt >= 120, vsum / np.maximum(cnt, 1), np.nan).astype(np.float32)

    skin = ((H < 17) & (hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 110))
    skinfrac = skin.reshape(N, SQ, N, SQ).mean(axis=(1, 3)).astype(np.float32)
    return pf, pv, skinfrac


def features(frames: list[str], Ms: list[np.ndarray] | None = None, dist_thr: float = 45.0,
             warper=None, log=print):
    """Feature tensors (T, N, N) for a list of frames (already rectified or via `warper`)."""
    T = len(frames)
    pf = np.zeros((T, N, N), np.float32)
    pv = np.full((T, N, N), np.nan, np.float32)
    skin = np.zeros((T, N, N), np.float32)
    for t, f in enumerate(frames):
        img = cv2.imread(f)
        if img is None:
            continue
        if warper is not None:
            img = warper(img)
        pf[t], pv[t], skin[t] = frame_features(img, dist_thr)
        if log and t and t % 50 == 0:
            log(f"  features {t}/{T}")
    return pf, pv, skin
