"""Command line interface: `python -m chessv run <video>` etc."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys

import chess
import chess.pgn
import cv2
import numpy as np

from . import board as bd
from . import detect, site, states as st_mod, video as vid
from . import infer as inf
from .infer import annotate, infer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START_FEN = chess.STARTING_FEN


# ------------------------------------------------------------------ helpers
def _parse_corners(text: str) -> np.ndarray:
    pts = [tuple(float(v) for v in p.split(",")) for p in text.replace(";", " ").split()]
    if len(pts) != 4:
        raise SystemExit("--corners needs 4 points: x,y x,y x,y x,y")
    return bd.order_clockwise(np.array(pts))


def _still(warped: np.ndarray, grid, slug: str, frame_no: int, mode: str,
           docs_dir: str, size: int = 430) -> str:
    """Encode one board still.

    mode="inline" -> data URI (single self-contained page)
    mode="files"  -> written to docs/img/<slug>/<frame>.jpg, returns "@<file>"
    """
    view = bd.display_view(warped, grid)
    view = cv2.resize(view, (size, size), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if mode == "files":
        d = os.path.join(docs_dir, "img", slug)
        os.makedirs(d, exist_ok=True)
        name = f"{frame_no:05d}.jpg"
        with open(os.path.join(d, name), "wb") as f:
            f.write(buf.tobytes())
        return "@" + name
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


def _auto_comment(info: dict) -> str:
    bits = []
    if info["castle"]:
        bits.append("castles " + ("queenside" if info["to"][0] in "cd" else "kingside"))
    if info["capture"]:
        bits.append(f"capture on {info['to']}")
    if info["san"].endswith("#"):
        bits.append("checkmate")
    elif info["check"]:
        bits.append("check")
    if info["san"].endswith("=Q"):
        bits.append("promotion")
    return ", ".join(bits)


def _pgn(moves: list[str], meta: dict) -> str:
    game = chess.pgn.Game()
    game.headers["Event"] = meta.get("title", "Game from video")
    game.headers["Site"] = meta.get("source_name", "video")
    game.headers["Date"] = meta.get("date", "????.??.??")
    game.headers["Round"] = "-"
    game.headers["White"] = meta.get("white", "White")
    game.headers["Black"] = meta.get("black", "Black")
    game.headers["Result"] = meta.get("result", "*")
    if meta.get("start_fen") and meta["start_fen"] != START_FEN:
        game.setup(meta["start_fen"])
    node = game
    board = chess.Board(meta.get("start_fen") or START_FEN)
    for mv in moves:
        node = node.add_variation(board.parse_san(mv))
        board.push_san(mv)
    game.headers["Result"] = meta.get("result", "*")
    return str(game) + "\n"


# ------------------------------------------------------------------ main pipeline
def run(video_path: str | None, slug: str, *, fps: float = 4.0, corners=None,
        frames_dir: str | None = None, games_dir: str = "games", docs_dir: str = "docs",
        config: dict | None = None, start_fen: str = START_FEN, log=print, make_site: bool = True,
        width: int = 720, img_mode: str = "inline", still: int = 430):
    config = dict(config or {})
    game_dir = os.path.join(games_dir, slug)
    work = os.path.join(game_dir, "work")
    os.makedirs(work, exist_ok=True)

    # 1. frames -------------------------------------------------------------
    if frames_dir:
        frames = sorted(
            os.path.join(frames_dir, f) for f in os.listdir(frames_dir) if f.lower().endswith((".jpg", ".png"))
        )
        if len(frames) == 0:
            raise SystemExit(f"no frames in {frames_dir}")
        log(f"[1/7] using {len(frames)} frames from {frames_dir}")
    else:
        frames = vid.extract_frames(video_path, os.path.join(work, "frames"), fps, width=width)
        log(f"[1/7] {len(frames)} frames sampled at {fps} fps"
            f" (duration ≈ {vid.probe_duration(video_path):.1f}s)")

    # 2. board corners ------------------------------------------------------
    corner_src = "config"
    corners = np.asarray(corners, dtype=np.float32) if corners is not None else None
    if corners is None and config.get("corners"):
        corners = np.asarray(config["corners"], dtype=np.float32)
    if corners is None:
        corners, corner_src, _ = bd.detect_corners(frames, log=log)
        if corners is None:
            raise SystemExit(
                "could not find the board automatically.\n"
                "Open calibrate.html, load a frame, click the four board corners and pass them:\n"
                '  python -m chessv run video.mp4 --slug my-game --corners "x1,y1 x2,y2 x3,y3 x4,y4"'
            )
        pass
    else:
        corners = bd.order_clockwise(corners)
    M = bd.warp_matrix(corners)
    log(f"[2/7] corners {corner_src}: " + " ".join(f"({x:.0f},{y:.0f})" for x, y in corners))

    # 3. per-square features ------------------------------------------------
    key = hashlib.md5(np.round(M, 2).tobytes()).hexdigest()[:8]
    cache = os.path.join(work, f"features2-{key}.npz")
    warper = lambda im: bd.warp(im, M)
    if os.path.exists(cache):
        z = np.load(cache)
        pf, pv, skin = z["pf"], z["pv"], z["skin"]
        log("[3/7] features loaded from cache")
    else:
        pf1, _, _ = detect.features(frames, warper=warper, log=log)
        tmpl = detect.empty_template(frames, warper, pf1)
        log("  empty-board template built from the least-occupied frames of every square")
        pf, pv, skin = detect.features(frames, warper=warper, template=tmpl, dist_thr=70.0, log=log)
        np.savez_compressed(cache, pf=pf, pv=pv, skin=skin)
        log(f"[3/7] features for {len(frames)} frames")

    # 4. segment + calibrate ------------------------------------------------
    pf_thr, pv_thr = st_mod.bootstrap_thresholds(pf, pv, skin)
    obs = st_mod.merge_similar(st_mod.segment(pf, pv, skin, fps, pf_thr, pv_thr, log=log))
    if len(obs) < 2:
        raise SystemExit("not enough stable states found — is the camera fixed and the whole board visible?")
    cand, light_is_white, start_score, _ = st_mod.pick_orientation(obs, log=log)
    pf_thr, pv_thr = st_mod.refine_thresholds(obs, cand, pf, pv, pf_thr, pv_thr)
    obs2 = st_mod.merge_similar(st_mod.segment(pf, pv, skin, fps, pf_thr, pv_thr, log=log))
    if len(obs2) >= 2:
        cand2, liw2, score2, _ = st_mod.pick_orientation(obs2, log=lambda *a: None)
        if score2 >= start_score - 1e-6:
            cand, light_is_white, obs = cand2, liw2, obs2
    for o in obs:
        o.bind(cand["grid"])
    log(f"[4/7] thresholds pf>{pf_thr:.2f} pv>{pv_thr:.0f} · start match {start_score:.2f}")

    # 5. move inference -----------------------------------------------------
    moves, per_state, final_board, skipped = infer(obs, light_is_white, start_fen=start_fen, log=log)
    moves = inf.normalise_promotions(moves, start_fen)
    infos, board = annotate(moves, start_fen)
    log(f"[5/7] {len(infos)} plies inferred, {len(skipped)} observation(s) ignored")

    # 6. assemble per-step data for the viewer ------------------------------
    comments = config.get("comments", {})
    steps = [{
        "fen": start_fen, "san": None, "from": None, "to": None, "ply": 0, "num": None, "color": None,
        "comment": config.get("intro", "Starting position as filmed."),
        "frame": obs[0].frame, "t": round(obs[0].t, 2), "hand": False, "conf": 1.0,
        "img": None, "note": None, "seen": True,
    }]
    ply_of_step = {0: 0}
    obs_step = {0: 0}          # observation index -> last step it explains
    cum = 0
    mi = 0
    for (k, mvs, sc) in per_state:
        if not mvs:
            continue
        for j, _mv in enumerate(mvs):
            info = infos[mi]
            mi += 1
            cum += 1
            is_last = j == len(mvs) - 1
            conf = max(0.0, min(1.0, ((sc if sc is not None else 0.0) + 1) / 2)) if is_last else 1.0
            note = None
            if not is_last and k < len(obs):
                note = f"the video only shows the position after {mvs[-1].uci()} (frame {obs[k].frame}); " \
                       f"{info['san']} is inferred to fill the gap"
            steps.append({
                "fen": info["fen"], "san": info["san"], "from": info["from"], "to": info["to"],
                "ply": cum, "num": info["number"], "color": info["color"],
                "comment": comments.get(str(cum)) or comments.get(info["san"]) or _auto_comment(info),
                "frame": None, "t": None, "hand": False, "conf": round(conf, 3),
                "img": None, "note": note, "seen": bool(is_last),
            })
            ply_of_step[cum] = len(steps) - 1
        obs_step[k] = len(steps) - 1

    # attach the video still of each observation to the step that ends there
    for k in sorted(obs_step):
        si = obs_step[k]
        if si >= len(steps):
            continue
        o = obs[k]
        idx = list(range(o.i0, o.i1 + 1))
        best = min(idx, key=lambda t: float(skin[t].mean())) if idx else o.frame - 1
        img = cv2.imread(frames[best])
        if img is None:
            continue
        steps[si].update(frame=best + 1, t=round((best + 0.5) / fps, 2),
                         hand=bool(skin[best].mean() > 0.02),
                         img=_still(bd.warp(img, M), cand["grid"], slug, best + 1,
                                    img_mode, docs_dir, still))
    last = steps[0]
    for s in steps:
        if s["img"] is None:
            s["frame"], s["t"], s["img"] = last["frame"], last["t"], last["img"]
        last = s

    # 7. write outputs ------------------------------------------------------
    san_list = [i["san"] for i in infos]
    meta = {
        "slug": slug,
        "title": config.get("title") or slug.replace("-", " ").title(),
        "date": config.get("date", "????.??.??"),
        "white": config.get("white", "White"),
        "black": config.get("black", "Black"),
        "result": config.get("result", "*"),
        "source": config.get("source_label") or (os.path.basename(video_path) if video_path else os.path.basename(str(frames_dir))),
        "start_fen": start_fen,
        "fps": fps,
        "n_frames": len(frames),
        "duration": config.get("duration") or (
            f"{vid.probe_duration(video_path):.1f}s" if video_path else None),
        "plies": len(san_list),
        "moves": (len(san_list) + 1) // 2,
        "san": san_list,
        "pgn": _pgn(san_list, config),
        "final_fen": board.fen(),
        "mean_conf": float(np.mean([s["conf"] for s in steps[1:]])) if len(steps) > 1 else 1.0,
        "corner_src": corner_src,
        "corners": [[float(x), float(y)] for x, y in corners],
        "orientation": cand["label"],
        "white_is_light_wood": bool(light_is_white),
        "thresholds": [round(pf_thr, 3), round(float(pv_thr), 1)],
        "n_states": len(obs),
        "skipped_frames": [obs[k].frame for k in sorted(skipped) if k < len(obs)],
    }
    os.makedirs(game_dir, exist_ok=True)
    with open(os.path.join(game_dir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    with open(os.path.join(game_dir, "game.pgn"), "w") as f:
        f.write(meta["pgn"])
    with open(os.path.join(game_dir, "steps.json"), "w") as f:
        json.dump(steps, f)

    report = [f"# {meta['title']}", "", f"`{meta['source']}`", "", "```pgn", meta["pgn"].strip(), "```", "",
              "| ply | move | frame | t (s) | match |", "|---:|---|---:|---:|---:|"]
    for s in steps[1:]:
        frame = s["frame"] if s.get("seen") else "inferred"
        t = f"{s['t']:.2f}" if s.get("seen") and s.get("t") is not None else "—"
        report.append(f"| {s['ply']} | {s['san']} | {frame} | {t} | {s['conf'] * 100:.0f}% |")
    report += ["", "## Pipeline", "",
               f"- corners: {meta['corner_src']}",
               f"- orientation: {meta['orientation']} (White = {'light' if light_is_white else 'dark'} wood)",
               f"- thresholds: pf > {pf_thr:.2f}, pv > {pv_thr:.1f}",
               f"- frames: {len(frames)} @ {fps} fps · stable states: {len(obs)}",
               f"- ignored frames (pieces carried by hand): {meta['skipped_frames'] or 'none'}"]
    with open(os.path.join(game_dir, "report.md"), "w") as f:
        f.write("\n".join(report) + "\n")

    if make_site:
        build_site(games_dir, docs_dir, log=log)
    log(f"[7/7] wrote {game_dir}/game.pgn, meta.json, report.md"
        + (f" and {docs_dir}/g/{slug}.html" if make_site else ""))
    return meta, steps


# ------------------------------------------------------------------ site builder
def _card_summary(meta: dict, steps: list[dict]) -> dict:
    sans = " ".join((f"{m['num']}. " if m["color"] == "w" else "") + m["san"] for m in steps[1:])
    return {
        "slug": meta["slug"],
        "title": meta["title"],
        "sub": f"{meta.get('date', '')} · {meta['source']} · {meta['duration'] or ''}".strip(" ·"),
        "sans": sans[:160] + ("…" if len(sans) > 160 else ""),
        "moves": meta["moves"],
        "result": "unfinished *" if meta["result"] == "*" else meta["result"],
        "accuracy": f"{meta['mean_conf'] * 100:.0f}% match",
    }


def build_site(games_dir: str = "games", docs_dir: str = "docs", log=print,
               site_conf: dict | None = None):
    if site_conf is None:
        default = os.path.join(ROOT, "site.json")
        site_conf = json.load(open(default)) if os.path.isfile(default) else {}
        for key in ("games_dir", "docs_dir"):
            site_conf.pop(key, None)
    os.makedirs(os.path.join(docs_dir, "g"), exist_ok=True)
    os.makedirs(os.path.join(docs_dir, "pgn"), exist_ok=True)
    cards = []
    for name in sorted(os.listdir(games_dir)):
        gdir = os.path.join(games_dir, name)
        meta_path = os.path.join(gdir, "meta.json")
        if not os.path.isfile(meta_path):
            continue
        meta = json.load(open(meta_path))
        steps_path = os.path.join(gdir, "steps.json")
        steps = json.load(open(steps_path))
        with open(os.path.join(docs_dir, "pgn", f"{name}.pgn"), "w") as f:
            f.write(meta["pgn"])
        facts = [
            ("Source", meta["source"]),
            ("Sampled", f"{meta['n_frames']} frames @ {meta['fps']} fps"),
            ("Board found by", meta["corner_src"]),
            ("Orientation", meta["orientation"]),
            ("White is", "light wood" if meta["white_is_light_wood"] else "dark wood"),
            ("Stable states", str(meta["n_states"])),
            ("Ignored frames", ", ".join(map(str, meta["skipped_frames"])) or "none"),
        ]
        analysis_facts = [
            ("Thresholds", f"occupancy pf &gt; {meta['thresholds'][0]} · brightness pv &gt; {meta['thresholds'][1]}"),
            ("Mean match", f"{meta['mean_conf'] * 100:.0f}% of the board matches each inferred position"),
            ("Final FEN", f"<code>{meta['final_fen']}</code>"),
            ("Result", "unfinished — the video stops here" if meta["result"] == "*" else meta["result"]),
        ]
        page_meta = {
            "site_title": site_conf.get("title", "chessv"),
            "title": meta["title"],
            "page_title": f"{meta['title']} — chess from video",
            "slug": meta["slug"],
            "moves": meta["moves"],
            "duration": meta["duration"] or "",
            "result_label": "unfinished *" if meta["result"] == "*" else meta["result"],
            "pgn_href": f"../pgn/{name}.pgn",
            "img_base": f"../img/{name}/",
            "n_frames": meta["n_frames"],
            "badges": [(f"{meta['moves']} moves", ""), (meta["duration"] or "", ""),
                       ("unfinished *" if meta["result"] == "*" else meta["result"], " g")],
            "facts": facts,
            "analysis_facts": analysis_facts,
            "how": (
                f"The four board corners were found by {meta['corner_src']} and the board was rectified to "
                f"800×800 px. {meta['n_frames']} frames were sampled at {meta['fps']} fps and, for every square, "
                f"occupancy (colour difference against the empty square) and the piece's brightness were tracked "
                f"over time; frames with a hand over the board were discarded. That left {meta['n_states']} stable "
                f"positions. The board orientation and both detection thresholds were calibrated against the "
                f"starting position, then the moves were inferred by a beam search over legal moves and validated "
                f"with python-chess."
            ),
        }
        site.render_game(page_meta, steps, meta["pgn"], os.path.join(docs_dir, "g", f"{name}.html"))
        card = _card_summary(meta, steps)
        card["href"] = f"g/{name}.html"
        mid = steps[len(steps) // 2]
        img = mid["img"] or steps[0]["img"]
        if isinstance(img, str) and img.startswith("@"):
            img = f"img/{name}/{img[1:]}"
        card["img"] = img
        cards.append(card)

    for extra in site_conf.get("soon", []):
        cards.append({"title": extra["title"], "sub": extra.get("sub", ""), "sans": extra.get("sans", ""), "soon": True})

    site.render_index({
        "title": site_conf.get("title", "chessv"),
        "headline": site_conf.get("headline", "Chess games, read straight off a video"),
        "blurb": site_conf.get("blurb", ""),
        "repo": site_conf.get("repo", "#"),
        "version": site_conf.get("version", "v0.1"),
    }, cards, os.path.join(docs_dir, "index.html"))
    log(f"[site] {len(cards)} game(s) -> {docs_dir}/index.html")
    return cards


# ------------------------------------------------------------------ argparse
def main(argv=None):
    p = argparse.ArgumentParser(prog="chessv", description="Read a chess game off a top-down video.")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="process a video end to end")
    r.add_argument("video", nargs="?", help="video file (mp4/mov/…)")
    r.add_argument("--slug", required=True, help="id used for the output folder and page")
    r.add_argument("--fps", type=float, default=4.0, help="frames per second to sample (1-2 is plenty for long games)")
    r.add_argument("--width", type=int, default=720, help="downscale frames to this width (use 1080 for 1080p sources)")
    r.add_argument("--img-mode", choices=["inline", "files"], default="inline",
                   help="embed stills in the page (inline) or write them to docs/img/ (files, better for long games)")
    r.add_argument("--still", type=int, default=430, help="size in px of the board stills")
    r.add_argument("--corners", help='"x,y x,y x,y x,y" board corners (clockwise), optional')
    r.add_argument("--frames-dir", help="use pre-extracted frames instead of a video")
    r.add_argument("--start-fen", default=START_FEN, help="position before the video starts")
    r.add_argument("--config", help="json with title/date/white/black/comments")
    r.add_argument("--games-dir", default=os.path.join(ROOT, "games"))
    r.add_argument("--docs-dir", default=os.path.join(ROOT, "docs"))
    r.add_argument("--no-site", action="store_true")

    s = sub.add_parser("site", help="rebuild the static site from games/*")
    s.add_argument("--games-dir", default=os.path.join(ROOT, "games"))
    s.add_argument("--docs-dir", default=os.path.join(ROOT, "docs"))
    s.add_argument("--site", help="json with headline/blurb/title/repo")

    c = sub.add_parser("corners", help="dump a frame to click corners on")
    c.add_argument("video")
    c.add_argument("--frame", type=int, default=1)
    c.add_argument("--out", default="frame-for-calibration.png")

    a = p.parse_args(argv)
    if a.cmd == "run":
        cfg = json.load(open(a.config)) if a.config else {}
        corners = _parse_corners(a.corners) if a.corners else None
        run(a.video, a.slug, fps=a.fps, corners=corners, frames_dir=a.frames_dir,
            games_dir=a.games_dir, docs_dir=a.docs_dir, config=cfg,
            start_fen=a.start_fen, make_site=not a.no_site,
            width=a.width, img_mode=a.img_mode, still=a.still)
    elif a.cmd == "site":
        cfg = json.load(open(a.site)) if a.site else None
        build_site(a.games_dir, a.docs_dir, site_conf=cfg)
    elif a.cmd == "corners":
        frames = vid.extract_frames(a.video, os.path.join(ROOT, "work", "frames"), 4.0)
        i = min(max(a.frame, 1), len(frames)) - 1
        img = cv2.imread(frames[i])
        cv2.imwrite(a.out, img)
        print(f"wrote {a.out} ({img.shape[1]}x{img.shape[0]}) — open calibrate.html and load it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
