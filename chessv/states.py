"""Turn the per-square signals into a list of stable board states."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import board as bd
from .detect import otsu

INITIAL_RANKS = {1, 2, 7, 8}


@dataclass
class Obs:
    i0: int                      # first frame index (0-based)
    i1: int                      # last frame index
    frame: int                   # representative frame (1-based)
    t: float                     # seconds
    occ: np.ndarray              # bool 8x8  (grid = warp cells, not squares)
    light: np.ndarray            # bool 8x8  (True = light-coloured piece)
    w: np.ndarray                # float 8x8 weights
    grid: list | None = None     # square names per cell, once the orientation is known
    squares: np.ndarray = field(default=None, repr=False)   # chess square index 8x8

    def bind(self, grid):
        self.grid = grid
        self.squares = np.array([[bd.square_index(grid[i][j]) for j in range(8)] for i in range(8)])

    @property
    def n_pieces(self) -> int:
        return int(self.occ.sum())


def _signature(occ: np.ndarray, light: np.ndarray) -> bytes:
    return occ.tobytes() + light.tobytes()


def split_threshold(values: np.ndarray, lo: float | None = None, hi: float | None = None) -> float:
    """Midpoint of the largest gap in sorted values — a robust two-class split."""
    v = np.sort(values[np.isfinite(values)])
    if v.size < 4:
        return float(np.median(v)) if v.size else 0.5
    lo = v[0] if lo is None else lo
    hi = v[-1] if hi is None else hi
    inner = (v >= lo) & (v <= hi)
    idx = np.where(inner)[0]
    if idx.size < 2:
        return float(np.median(v))
    gaps = np.diff(v)
    mask = np.zeros_like(gaps, bool)
    mask[idx[:-1]] = True
    gaps = np.where(mask, gaps, -1)
    k = int(np.argmax(gaps))
    return float((v[k] + v[k + 1]) / 2)


def thresholds(pf: np.ndarray, pv: np.ndarray) -> tuple[float, float]:
    return otsu(pf), otsu(pv)


def bootstrap_thresholds(pf, pv, skin, skin_thr: float | None = None):
    """Thresholds learned from the first hand-free run only.

    The board at that moment is a real (mostly full) position, so the 64 values split
    cleanly into "piece" and "empty"; a global Otsu over the whole video would be
    dragged around by the hands and by the mid-game.
    """
    T = pf.shape[0]
    if skin_thr is None:
        skin_thr = hand_threshold(skin)
    clean = skin.reshape(T, -1).mean(axis=1) < skin_thr
    if not clean.any():
        return thresholds(pf, pv)
    t0 = int(np.argmax(clean))
    t1 = t0
    while t1 + 1 < T and clean[t1 + 1]:
        t1 += 1
    run = slice(t0, t1 + 1)
    vals = pf[run].mean(axis=0).ravel()
    pf_thr = float(np.clip(np.median(vals), 0.10, 0.55))
    occ_vals = pv[run][:, pf[run].mean(axis=0) > pf_thr]
    pv_thr = float(np.median(occ_vals)) if occ_vals.size > 40 else float(np.median(pv))
    return float(pf_thr), pv_thr


def hand_threshold(skin: np.ndarray) -> float:
    """Fraction of the board a hand may cover before the frame is thrown away.

    Taken from the video itself: the 80th percentile of the per-frame skin fraction,
    so a recording where a hand rests on the board most of the time is not gutted.
    """
    frac = skin.reshape(skin.shape[0], -1).mean(axis=1)
    return float(np.clip(np.percentile(frac, 80), 0.04, 0.22))


def segment(pf, pv, skin, fps: float, pf_thr: float, pv_thr: float,
            min_frames: int = 3, skin_thr: float | None = None, tol: float = 1.6,
            color_weight: float = 0.4, log=print) -> list[Obs]:
    """Group hand-free frames into stable board states.

    Frames are compared to the *running* state with a weighted Hamming distance, so
    single cells flickering around the threshold do not split a state in two.
    """
    T = pf.shape[0]
    occ_all = pf > pf_thr
    light_all = pv > pv_thr
    conf = np.clip(np.abs(pf - pf_thr) / 0.18, 0, 1)
    if skin_thr is None:
        skin_thr = hand_threshold(skin)
    clean = skin.reshape(T, -1).mean(axis=1) < skin_thr

    runs: list[list[int]] = []
    cur: list[int] = []
    ref_occ = None
    ref_light = None
    ref_cnt = None

    def flush():
        nonlocal cur, ref_occ, ref_light, ref_cnt
        if cur:
            runs.append(cur)
        cur, ref_occ, ref_light, ref_cnt = [], None, None, None

    for t in range(T):
        if not clean[t]:
            flush()
            continue
        if ref_occ is None:
            cur = [t]
            ref_occ, ref_light, ref_cnt = occ_all[t].copy(), light_all[t].copy(), 1
            continue
        d = float((conf[t] * (occ_all[t] != ref_occ)).sum()
                  + color_weight * (conf[t] * (occ_all[t] & ref_occ & (light_all[t] != ref_light))).sum())
        if d <= tol:
            cur.append(t)
            ref_cnt += 1
            ref_occ = (ref_occ * (ref_cnt - 1) + occ_all[t]) / ref_cnt > 0.5
            ref_light = (ref_light * (ref_cnt - 1) + light_all[t]) / ref_cnt > 0.5
        else:
            flush()
            cur = [t]
            ref_occ, ref_light, ref_cnt = occ_all[t].copy(), light_all[t].copy(), 1
    flush()

    obs: list[Obs] = []
    for run in runs:
        if len(run) < min_frames:
            continue
        idx = run
        occ = occ_all[idx].mean(axis=0) > 0.5
        light = np.where(occ, light_all[idx].mean(axis=0) > 0.5, False)
        w = np.clip(np.abs(pf[idx] - pf_thr) / 0.18, 0, 1).mean(axis=0)
        cc = np.clip(np.abs(pv[idx] - pv_thr) / 25.0, 0, 1)
        cc = np.where(np.isnan(pv[idx]), 0.3, cc).mean(axis=0)
        w = w * np.where(occ, 0.4 + 0.6 * cc, 1.0)
        w *= np.clip(1.0 - 2.0 * skin[idx].mean(axis=0), 0.15, 1.0)
        mid = run[len(run) // 2]
        obs.append(Obs(i0=run[0], i1=run[-1], frame=int(mid) + 1, t=(mid + 0.5) / fps,
                       occ=occ, light=light, w=w.astype(np.float32)))
    if log:
        log(f"  {len(obs)} stable states (from {T} frames, {int(clean.sum())} kept, "
            f"hand threshold {skin_thr:.2f})")
    return obs


def merge_similar(obs: list[Obs], tol: float = 1.5) -> list[Obs]:
    """Drop states that differ from the previous one by less than a real move.

    A legal move always changes at least two cells (from + to) with high weight;
    a single cell flipping is threshold noise. `tol` sits between the two.
    """
    out: list[Obs] = []
    for o in obs:
        if out:
            p = out[-1]
            d = float((p.w * (p.occ != o.occ)).sum()
                      + 0.4 * (p.w * (p.occ & o.occ & (p.light != o.light))).sum())
            if d <= tol:
                continue
        out.append(o)
    return out


def _initial_expectation(grid):
    """Expected (occupancy, rank-group) of the standard start position, per warp cell."""
    filled = np.zeros((8, 8), bool)
    group = np.zeros((8, 8), int)     # 0 = home side of the bottom, 1 = top, -1 = empty
    for i in range(8):
        for j in range(8):
            f, r = bd.FILES.index(grid[i][j][0]), int(grid[i][j][1])
            filled[i, j] = r in INITIAL_RANKS
            group[i, j] = 0 if r in (1, 2) else (1 if r in (7, 8) else -1)
    return filled, group


def pick_orientation(obs: list[Obs], cands=None, log=print):
    """Score the 8 possible square namings against the starting position.

    Returns (candidate, light_is_white, score, runner_up_score).
    """
    cands = cands or bd.candidates()
    first = obs[0]
    best = []
    for cand in cands:
        grid = cand["grid"]
        filled, group = _initial_expectation(grid)
        s_occ = float((filled == first.occ).mean())
        # colour of each side, by majority inside the two home rank groups
        groups = [first.light[group == 0], first.light[group == 1]]
        cons = 0.0
        cols = []
        for g in groups:
            if g.size:
                frac = float(g.mean())
                cons += max(frac, 1 - frac)
                cols.append(frac > 0.5)
        same = len(cols) == 2 and cols[0] == cols[1]
        score = s_occ + 0.35 * (cons / 2) - (0.5 if same else 0.0)
        best.append((score, cand, cols, s_occ))
    best.sort(key=lambda x: -x[0])
    score, cand, cols, s_occ = best[0]
    light_is_white = cols[0] if cols else True

    # the 180° twin scores identically but swaps White/Black: the side that moves
    # first must be White, so look at which colour changes between state 0 and 1.
    tied = [b for b in best if abs(b[0] - score) < 1e-6]
    if len(tied) > 1 and len(obs) > 1:
        mover_light = _first_mover_is_light(obs[0], obs[1], cand)
        if mover_light is not None:
            for b in tied:
                if (b[2][0] > 0.5) == mover_light:
                    score, cand, cols, s_occ = b
                    light_is_white = cols[0]
                    break
    if log:
        log(f"  orientation: {cand['label']}  (start pattern match {s_occ * 100:.0f}%, "
            f"White = {'light' if light_is_white else 'dark'} wood)")
        if len(tied) == 1:
            log("   note: only one naming matched the starting position")
    return cand, light_is_white, score, best[1][0] if len(best) > 1 else 0.0


def _first_mover_is_light(a: Obs, b: Obs, cand):
    grid = cand["grid"]
    appeared_light = []
    appeared_dark = []
    for i in range(8):
        for j in range(8):
            if b.occ[i, j] and not a.occ[i, j]:
                (appeared_light if b.light[i, j] else appeared_dark).append(grid[i][j])
    if appeared_light and not appeared_dark:
        return True
    if appeared_dark and not appeared_light:
        return False
    return None


def refine_thresholds(obs: list[Obs], cand, pf, pv, pf_thr, pv_thr):
    """Re-estimate the two thresholds from the matched starting position."""
    idx = slice(obs[0].i0, obs[0].i1 + 1)
    filled, _ = _initial_expectation(cand["grid"])
    pf_f = pf[idx].mean(axis=0)
    pv_f = pv[idx]
    occ_vals = pf_f[filled]
    emp_vals = pf_f[~filled]
    if occ_vals.size and emp_vals.size:
        new_pf = float((np.median(occ_vals) + np.median(emp_vals)) / 2)
        if np.isfinite(new_pf):
            pf_thr = new_pf
    pv_occ = pv_f[:, filled]
    if np.isfinite(pv_occ).any():
        vals = pv_occ[np.isfinite(pv_occ)]
        if vals.size > 50:
            new_pv = otsu(vals)
            if np.isfinite(new_pv):
                pv_thr = new_pv
    return pf_thr, pv_thr
