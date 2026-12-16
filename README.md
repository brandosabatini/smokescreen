# Smokescreen: pro VALORANT scouting for Cloud9

**Where will this opponent put their utility, where does their Operator play, how early can we
call their site, and what have they changed since we last looked?**

Smokescreen turns every pro utility cast, kill and loadout in the Sky's The Limit 2026 GRID
dataset (1.4M casts, 297k kills, 2,081 maps, VCT Americas + Game Changers 2025-2026) into a
scouting dossier a coach can read in five minutes. Every number on screen comes with its
evidence: rounds used out of rounds played, maps, and a 95% interval.

**Judge demo:** https://brandosabatini.github.io/smokescreen/ (precomputed for the 12 VCT Americas
teams, Cloud9 GC and its opponents; run it locally for every team and every filter).

Built for **Category 1: VALORANT Tactical Scouting, Utility Placement & Operator Profiler** of the
Cloud9 x JetBrains "Sky's The Limit" hackathon. It covers both featured blueprints (Utility
Placement & Ability Analysis, Operator Tendency & Sniper Profiler) and adds two things we did not
see in other scouting tools: a cross-validated **site-tell model** and **drift alerts**.

Developed and tested in **PyCharm** (shared run configurations in `.run/`); see
[JETBRAINS.md](JETBRAINS.md) for what was built with which tool.

| Utility | Operator |
| --- | --- |
| ![Utility hotspots](docs/img/utility.png) | ![Operator profiler](docs/img/operator.png) |
| **Site tells** | **What changed** |
| ![Site tells](docs/img/tells.png) | ![Drift alerts](docs/img/drift.png) |

## What a coach gets

1. **Utility** · heatmaps and ranked hotspots for placeable sentinel utility (Cypher trapwires,
   Killjoy bots and turrets, Vyse walls, Chamber trademarks, Deadlock sensors), recon, smokes,
   flashes and stalls, named by callout: *"Zellsis (Vyse) sets Razorvine at C Site in 58/157 Lotus
   defense rounds (37%, CI 30-45%), during the buy phase."* Filters: side, utility type, ability,
   player, round-time window, patch.
2. **Operator** · who walks out with the Operator and how often, where its kills happen and when,
   how often it takes first blood, and where the Operator player dies and to what: *"MIBR walk out
   with an Operator in 37/84 Icebox defense rounds (44%); aspas carries it in 100% of them. It takes
   the round's first kill in 9/37 Operator rounds. It dies most at A Screen, usually to a Vandal:
   the spot to contest it."*
3. **Site tells** · *"Sentinels' site on Lotus is readable by 30s: 66% of 95 held-out attack
   rounds vs 48% by always guessing their favourite site. Strongest tell: Prowler from A Root
   before 9s -> A in 10/11 rounds."* A readability curve shows how early the call can be made.
   Across all 121 team-map pairs in the demo the model reaches **69% vs 49%** for the baseline by
   30s, scored on 5,133 attack rounds it never trained on.
4. **What changed** · each hotspot's usage in the team's last 4 maps vs before, as an alerting
   rule (|change| >= 20 points and p < 0.10): *"NEW: Shear at B Site, 16/117 rounds before -> 22/40
   recently."* Plus agent swaps per player.
5. **Dossier** · one printable page per opponent and map: site read, recent changes, top
   utility patterns per side with a counter for each, and **which Cloud9 player can answer it**
   with the agent they actually played on that map.
6. **Self-scout** · one click runs all of it on Cloud9 (or Cloud9 GC): what an opponent's analyst
   can learn about us.

## Run it

Requirements: Python 3.10+, `numpy`, `zstandard`. No GPU, no external services.

```bash
git clone https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git   # the data (never commit it)
git clone https://github.com/brandosabatini/smokescreen.git
cd smokescreen
pip install -r requirements.txt
python -m scout.ingest      # ~6 min on 4 cores: streams the GRID feeds, joins the ability supplement
python -m scout.store       # ~20 s: builds the columnar cache
python -m scout.server      # open http://localhost:8765
```

The data folder defaults to `../stl-hackathon-2026-grid-starter`; set `STL_DATA_DIR` or pass `--data`.
Everything derived from the data goes to `.cache/` (git-ignored), as the data licence requires.

In **PyCharm / IntelliJ IDEA**: open the folder, and the shared run configurations in `.run/`
(*Ingest GRID data*, *Build store*, *Smokescreen server*, *Tests*, *Export judge demo*) appear in
the run menu.

Tests need no data: they generate a synthetic GRID-shaped dataset with planted patterns and check
that every analysis finds exactly those.

```bash
pip install pytest && python -m pytest -q
```

To rebuild the judge demo: `python -m scout.export` (writes aggregated results only to `web/static/`).

## How it works

Short version below; the full write-up with the statistics, the model and its validation is in
**[METHODOLOGY.md](METHODOLOGY.md)**.

- **Ingest** (`scout/ingest.py`) streams each GRID series feed, parsing only round structure,
  freeze-time full states (for loadouts), kills and plants, then joins the Cloud9 ability supplement
  (caster position and aim) and `meta/rosters.csv`. Rolled-back games are dropped.
- **Callouts** (`scout/callouts.py`) name every position after the nearest map callout and label
  each plant's site (A/B/C).
- **Hotspots** (`scout/analysis.py`) are density peaks counted in distinct rounds, not casts, with
  Wilson 95% intervals.
- **Operator** (`scout/operator.py`) uses the inventory at the moment the round goes live.
- **Site tells** (`scout/tells.py`): binary features "(ability) from (callout)" and "kill/death in
  (callout)" before a cut-off, an L2 multinomial logistic model that blends league knowledge
  (trained on the other teams) with the team's own habits, scored leave-one-map-out. Utility from
  8 s before the plant is never used.
- **Drift** (`scout/drift.py`): two-proportion z-test per hotspot, recent maps vs earlier.
- **Map backdrop** is drawn from where pro players stood, so no game art is shipped.

## Built with

Python (numpy, zstandard, standard-library HTTP server), vanilla JavaScript + Canvas/SVG, pytest,
GitHub Actions, GitHub Pages. JetBrains tooling: see [JETBRAINS.md](JETBRAINS.md). How AI helped
build it: [AI_WORKFLOW.md](AI_WORKFLOW.md).

## Data and licences

- Code: MIT (see `LICENSE`).
- Match data: **not included.** GRID esports feeds and the Cloud9 ability supplement, under the
  Sky's The Limit 2026 hackathon data licence; get them from the data repository above. The judge
  demo in `web/static/` holds only aggregated results (binned heatmaps, counts, rates, intervals,
  model scores) and six example rounds per team and map.
- Callout names and positions (`data/callouts.json`): valorant-api.com, via the MIT-licensed
  [ValoMapper](https://github.com/Shafin-A/ValoMapper) project.
- VALORANT is a trademark of Riot Games, Inc. This project is not endorsed by Riot Games or Cloud9.
