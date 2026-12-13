# Smokescreen: guidelines for Junie and other coding agents

Smokescreen is a VALORANT scouting tool for pro coaches, built on the Sky's The Limit 2026
GRID hackathon data. Read README.md and METHODOLOGY.md first.

## Hard rules
- **Never commit the GRID data or anything derived from it per cast or per event.** The data
  lives next to the project (`../stl-hackathon-2026-grid-starter`, or `$STL_DATA_DIR`); the
  cache it builds lives in `.cache/` (git-ignored). Check `git diff --cached --name-only` before
  every commit. Only aggregated results (`web/static/`, built by `python -m scout.export`) may be
  committed.
- **Code decides, text explains.** Every number shown to a coach comes from code in `scout/`
  with its sample size (rounds, maps) and, for rates, a Wilson 95% interval. No generated
  prose without the numbers behind it.
- **Honest evaluation.** Models are scored only on maps they were not trained on
  (leave-one-map-out). Utility cast within 8 s of the plant is never used as evidence of the site.
- Keep the backend standard library + numpy + zstandard. The front-end is vanilla JS with no
  build step.

## Layout
- `scout/ingest.py`  GRID feeds + ability supplement -> `.cache/games/*.json`
- `scout/store.py`   columnar numpy store (casts, kills, loadouts)
- `scout/analysis.py` filters, heatmaps, utility hotspots (density peaks over rounds)
- `scout/operator.py` Operator profiler
- `scout/tells.py`   site tells + cross-validated site model
- `scout/drift.py`   recent-vs-earlier alerts
- `scout/report.py`  dossier text, counters and our-team answers
- `scout/server.py`  JSON API + static files
- `scout/export.py`  static judge demo
- `web/`             UI (works against the API or `web/static/`)
- `tests/`           synthetic GRID-shaped data with planted patterns; `python -m pytest -q`

## Before you finish a change
1. `python -m pytest -q` passes (no data needed).
2. `node --check web/app.js` passes.
3. If the change affects outputs, rebuild with the run configurations in `.run/` and look at the
   view in the browser.
