"""Build a compact, local cache of VALORANT utility casts from the GRID hackathon data.

Reads the GRID series feeds (only the round-structure events, filtered by substring
before JSON parsing so the 160 GB of uncompressed feed is scanned quickly) and joins
them with the ability supplement (cast position + aim) and meta/rosters.csv.

Output goes to .cache/ (git-ignored: it is derived from licensed data).

    python -m scout.ingest [--data ../stl-hackathon-2026-grid-starter] [--jobs 4]
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import os
import pathlib
import sys
from datetime import datetime
from multiprocessing import Pool

import zstandard

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = pathlib.Path(os.environ.get("SMOKESCREEN_CACHE") or ROOT / ".cache")

ROUND_KEYS = (
    '"game-started-round"',
    '"round-ended-freezetime"',
    '"team-won-round"',
    '"player-completed-plantBomb"',
    '"player-killed-player"',
    '"series-started-game"',
    '"series-!started-game"',
    '"grid-started-feed"',
)


def data_dir(arg: str | None) -> pathlib.Path:
    p = arg or os.environ.get("STL_DATA_DIR") or str(ROOT.parent / "stl-hackathon-2026-grid-starter")
    return pathlib.Path(p).resolve()


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def read_jsonl_zst(path: pathlib.Path, keys=None):
    with zstandard.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if keys is None or any(k in line for k in keys):
                yield json.loads(line)


def parse_feed(path: pathlib.Path) -> dict:
    """Return {game_id: {map, bounds, rounds: [...]}} for valid (not rolled back) games."""
    games: dict[str, dict] = {}
    rolled_back: set[str] = set()
    session = 0
    for env in read_jsonl_zst(path, ROUND_KEYS):
        t_env = ts(env["occurredAt"])
        for e in env["events"]:
            t = e["type"]
            if t == "grid-started-feed":
                session += 1
            elif t == "series-!started-game":
                rolled_back.add(e["target"]["id"])
            elif t == "game-started-round":
                g = e["actor"]["state"]
                gid = g["id"]
                game = games.setdefault(gid, {"map": g["map"]["name"], "bounds": g["map"].get("bounds"),
                                              "session": session, "rounds": {}})
                rs = e["target"]["state"]
                n = rs["sequenceNumber"]
                sides = {tm["id"]: tm.get("side") for tm in rs.get("teams", []) if tm.get("side")}
                names = {tm["id"]: tm.get("name") for tm in rs.get("teams", [])}
                game["rounds"][n] = {"n": n, "start": t_env, "live": None, "sides": sides, "names": names,
                                     "winner": None, "winType": None, "plant": None,
                                     "loadout": {}, "kills": []}
            elif t == "round-ended-freezetime":
                rid = e["actor"]["state"]["id"] if "state" in e["actor"] else e["actor"]["id"]
                n = int(str(rid).split("-")[-1])
                gid = _game_id(e)
                if gid in games and n in games[gid]["rounds"]:
                    r = games[gid]["rounds"][n]
                    r["live"] = t_env
                    r["loadout"] = _loadouts(e.get("seriesState") or {}, gid)
                    if not r["sides"]:
                        r["sides"] = {tm["id"]: tm.get("side") for tm in e["actor"]["state"].get("teams", []) if tm.get("side")}
            elif t == "team-won-round":
                gid = _game_id(e)
                n = e["target"]["state"]["sequenceNumber"]
                if gid in games and n in games[gid]["rounds"]:
                    r = games[gid]["rounds"][n]
                    r["winner"] = e["actor"]["id"]
                    wt = [tm for tm in e["target"]["state"].get("teams", []) if tm.get("won")]
                    r["winType"] = wt[0].get("winType") if wt else None
                    if e["actor"]["state"].get("side"):
                        r["sides"].setdefault(e["actor"]["id"], e["actor"]["state"]["side"])
            elif t == "player-completed-plantBomb":
                gid = _game_id(e)
                pos = (e["actor"].get("state", {}).get("game") or {}).get("position")
                if gid in games and games[gid]["rounds"] and pos:
                    n = max(games[gid]["rounds"])
                    games[gid]["rounds"][n]["plant"] = {"t": t_env, "x": pos["x"], "y": pos["y"],
                                                        "team": e["actor"]["state"].get("teamId")}
            elif t == "player-killed-player":
                gid = _game_id(e)
                if gid in games and games[gid]["rounds"]:
                    a, v = e["actor"], e["target"]
                    ap = ((a.get("state") or {}).get("game") or {}).get("position")
                    vp = ((v.get("state") or {}).get("game") or {}).get("position")
                    rd = (a.get("stateDelta") or {}).get("round") or {}
                    weapon = next(iter(rd.get("weaponKills") or {}), None)
                    n = max(games[gid]["rounds"])
                    games[gid]["rounds"][n]["kills"].append({
                        "t": t_env, "k": a.get("id"), "v": v.get("id"), "w": weapon, "fk": bool(rd.get("firstKill")),
                        "kx": ap and ap["x"], "ky": ap and ap["y"], "vx": vp and vp["x"], "vy": vp and vp["y"]})
    for gid in rolled_back:
        games.pop(gid, None)
    return games


PRIMARY = ("operator", "outlaw", "marshal", "vandal", "phantom", "guardian", "bulldog", "odin", "ares",
           "judge", "bucky", "spectre", "stinger")


def _loadouts(state: dict, gid: str) -> dict:
    """{player_id: [primary weapon or best sidearm, loadout value]} at the moment the round goes live."""
    out = {}
    for g in state.get("games") or []:
        if g.get("id") != gid:
            continue
        for tm in g.get("teams") or []:
            for pl in tm.get("players") or []:
                items = [i.get("id") for i in ((pl.get("inventory") or {}).get("items") or [])]
                prim = next((w for w in PRIMARY if w in items), None)
                if prim is None:
                    prim = next((i for i in items if i not in ("melee", "spike", None)), None)
                out[pl.get("id")] = [prim, pl.get("loadoutValue")]
    return out


def _game_id(e) -> str | None:
    for g in (e.get("seriesStateDelta") or {}).get("games", []) or []:
        return g.get("id")
    return None


def load_rosters(dd: pathlib.Path) -> dict:
    out: dict[tuple, dict] = {}
    with open(dd / "meta" / "rosters.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["title"] != "val":
                continue
            out[(r["game_id"], r["player_id"])] = {"team": r["team_id"], "team_name": r["team_name"],
                                                    "player": r["player_name"], "agent": r["character_name"]}
    return out


_ROSTERS: dict = {}


def _init(dd: str):
    global _ROSTERS
    _ROSTERS = load_rosters(pathlib.Path(dd))


def process_series(args) -> list[dict]:
    dd, row = args
    dd = pathlib.Path(dd)
    if not row.get("ability_supplement"):
        return []
    try:
        games = parse_feed(dd / row["file"])
    except Exception as ex:  # a broken feed should not stop the whole build
        print(f"feed {row['series_id']}: {ex}", file=sys.stderr)
        return []
    casts_by_game: dict[str, list] = {}
    for c in read_jsonl_zst(dd / row["ability_supplement"]):
        if c["game_id"] in games:
            casts_by_game.setdefault(c["game_id"], []).append(c)
    out = []
    for gid, g in games.items():
        rounds = [g["rounds"][k] for k in sorted(g["rounds"])]
        if not rounds:
            continue
        starts = [r["start"] for r in rounds]
        team_ids = sorted({tid for r in rounds for tid in r["sides"]})
        names = {}
        for r in rounds:
            names.update({k: v for k, v in r["names"].items() if v})
        casts = []
        for c in casts_by_game.get(gid, []):
            q = c["quality"]
            if q == "missing_both" or not c.get("interpolated"):
                continue
            if q == "gap_exceeded":
                fb, fa = c.get("frame_before"), c.get("frame_after")
                fr = min([f for f in (fb, fa) if f], key=lambda f: abs(f["offset_ms"]))
                pos, view = fr["position"], fr["view"]
            else:
                pos, view = c["interpolated"]["position"], c["interpolated"]["view"]
            t = ts(c["occurred_at"])
            i = bisect.bisect_right(starts, t) - 1
            if i < 0:
                continue
            r = rounds[i]
            ro = _ROSTERS.get((gid, c["player_id"]))
            if not ro:
                continue
            side = r["sides"].get(ro["team"])
            if side not in ("attacker", "defender"):
                continue
            live = r["live"]
            casts.append({
                "r": r["n"], "tid": ro["team"], "pl": ro["player"], "ag": ro["agent"],
                "ab": c.get("ability"), "sl": c["slot"], "sd": "A" if side == "attacker" else "D",
                "t": round(t - live, 2) if live else None,  # seconds since round went live (<0 = buy phase)
                "x": round(pos["x"]), "y": round(pos["y"]), "z": round(pos["z"]),
                "vx": round(view["x"], 3), "vy": round(view["y"], 3), "vz": round(view["z"], 3),
                "lr": 1 if (c.get("frame_after") and c.get("frame_before") and
                            c["frame_after"]["offset_ms"] - c["frame_before"]["offset_ms"] > 600) else 0,
            })
        out.append({
            "series": row["series_id"], "event": row["event"], "stage": row["stage"],
            "date": row["scheduled_start"][:10], "game": gid, "map": g["map"], "bounds": g["bounds"],
            "teams": {tid: names.get(tid) for tid in team_ids},
            "rounds": [{"n": r["n"], "sides": r["sides"], "w": r["winner"], "wt": r["winType"],
                        "lo": _round_loadout(r, gid), "k": _round_kills(r, gid),
                        "plant": ({"x": round(r["plant"]["x"]), "y": round(r["plant"]["y"]),
                                   "t": round(r["plant"]["t"] - r["live"], 1) if r["live"] else None}
                                  if r["plant"] else None)} for r in rounds],
            "casts": casts,
        })
    return out


def _round_loadout(r: dict, gid: str) -> dict:
    out = {}
    for pid, (w, val) in r.get("loadout", {}).items():
        ro = _ROSTERS.get((gid, pid))
        if ro:
            out[ro["player"]] = [w, val]
    return out


def _round_kills(r: dict, gid: str) -> list:
    out = []
    live = r.get("live")
    for k in r.get("kills", []):
        kr, vr = _ROSTERS.get((gid, k["k"])), _ROSTERS.get((gid, k["v"]))
        if not kr or not vr or k["kx"] is None or k["vx"] is None:
            continue
        out.append({"t": round(k["t"] - live, 2) if live else None, "k": kr["player"], "kt": kr["team"],
                    "v": vr["player"], "vt": vr["team"], "w": k["w"], "fk": 1 if k["fk"] else 0,
                    "kx": round(k["kx"]), "ky": round(k["ky"]), "vx": round(k["vx"]), "vy": round(k["vy"])})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--limit", type=int, default=0, help="only the first N series (for testing)")
    a = ap.parse_args(argv)
    dd = data_dir(a.data)
    with open(dd / "val" / "series.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if a.limit:
        rows = rows[: a.limit]
    (CACHE / "games").mkdir(parents=True, exist_ok=True)
    n_games = n_casts = 0
    index = []
    with Pool(a.jobs, initializer=_init, initargs=(str(dd),)) as pool:
        for i, games in enumerate(pool.imap_unordered(process_series, [(str(dd), r) for r in rows], chunksize=1)):
            for g in games:
                (CACHE / "games" / f"{g['game']}.json").write_text(json.dumps(g, separators=(",", ":")))
                index.append({k: g[k] for k in ("series", "event", "stage", "date", "game", "map", "teams")}
                             | {"n_rounds": len(g["rounds"]), "n_casts": len(g["casts"])})
                n_games += 1
                n_casts += len(g["casts"])
            if (i + 1) % 25 == 0:
                print(f"{i + 1}/{len(rows)} series, {n_games} games, {n_casts} casts", flush=True)
    index.sort(key=lambda g: (g["date"], g["series"]))
    (CACHE / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    print(f"done: {n_games} games, {n_casts} casts -> {CACHE}")


if __name__ == "__main__":
    main()
