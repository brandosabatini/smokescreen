# Smokescreen: Pro VALORANT Utility Scout

Smokescreen is a scouting tool for VALORANT coaches. It answers one question fast:
**where will this opponent put their utility, how often, and when?**

It reads every pro ability cast in the Sky's The Limit 2026 GRID dataset (1.4M casts,
2,081 maps, 2025-2026) and turns them into:

- **Heatmaps** of estimated placement for placeable sentinel utility (Cypher trapwires,
  Killjoy alarm bots and turrets, Vyse walls, Chamber trademarks, Deadlock sensors), and
  cast positions for smokes, recon, flashes and stalls.
- **Ranked hotspots** with hard numbers: "26/81 defense rounds (32%)", a 95% confidence
  interval, the players and agents responsible, and the usual round-time window.
- **A printable scouting report** per team and map, with a suggested counter for each pattern.

Filters: team, map, side, utility type, ability, player, round-time window, patch.

Built for Category 1 (VALORANT tactical scouting) of the Cloud9 x JetBrains
"Sky's The Limit" hackathon.

## Run it

Requirements: Python 3.10+, `numpy`, `zstandard`.

```bash
git clone https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git   # the data (do not commit it)
git clone <this repo> smokescreen
cd smokescreen
pip install -r requirements.txt
python -m scout.ingest      # ~4 min on 4 cores: scans the GRID feeds, joins the ability supplement
python -m scout.store       # ~10 s: builds the columnar cache
python -m scout.server      # open http://localhost:8765
```

The data folder defaults to `../stl-hackathon-2026-grid-starter`; set `STL_DATA_DIR` or pass `--data` to change it.
Everything derived from the data is written to `.cache/`, which is git-ignored, as the data licence requires.

## How it works

1. **Ingest** (`scout/ingest.py`): streams each GRID series feed, parsing only round-structure events
   (round start, freeze-time end, round winner, spike plant), then joins the Cloud9 ability supplement
   (exact caster position and aim) and `meta/rosters.csv` to attach team, player, agent, side, round
   and seconds-since-round-start to every cast. Rolled-back games are dropped.
2. **Placement estimate** (`scout/store.py`): GRID records where the caster stood, not where the utility
   landed. For placeable utility we project the aim ray from eye height onto the floor and clamp it to
   the ability's placement reach. Thrown or remotely targeted utility keeps its cast position.
3. **Hotspots** (`scout/analysis.py`): a greedy density-peak search over distinct rounds (not raw casts,
   so one player spamming an ability in one round counts once). Each hotspot reports rounds used out of
   rounds played on that side, with a Wilson 95% interval so coaches can judge small samples.
4. **Map backdrop**: drawn from where pro players stood, so no game art is shipped.

## Licence

Code: MIT (see `LICENSE`). Data: not included; GRID/Cloud9 hackathon licence, see the data repository.
