# games/

One folder per game:

```
games/<slug>/
  config.json     # optional: title, players, date, per-move comments
  source.mp4      # the video you recorded
  game.pgn        # generated
  meta.json       # generated: corners, thresholds, orientation, confidence
  steps.json      # generated: one entry per ply + the embedded video stills
  report.md       # generated: human-readable summary
  work/           # generated caches (gitignored)
```

## Adding a game

```bash
# 1. put the video in place
cp ~/Downloads/my-game.mp4 games/my-game/source.mp4
mkdir -p games/my-game && cp ~/Downloads/my-game.mp4 games/my-game/source.mp4

# 2. (optional) describe it
cat > games/my-game/config.json <<'JSON'
{
  "title": "Friday blitz, game 3",
  "date": "2026.01.14",
  "white": "Marco",
  "black": "Luca",
  "comments": { "9": "Check on the long diagonal." }
}
JSON

# 3. run it (finds the board, infers the moves, rebuilds docs/)
python -m chessv run games/my-game/source.mp4 --slug my-game \
    --config games/my-game/config.json
```

Then open `docs/index.html` — your game is a card on the front page.

### Rules of thumb for the recording

- put the phone on something stable and film straight down-ish;
- keep the whole board in frame for the entire game;
- don't move the phone mid-game (the board transform is estimated once);
- anything is fine for the hands — occlusion is detected and handled;
- if the game doesn't start from the initial position, pass `--start-fen "<FEN>"`.
