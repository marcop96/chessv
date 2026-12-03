PY ?= python3

.PHONY: install site run clean help

help:
	@echo "make install   # pip install -r requirements.txt"
	@echo "make site      # rebuild docs/ from games/*"
	@echo "make run GAME=games/my-game/source.mp4 SLUG=my-game"
	@echo "make serve     # preview docs/ on http://localhost:8000"

install:
	$(PY) -m pip install -r requirements.txt

site:
	$(PY) -m chessv site

run:
	$(PY) -m chessv run $(GAME) --slug $(SLUG)

serve:
	cd docs && $(PY) -m http.server 8000

clean:
	rm -rf games/*/work __pycache__ chessv/__pycache__
