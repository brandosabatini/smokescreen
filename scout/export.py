"""Static judge demo: precompute every view for a set of teams into web/static/.

    python -m scout.export [--out web/static] [--jobs 4]

The output holds only aggregated results (heatmaps binned to 128x128, hotspot counts,
rates and intervals, model accuracies) plus a handful of example rounds per team and map
for the "replay" panel: the small excerpt the data licence allows for demonstrating the
project to judges. No per-cast rows, kills or raw GRID events are exported.
The full tool, with every team and filter, runs locally on the GRID data (see README).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import time
from collections import Counter
from multiprocessing import Pool
from urllib.parse import quote

import numpy as np

from .server import Engine
from .store import Store

ROOT = pathlib.Path(__file__).resolve().parent.parent
VCT_TEAMS = ["Cloud9", "Sentinels", "G2 Esports", "MIBR (1)", "NRG", "100 Thieves", "KRÜ Esports",
             "Leviatán Esports", "Evil Geniuses", "LOUD (1)", "FURIA", "2GAME eSports"]
CATEGORIES = ["Placeable", "Recon", "Smoke", "Flash", "Stall"]
MIN_MAP_GAMES = 3
RECENT_EXAMPLES = 6

E: Engine | None = None


def _init():
    global E
    E = Engine(Store.get())


def sparse_heat(q: dict) -> dict:
    """Replace the dense base64 heatmap with [index, count] pairs and drop per-cast dots."""
    import base64
    q = dict(q)
    if "heat" in q:
        h = np.frombuffer(base64.b64decode(q.pop("heat")), dtype=np.uint16)
        nz = np.flatnonzero(h)
        q["heat_sparse"] = [[int(i), int(h[i])] for i in nz]
    q.pop("dots", None)
    return q


def write(out: pathlib.Path, rel: str, obj):
    p = out / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")


def job(args):
    out, tid, mp, us_list = args
    out = pathlib.Path(out)
    t0 = time.time()
    t = quote(tid, safe="")
    for side in ("D", "A"):
        for cat in CATEGORIES:
            q = E.query({"team": tid, "map": mp, "side": side, "category": cat, "view": "placement"})
            write(out, f"query/{t}/{mp}/{side}/{cat}.json", sparse_heat(q))
        write(out, f"operator/{t}/{mp}/{side}.json", E.operator(tid, mp, side))
        write(out, f"drift/{t}/{mp}/{side}.json", E.drift(tid, mp, side))
    tells = dict(E.tells(tid, mp))
    if "recent" in tells:
        tells["recent"] = tells["recent"][-RECENT_EXAMPLES:]
    write(out, f"tells/{t}/{mp}.json", tells)
    for u in list(dict.fromkeys(us_list + [None])):
        rep = dict(E.report(tid, mp, u))
        if isinstance(rep.get("tells"), dict) and "recent" in rep["tells"]:
            rep["tells"] = {k: v for k, v in rep["tells"].items() if k != "recent"}
        write(out, f"report/{t}/{mp}/{quote(u or 'none', safe='')}.json", rep)
    return tid, mp, time.time() - t0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "web" / "static"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--teams", nargs="*", help="team names (default: VCT Americas + Cloud9 GC and its opponents)")
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    eng = Engine(Store.get())
    sc, s = eng.scout, eng.scout.s
    cat = sc.catalogue()
    by_name = {t["name"]: t for t in cat["teams"]}
    c9 = by_name.get("Cloud9")
    c9gc = by_name.get("Cloud9 GC")
    names = a.teams or list(VCT_TEAMS)
    if not a.teams and c9gc:
        names.append("Cloud9 GC")
        opp = Counter(t for g in s.games if c9gc["id"] in g["teams"] for t in g["teams"] if t != c9gc["id"])
        names += [s.teams[t] for t, n in opp.most_common(6) if n >= 2]
    teams = [by_name[n] for n in names if n in by_name]

    jobs, exported = [], []
    for t in teams:
        maps = [int(m) for m, n in t["map_games"].items() if n >= MIN_MAP_GAMES]
        if not maps:
            continue
        exported.append(t | {"map_ids": maps})
        us_ids = [x["id"] for x in (c9, c9gc) if x and x["id"] != t["id"]]
        jobs += [(str(out), t["id"], m, us_ids) for m in maps]
    print(f"exporting {len(exported)} teams, {len(jobs)} team-map pairs to {out}")

    for m in range(len(s.maps)):
        write(out, f"backdrop/{m}.json", eng.backdrop(m))
    keep_ids = {t["id"] for t in exported} | {x["id"] for x in (c9, c9gc) if x}
    catalogue = cat | {"static": True, "default_team": "Sentinels",
                       "teams": [t for t in exported] + [t for t in cat["teams"] if t["id"] in keep_ids and t["id"] not in {e["id"] for e in exported}],
                       "abilities": [], "patches": [],
                       "generated": time.strftime("%Y-%m-%d")}
    write(out, "catalogue.json", catalogue)

    t0 = time.time()
    with Pool(a.jobs, initializer=_init) as pool:
        for i, (tid, mp, dt) in enumerate(pool.imap_unordered(job, jobs), 1):
            if i % 10 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} done ({time.time() - t0:.0f}s)", flush=True)
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"done: {size / 1e6:.1f} MB in {out}")


if __name__ == "__main__":
    main()
