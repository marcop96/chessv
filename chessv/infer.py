"""Infer the move sequence: beam search over legal moves scored against the observed boards."""
from __future__ import annotations

import chess

from .states import Obs

START_FEN = chess.STARTING_FEN


def _score_board(board: chess.Board, obs: Obs, light_is_white: bool) -> tuple[float, list]:
    """Match a position against an observation. Returns (score in -1..1, list of differences)."""
    pm = board.piece_map()
    total = 0.0
    wsum = 0.0
    diffs = []
    for i in range(8):
        for j in range(8):
            w = float(obs.w[i, j])
            if w <= 0.02:
                continue
            wsum += w
            sq = int(obs.squares[i, j])
            piece = pm.get(sq)
            exp = bool(obs.occ[i, j])
            if piece is None:
                if exp:
                    total -= w
                    diffs.append(("missing", chess.square_name(sq), w))
                else:
                    total += w
            else:
                if not exp:
                    total -= w
                    diffs.append(("extra", chess.square_name(sq), w))
                else:
                    is_light = (piece.color == chess.WHITE) == light_is_white
                    if is_light == bool(obs.light[i, j]):
                        total += w
                    else:
                        total -= 0.5 * w
                        diffs.append(("colour", chess.square_name(sq), w))
    if wsum <= 0:
        return 0.0, []
    return total / wsum, diffs


def _gap_moves(board: chess.Board, obs: Obs, light_is_white: bool, depth: int,
               width: int = 6) -> list[tuple[float, list[chess.Move]]]:
    """Best sequences of exactly `depth` plies (beam per level, ranked by match score)."""
    results: list[tuple[float, list[chess.Move]]] = []
    stack: list[chess.Move] = []

    def rec(level: int):
        if level == depth:
            s, _ = _score_board(board, obs, light_is_white)
            results.append((s, list(stack)))
            return
        cand = []
        for mv in board.legal_moves:
            board.push(mv)
            s, _ = _score_board(board, obs, light_is_white)
            board.pop()
            cand.append((s, _move_key(mv), mv))
        cand.sort(key=lambda x: (-x[0], x[1]))
        for _, _k, mv in cand[:width]:
            board.push(mv)
            stack.append(mv)
            rec(level + 1)
            stack.pop()
            board.pop()

    rec(0)
    results.sort(key=lambda x: -x[0])
    return results[:3]


PROMO_ORDER = {chess.QUEEN: 0, chess.ROOK: 1, chess.BISHOP: 2, chess.KNIGHT: 3, None: 0}


def _move_key(mv: chess.Move) -> int:
    """Tie-break: prefer queen promotions (occupancy alone cannot tell them apart)."""
    return PROMO_ORDER.get(mv.promotion, 0)


def infer(obs: list[Obs], light_is_white: bool, start_fen: str = START_FEN,
          beam: int = 10, max_gap: int = 3, skip_penalty: float = 0.9,
          gap_penalty: float = 0.06, inner_width: int = 8, log=print):
    """Return (moves, per_state_scores, best_board, skipped) describing the most likely game."""
    hyps = [{"board": chess.Board(start_fen), "path": [], "score": 0.0, "skipped": set()}]

    for k in range(1, len(obs)):
        st = obs[k]
        nxt = []
        for h in hyps:
            b = h["board"]
            # (a) this observation was noise (e.g. a piece being carried): skip it
            nxt.append({"board": b.copy(), "path": h["path"] + [(k, [], None)],
                        "score": h["score"] - skip_penalty, "skipped": h["skipped"] | {k}})
            # (b) try to explain it with 1..max_gap plies
            for g in range(1, max_gap + 1):
                for sc, moves in _gap_moves(b, st, light_is_white, g, inner_width):
                    pen = gap_penalty * (g - 1)   # prefer short explanations
                    nb = b.copy()
                    for mv in moves:
                        nb.push(mv)
                    nxt.append({"board": nb, "path": h["path"] + [(k, moves, sc)],
                                "score": h["score"] + sc - pen, "skipped": h["skipped"]})
        nxt.sort(key=lambda x: -x["score"])
        hyps = nxt[:beam]
        if log:
            log(f"  state {k:2d} (frame {st.frame:3d}, {st.n_pieces:2d} pieces) "
                f"best match {hyps[0]['score'] / max(k, 1):+.2f}  "
                f"| hypotheses {len(hyps)}  | depth {len(hyps[0]['path'])}")

    best = hyps[0]
    # flatten the path into a single move list
    moves: list[chess.Move] = []
    per_state = []
    skipped = set()
    for k, mvs, sc in best["path"]:
        if not mvs:
            skipped.add(k)
            per_state.append((k, None, None))
        else:
            moves.extend(mvs)
            per_state.append((k, mvs, sc))
    return moves, per_state, best["board"], skipped


def normalise_promotions(moves: list[chess.Move], start_fen: str = START_FEN) -> list[chess.Move]:
    """Occupancy cannot tell which piece a pawn promoted to — assume a queen.

    A queen can always make the moves a rook/bishop/knight could make from that square,
    so replacing the piece keeps the rest of the game legal (verified by replay).
    """
    out = []
    for mv in moves:
        if mv.promotion and mv.promotion != chess.QUEEN:
            mv = chess.Move(mv.from_square, mv.to_square, promotion=chess.QUEEN)
        out.append(mv)
    b = chess.Board(start_fen)
    for mv in out:
        if mv not in b.legal_moves:
            return moves          # something else would break: keep the original
        b.push(mv)
    return out


def annotate(moves: list[chess.Move], start_fen: str = START_FEN):
    """Replay to get SAN + per-move info."""
    b = chess.Board(start_fen)
    out = []
    for mv in moves:
        san = b.san(mv)
        info = {
            "san": san,
            "uci": mv.uci(),
            "from": chess.square_name(mv.from_square),
            "to": chess.square_name(mv.to_square),
            "color": "w" if b.turn == chess.WHITE else "b",
            "number": b.fullmove_number,
            "capture": b.is_capture(mv),
            "check": b.gives_check(mv),
            "castle": b.is_castling(mv),
            "fen": None,
        }
        b.push(mv)
        info["fen"] = b.fen()
        out.append(info)
    return out, b
