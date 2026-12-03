"""Board geometry: finding the board, rectifying it, and naming the squares.

The tricky part of reading a chess video is that nothing tells you where the board
is, how big the cells are, or which printed corner is a1. This module solves the
first two from the *temporal median frame* (pieces and hands move, so they mostly
disappear, leaving a clean board image) and leaves the naming to `states`.
"""
from __future__ import annotations

import cv2
import numpy as np

SQ = 100                      # pixels per square in the rectified board
N = 8
W = SQ * N
FILES = "abcdefgh"
PARITY = np.array([[bool((i + j) % 2) for j in range(N)] for i in range(N)])


# ------------------------------------------------------------------ corner utils
def order_clockwise(pts) -> np.ndarray:
    """Sort 4 points clockwise, starting from the one nearest the top-left in x+y."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]
    return np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)


def _quad_from_inner(corners: np.ndarray) -> np.ndarray:
    """Extend a 7x7 inner-corner grid (OpenCV chessboard detection) to the 4 board corners."""
    c = corners.reshape(7, 7, 2)
    right, down = c[0, 1] - c[0, 0], c[1, 0] - c[0, 0]
    return order_clockwise(np.array([
        c[0, 0] - 0.5 * right - 0.5 * down,
        c[0, 6] + 0.5 * right - 0.5 * down,
        c[6, 6] + 0.5 * right + 0.5 * down,
        c[6, 0] - 0.5 * right + 0.5 * down,
    ]))


def warp_matrix(corners) -> np.ndarray:
    src = order_clockwise(corners)
    dst = np.array([[0, 0], [W, 0], [W, W], [0, W]], dtype=np.float32)
    return cv2.getPerspectiveTransform(src.astype(np.float32), dst)


def warp(img: np.ndarray, M: np.ndarray) -> np.ndarray:
    return cv2.warpPerspective(img, M, (W, W), flags=cv2.INTER_LINEAR)


# ------------------------------------------------------------------ square naming
def _transform(i: int, j: int, rot: int, flip: bool) -> tuple[int, int]:
    a, b = i, j
    if flip:
        b = N - 1 - b
    for _ in range(rot):
        a, b = b, N - 1 - a
    return a, b


def candidates() -> list[dict]:
    """The 8 possible namings of a rectified board (4 rotations x mirror)."""
    out = []
    for rot in range(4):
        for flip in (False, True):
            grid = [[None] * N for _ in range(N)]
            for i in range(N):
                for j in range(N):
                    a, b = _transform(i, j, rot, flip)
                    grid[i][j] = FILES[a] + str(b + 1)
            out.append({"rot": rot, "flip": flip, "grid": grid,
                        "label": f"rot{rot * 90}{'' if rot else ''}{'+mirror' if flip else ''}"})
    return out


def square_index(name: str) -> int:
    """'c6' -> chess square index (a1 = 0)."""
    return FILES.index(name[0]) + 8 * (int(name[1]) - 1)


def display_view(img: np.ndarray, grid) -> np.ndarray:
    """Re-assemble a rectified board so that it looks like a normal board."""
    out = np.zeros_like(img)
    for i in range(N):
        for j in range(N):
            sq = grid[i][j]
            f, r = FILES.index(sq[0]), int(sq[1]) - 1
            out[(N - 1 - r) * SQ:(N - r) * SQ, f * SQ:(f + 1) * SQ] = \
                img[i * SQ:(i + 1) * SQ, j * SQ:(j + 1) * SQ]
    return out


# ------------------------------------------------------------------ board search
def median_frame(frames: list[str], samples: int = 40) -> np.ndarray:
    """Temporal median: static things (board) survive, moving things (pieces, hands) fade."""
    idx = np.unique(np.linspace(0, len(frames) - 1, min(samples, len(frames))).astype(int))
    stack = []
    for i in idx:
        img = cv2.imread(frames[int(i)], cv2.IMREAD_GRAYSCALE)
        if img is not None:
            stack.append(img.astype(np.float32))
    if not stack:
        raise RuntimeError("no readable frames")
    return np.median(np.stack(stack), axis=0)


def parity_contrast(gray: np.ndarray, corners, res: int = 320) -> float:
    """How well an 8x8 light/dark parity explains the image under this quad (0..1)."""
    src = np.asarray(corners, np.float32).reshape(4, 2)
    if not cv2.isContourConvex(src.astype(np.int32).reshape(-1, 1, 2)):
        return -1.0
    H = cv2.getPerspectiveTransform(
        src, np.array([[0, 0], [res, 0], [res, res], [0, res]], np.float32))
    try:
        w = cv2.warpPerspective(gray, H, (res, res), flags=cv2.INTER_LINEAR)
    except cv2.error:
        return -1.0
    c = res // 8
    cells = w.reshape(8, c, 8, c).mean(axis=(1, 3))
    ml, md = float(cells[PARITY].mean()), float(cells[~PARITY].mean())
    if ml + md < 1:
        return -1.0
    return abs(ml - md) / (ml + md)


def refine_corners(gray: np.ndarray, corners0, step0: float = 8.0, rounds: int = 8):
    """Coordinate descent on the 4 corners, maximising the parity contrast."""
    best = np.asarray(corners0, np.float32).reshape(4, 2).copy()
    best_s = parity_contrast(gray, best)
    step = step0
    while step >= 0.5 and rounds > 0:
        rounds -= 1
        improved = False
        for _ in range(2):
            for k in range(4):
                for axis in (0, 1):
                    for sign in (+1, -1):
                        cand = best.copy()
                        cand[k, axis] += sign * step
                        s = parity_contrast(gray, cand)
                        if s > best_s + 1e-5:
                            best, best_s, improved = cand, s, True
        if not improved:
            step *= 0.5
    return best, best_s


def _checker_kernel(side: int, deg: float) -> np.ndarray:
    K = int(round(side))
    img = np.zeros((K, K), np.float32)
    c = K / 8.0
    for i in range(8):
        for j in range(8):
            img[int(i * c):int((i + 1) * c), int(j * c):int((j + 1) * c)] = 1.0 if (i + j) % 2 else -1.0
    if abs(deg) > 0.01:
        M = cv2.getRotationMatrix2D((K / 2 - 0.5, K / 2 - 0.5), deg, 1.0)
        img = cv2.warpAffine(img, M, (K, K), flags=cv2.INTER_LINEAR)
    img -= img.mean()
    return img


def locate_matched(gray: np.ndarray, log=None):
    """Matched-filter search for the checkerboard (coarse sweep, then fine sweep)."""
    g = gray.astype(np.float32)
    g -= g.mean()
    h, w = g.shape
    best = [-2.0, None, 0.0, 0.0]

    def sweep(sides, degs):
        for side in sides:
            if side >= min(h, w):
                continue
            for deg in degs:
                kern = _checker_kernel(side, deg)
                if kern.shape[0] >= min(h, w):
                    continue
                _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(g, kern, cv2.TM_CCOEFF_NORMED))
                if mx > best[0]:
                    best[:] = [float(mx),
                               (loc[0] + kern.shape[1] / 2 - 0.5, loc[1] + kern.shape[0] / 2 - 0.5),
                               float(side), float(deg)]

    lo, hi = 0.32 * min(h, w), 1.0 * min(h, w)
    sweep(np.arange(lo, hi, 8), (-9, -4.5, 0, 4.5, 9))
    if best[1] is None:
        return None, 0.0
    _, (cx, cy), side, deg = best
    sweep(np.arange(side - 8, side + 8.01, 1.5), np.arange(deg - 5, deg + 5.01, 1.0))
    score, (cx, cy), side, deg = best
    a = np.deg2rad(deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
    half = side / 2.0
    corners = np.array([[-half, -half], [half, -half], [half, half], [-half, half]], np.float32)
    corners = order_clockwise(corners @ R.T + np.array([cx, cy], np.float32))
    if log:
        log(f"  matched filter: side {side:.0f}px, tilt {deg:.1f}°, response {score:.2f}")
    return corners, float(score)


def _square_quad(cx: float, cy: float, side: float, deg: float) -> np.ndarray:
    a = np.deg2rad(deg)
    c, s = np.cos(a), np.sin(a)
    h = side / 2.0
    pts = [[cx + dx * c - dy * s, cy + dx * s + dy * c]
           for dx, dy in ((-h, -h), (h, -h), (h, h), (-h, h))]
    return np.array(pts, np.float32)


def calibrate(frames: list[str], log=print):
    """Find the board on the median frame. Returns (corners, contrast, method)."""
    gray = median_frame(frames)
    h, w = gray.shape
    seeds: list[tuple[str, np.ndarray, float]] = []

    matched, mscore = locate_matched(gray, log=log)
    if matched is not None:
        seeds.append(("matched filter", matched, 8.0))

    best_grid, best_grid_s = None, -1.0
    for cx in np.linspace(0.25, 0.75, 6):
        for cy in np.linspace(0.25, 0.8, 7):
            for side in np.linspace(0.4, 1.0, 7):
                for deg in np.linspace(-9, 9, 5):
                    q = _square_quad(cx * w, cy * h, side * min(w, h), deg)
                    s = parity_contrast(gray, q)
                    if s > best_grid_s:
                        best_grid, best_grid_s = q, s
    if best_grid is not None:
        seeds.append(("grid sweep", best_grid, 10.0))
    seeds.append(("frame inset", np.array([[0.03 * w, 0.03 * h], [0.97 * w, 0.03 * h],
                                           [0.97 * w, 0.97 * h], [0.03 * w, 0.97 * h]], np.float32), 12.0))

    best, best_s, best_name = None, -2.0, ""
    for name, seed, step in seeds:
        corners, s = refine_corners(gray, order_clockwise(seed), step0=step)
        if s > best_s:
            best, best_s, best_name = corners, s, name
    if best is None:
        raise RuntimeError("board not found")
    log(f"  board found ({best_name}), checkerboard contrast {best_s:.2f}")
    return order_clockwise(best), float(best_s), best_name


def detect_corners(frames: list[str], log=None):
    try:
        corners, score, method = calibrate(frames, log=log or (lambda *a: None))
        if score > 0.2:
            return corners, f"auto: {method} (contrast {score:.2f})", score
    except Exception:
        pass
    return None, "not found", 0.0
