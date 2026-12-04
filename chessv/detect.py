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


def empty_template(frames: list[str], warper, pf: np.ndarray, samples: int = 900,
                   frac: float = 0.15):
    """Per-pixel picture of the *empty* board, built from the video itself.

    For every square we average the frames in which that square looks least occupied
    (lowest pass-1 `pf`). This kills the two things that break a global colour model:
    the illumination gradient across the board, and squares whose colour is close to
    the colour of the piece standing on them.
    """
    T = pf.shape[0]
    idx = np.unique(np.linspace(0, T - 1, min(samples, T)).astype(int))
    k = max(3, int(frac * T))
    chosen = {c: set(np.argsort(pf[:, c[0], c[1]])[:k].tolist())
              for c in [(i, j) for i in range(N) for j in range(N)]}
    accV = np.zeros((N, SQ, N, SQ), np.float32)
    accS = np.zeros_like(accV)
    cnt = np.zeros((N, N), np.float32)
    for t in idx:
        img = warper(cv2.imread(frames[t]))
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        V = hsv[:, :, 2].astype(np.float32)
        S = hsv[:, :, 1].astype(np.float32)
        for i in range(N):
            for j in range(N):
                if t in chosen[(i, j)]:
                    accV[i, :, j, :] += V[i * SQ:(i + 1) * SQ, j * SQ:(j + 1) * SQ]
                    accS[i, :, j, :] += S[i * SQ:(i + 1) * SQ, j * SQ:(j + 1) * SQ]
                    cnt[i, j] += 1
    cnt = np.maximum(cnt, 1)[:, None, :, None]
    Vt = (accV / cnt).reshape(W, W)
    St = (accS / cnt).reshape(W, W)
    return Vt, St


def frame_features(img: np.ndarray, dist_thr: float = 45.0, template=None):
    """Return (pf, pv, skinfrac) for one rectified frame, each N x N.

    With `template` (the empty board) the deviation is per pixel; without it the
    classic two-colour-per-parity model is used.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    H = hsv[:, :, 0]
    S = hsv[:, :, 1].astype(np.float32)
    V = hsv[:, :, 2].astype(np.float32)

    if template is not None:
        Vt, St = template
        # V is discounted: a shadow moves V but leaves S alone, a piece changes S a lot
        dist = np.abs(V - Vt) * 0.5 + np.abs(S - St)
    else:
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
             warper=None, template=None, log=print):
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
        pf[t], pv[t], skin[t] = frame_features(img, dist_thr, template)
        if log and t and t % 50 == 0:
            log(f"  features {t}/{T}")
    return pf, pv, skin
