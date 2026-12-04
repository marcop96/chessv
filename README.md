# chessv — read a chess game off a video

Point a phone at a chessboard, play the game, move the pieces with your hands — and get
the game back as a legal **PGN**, plus a viewer that shows every reconstructed position
next to the actual frame of the video.

No electronic board, no sensors, no app, no ArUco stickers. Just a fixed camera and the
rules of chess used as the prior.

<p align="center">
  <img src="docs/preview.gif" alt="stepping through the reconstructed game" width="720">
</p>

**Live demo:** <https://marcop96.github.io/chessv/>

---

## The two demo games

**Game 1 — 52 seconds, 6 moves** (Harry Potter set, top-down phone video, pieces moved by hand):

```
1. e4 d5 2. f3 Nc6 3. Bb5 Bg4 4. fxg4 dxe4 5. Bxc6+ Qd7 6. Bxe4 O-O-O *
```

The pipeline found the board by itself, worked out which corner is a8, and inferred all
12 plies. Replaying the PGN reproduces the final frame exactly — 28 pieces, same squares.
The video ends after Black castles, so the result is `*`.

**Game 2 — 41 minutes, 51 moves** (same set, 1080p, 15+15 clock):

```
1. e4 c6 2. c3 d5 3. d4 Bf5 4. Na3 dxe4 5. Qd2 Nf6 6. h4 Nbd7 7. g3 Be6 8. Nc2 c5
... 51. Kd2 Bxg3 *
```

2 490 frames sampled at 1 fps, 158 stable states, 77 of them used to pin the moves and 25
plies filled in across gaps the players' hands created. Mean per-position match 94%, and
exactly one ply below 85% — flagged in the viewer. The source video (6.1 GB) is not in the
repo; everything the site needs is in `games/full-game/` and `docs/`.

A detail worth keeping: the last black pawn promotes, and occupancy alone cannot say to
what — the search returned **Bishop**, because the very next move `49.Ke1` is only legal if
the piece on g1 does *not* attack e1. A queen or a rook there would be a rook-check.

What the viewer gives you for free: the reconstructed board next to the real video still,
per-move match confidence, the frames the pipeline decided were unreadable, the extracted
FEN at any point, and a PGN download.

---

## How it works

```
video ──► frames ──► find board ──► per-square signals ──► stable states ──► legal moves ──► PGN + site
 (4 fps)              (median)        (occupancy, colour)     (dedupe)        (beam search)
```

| stage | module | what it does |
|---|---|---|
| 1. sample | `chessv/video.py` | `ffmpeg` → 4 frames/s at 720 px (52 s video → 207 frames) |
| 2. find the board | `chessv/board.py` | temporal **median frame** (pieces and hands move, so they vanish and leave a clean board) → matched-filter sweep for the 8×8 checkerboard → coordinate-descent polish on the parity contrast. Falls back to a grid sweep, and `calibrate.html` covers the rest |
| 3. per-square signals | `chessv/detect.py` | two vectorised numbers per square per frame: `pf` = fraction of pixels that differ from the **empty board** (**occupancy**), `pv` = brightness of those pixels (**light vs dark wood**). The empty board is not assumed: a first pass builds a per-pixel template of it from the frames in which each square looks least occupied, which removes the illumination gradient and squares whose colour is close to the piece standing on them. `V` is discounted in the deviation because a shadow moves `V` but leaves saturation alone |
| 4. stable states | `chessv/states.py` | frames with a hand over the board are dropped; the rest are grouped into positions with a weighted Hamming distance, so one cell flickering at the threshold doesn't split a state. Thresholds **and** the board orientation are calibrated against the starting position: the 8 possible square-namings are scored against the standard array, and the 180° twin — which scores identically — is resolved by looking at which side actually moves first |
| 5. infer moves | `chessv/infer.py` | beam search over *legal moves only*, scored by how well the resulting position matches the observation (weighted so uncertain cells barely count). Gaps of up to 3 plies are allowed with a small penalty, and an observation can be skipped entirely when it can't be explained (a piece being carried mid-air) |
| 6. output | `chessv/cli.py` | `game.pgn`, `meta.json`, `report.md`, `steps.json` |
| 7. site | `chessv/site.py` | one static page per game + an index; frames embedded as base64, so the pages work from `file://` and from GitHub Pages with no build step |

Two ideas do most of the work:

- **The median frame is a free board detector.** Pieces spend the entire video in the same
  few squares, hands sweep across everything, so the temporal median is the empty board.
- **Chess rules are the prior.** The pipeline never guesses a piece position directly — it
  searches *legal move sequences* and keeps the ones that explain the observations. A noisy
  frame can't produce an illegal game.

---

## Quickstart

```bash
git clone https://github.com/marcop96/chessv
cd chessv
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # numpy, opencv, python-chess
brew install ffmpeg                      # or: apt install ffmpeg

python -m chessv run games/2026-12-03-harry-potter/source.mp4 \
    --slug 2026-12-03-harry-potter \
    --config games/2026-12-03-harry-potter/config.json
```

Output:

```
[1/7] 207 frames sampled at 4.0 fps (duration ≈ 51.9s)
  matched filter: side 535px, tilt -2.0°, response 0.72
  board found (matched filter), checkerboard contrast 0.40
[2/7] corners auto: matched filter (contrast 0.40): (72,133) (613,154) (592,691) (61,676)
[3/7] features for 207 frames
  14 stable states (from 207 frames, 157 hand-free)
  orientation: rot0 (start pattern match 98%, White = light wood)
[4/7] thresholds pf>0.35 pv>98 · start match 1.29
[5/7] 12 plies inferred, 0 observation(s) ignored
[7/7] wrote games/.../game.pgn, meta.json, report.md and docs/g/....html
```

Then open `docs/index.html`. About 13 s for a 52 s video on a laptop.

---

## Add your own game

Drop the video anywhere and run one command:

```bash
python -m chessv run my-video.mp4 --slug my-game
```

That writes `games/my-game/` and regenerates `docs/`. To add a title, players, date and
per-move comments, pass a config:

```jsonc
// games/my-game/config.json
{
  "title": "Friday blitz, game 3",
  "date": "2026.01.14",
  "white": "Marco",
  "black": "Luca",
  "result": "*",
  "intro": "Starting position as filmed.",
  "comments": { "5": "The bishop comes out on the long diagonal.", "9": "Check." }
}
```

```bash
python -m chessv run my-video.mp4 --slug my-game --config games/my-game/config.json
```

`comments` is keyed by ply number (or by SAN, both work). Without it the site writes a
neutral description (`castles queenside`, `capture on c6`, `check`, …).

If the board isn't found automatically:

```bash
python -m chessv corners my-video.mp4          # dumps frame-for-calibration.png
open calibrate.html                             # drop the frame, click the 4 corners
python -m chessv run my-video.mp4 --slug my-game \
    --corners "72,133 613,154 592,691 61,676"
```

Click order and orientation don't matter — you click the four corners of the 8×8 playing
area and the pipeline works out which is a8.

Video that doesn't start from move 1? Pass `--start-fen`.

---

## What's automatic, what isn't

**Automatic:** board localisation, rectification, per-square tracking, hand rejection,
state segmentation, detection thresholds, board orientation, side-to-move, move inference,
PGN, the whole website.

**Manual (one line per video):** the 4 corners, if the auto-detector fails. **Optional:**
title/players/comments.

## Honest limits

- **Fixed camera.** The homography is estimated once from the median frame. A camera that
  moves mid-game needs re-estimation (not implemented).
- **Whole board visible**, roughly top-down, reasonably lit. Extreme perspective or a board
  half out of frame is what `calibrate.html` plus a manual `--corners` is for.
- **One board, one game per video**, starting from either the initial position or a FEN you
  pass in.
- **Hands create blind spots.** A move played entirely under a hand has no clean frame; the
  inference fills such gaps with legal moves and the viewer says which plies were inferred
  rather than seen. The demo needed exactly one gap (the first three plies were played under
  a hand) and the search got it right.
- **Promotions and castling** are handled by `python-chess`, but a promotion needs the new
  piece to be visible; a queen appearing on the last rank with no pawn in sight is the
  hardest case for occupancy-only tracking.
- **No piece-type classification.** Only occupancy + piece colour are measured; the piece
  types come out of the legal-move search. It's cheaper and much more robust to lighting,
  but two different legal moves that match the board equally well are decided by the search
  order — those are the plies flagged with a low match score. Promotions are the extreme
  case: the search picks the piece whose presence keeps the continuation legal, and the
  site reports what it chose.
- **Long games need a lower frame rate.** 4 fps is right for a 1-minute clip; for a
  40-minute game use `--fps 1` (still 1 frame every second, but 2 490 frames instead of
  10 000) and `--img-mode files` so the page doesn't carry twenty megabytes of base64.

## Repo layout

```
chessv/                 the package
  video.py              ffmpeg sampling
  board.py              median frame, board search, rectification, the 8 square-namings
  detect.py             per-square occupancy + piece-brightness tensors
  states.py             hand rejection, state segmentation, threshold/orientation calibration
  infer.py              beam search over legal moves, gap filling, SAN annotation
  site.py               static viewer (one page per game + index)
  cli.py                `python -m chessv run|site|corners`
games/<slug>/           config.json, source.mp4, game.pgn, meta.json, steps.json, report.md
docs/                   generated site (GitHub Pages serves this folder)
calibrate.html          click-4-corners helper
site.json               headline/blurb/cards for the index page
```

Everything under `games/*/work/` (extracted frames, feature cache) is gitignored.

## Roadmap

- **Choose the state set globally** instead of merging greedily: right now a state that
  differs from its neighbour by less than ~1.5 weighted cells is dropped as noise. That is
  conservative — on this video it discards two genuinely different positions, so two plies
  show up as "inferred" rather than "seen" even though the video contains them. Running the
  inference over several candidate state sets and keeping the best-scoring game would fix it.
- **Piece-type classification** (shape or a small classifier) to constrain promotions and to
  break ties when two legal moves explain a frame equally well.
- **Camera-motion recovery**: re-estimate the homography when the median stops matching.
- **Use the hand frames**: currently frames with a hand on the board are thrown away; their
  uncovered squares still carry information.
- **Overlay mode**: draw the detected occupancy grid back on the video to debug a bad read.

## Deploy

`docs/` is plain static HTML with the images inlined, so GitHub Pages serves it directly:
**Settings → Pages → Source: GitHub Actions** (the included workflow uploads `docs/` on every
push to `main`).

## License

MIT — see [LICENSE](LICENSE).
