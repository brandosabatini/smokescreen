"""Synthetic GRID-shaped dataset for the tests: no licensed data is needed or shipped.

It writes the same layout as the hackathon data repository (series.csv, meta/*.csv,
zstd JSON Lines feeds and ability supplements) with patterns planted on purpose, so the
tests can check that Smokescreen finds exactly what was planted:

* Bravo (defense) sets a Cypher trapwire at A Main in 75% of defense rounds.
* Alpha (attack) smokes from A Lobby (Omen Dark Cover) at ~6s in every A round and from
  B Lobby in every B round: a perfect site tell.
* Bravo's player "bOp" walks out with an Operator in every defense round and gets kills at
  Mid Top 8-14s into the round.
* In the last 2 maps Bravo adds a Killjoy turret at B Site that it never used before (drift).
* One extra game is started and rolled back (series-!started-game): it must be dropped.
"""
from __future__ import annotations

import csv
import io
import json
import pathlib
import random
from datetime import datetime, timedelta, timezone

import zstandard

MAP = "ascent"
# world positions (cm) close to Ascent callouts in data/callouts.json
POS = {
    "A Main": (5321.6, -4710.1), "A Lobby": (4489.0, -3014.1), "A Site": (6153.6, -6626.2),
    "B Lobby": (-1983.7, -3590.0), "B Site": (-2344.1, -7548.5), "Mid Top": (2753.9, -2129.6),
    "Attacker Spawn": (60.0, 50.0), "Defender Spawn": (1995.2, -9744.9), "B Main": (-1983.7, -5840.8),
}
TEAMS = {"1": "Alpha", "2": "Bravo"}
PLAYERS = {
    "1": [("a1", "aSmoke", "omen"), ("a2", "aDuel", "jett"), ("a3", "aInit", "sova"), ("a4", "aSent", "killjoy"), ("a5", "aFlex", "kay/o")],
    "2": [("b1", "bCyph", "cypher"), ("b2", "bOp", "chamber"), ("b3", "bKj", "killjoy"), ("b4", "bInit", "fade"), ("b5", "bSmk", "viper")],
}
N_GAMES = 8
ROUNDS = 12  # Alpha attacks every round in this toy world


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def jitter(p, rng, r=120):
    return (p[0] + rng.uniform(-r, r), p[1] + rng.uniform(-r, r))


def write_zst(path: pathlib.Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    cctx = zstandard.ZstdCompressor()
    with open(path, "wb") as fh, cctx.stream_writer(fh) as w:
        for row in rows:
            w.write((json.dumps(row) + "\n").encode())


def build(root: pathlib.Path, seed: int = 7) -> pathlib.Path:
    rng = random.Random(seed)
    root.mkdir(parents=True, exist_ok=True)
    series_rows, roster_rows, game_rows = [], [], []
    start = datetime(2026, 1, 10, 18, 0, tzinfo=timezone.utc)
    site_plan = [rng.random() < 0.55 for _ in range(N_GAMES * ROUNDS)]  # True = A

    for gi in range(N_GAMES):
        sid = str(9000 + gi)
        gid = f"g{gi}"
        t0 = start + timedelta(days=gi * 3)
        envs, casts = [], []
        seq = 0

        def env(t, *events):
            nonlocal seq
            seq += 1
            envs.append({"id": f"e{sid}-{seq}", "occurredAt": iso(t), "seriesId": sid, "sequenceNumber": seq,
                         "events": [dict(ev, id=f"ev{sid}-{seq}-{k}") for k, ev in enumerate(events)]})

        def delta(g=gid):
            return {"id": sid, "games": [{"id": g}]}

        env(t0, {"type": "grid-started-feed"})
        if gi == 0:  # an abandoned attempt that is rolled back
            env(t0, {"type": "game-started-round", "actor": {"state": {"id": "dead", "map": {"name": MAP}}},
                     "target": {"state": {"sequenceNumber": 1, "teams": [{"id": "1", "side": "attacker", "name": "Alpha"},
                                                                         {"id": "2", "side": "defender", "name": "Bravo"}]}}})
            env(t0, {"type": "series-!started-game", "target": {"id": "dead"}})
            for t, (pid, _, _) in zip(range(3), PLAYERS["2"]):
                casts.append({"game_id": "dead", "player_id": pid, "ability": "trapwire", "slot": "ABILITY_1",
                              "occurred_at": iso(t0), "quality": "ok",
                              "interpolated": {"position": {"x": 0, "y": 0, "z": 0}, "view": {"x": 1, "y": 0, "z": -0.5}}})
        for rn in range(1, ROUNDS + 1):
            rs = t0 + timedelta(minutes=2 * rn)
            live = rs + timedelta(seconds=30)
            sides = [{"id": "1", "side": "attacker", "name": "Alpha"}, {"id": "2", "side": "defender", "name": "Bravo"}]
            env(rs, {"type": "game-started-round",
                     "actor": {"state": {"id": gid, "map": {"name": MAP, "bounds": {"min": {"x": -9000, "y": -11000}, "max": {"x": 9000, "y": 1000}}}}},
                     "target": {"state": {"sequenceNumber": rn, "teams": sides}}})
            players = []
            for tid, pl in PLAYERS.items():
                for pid, name, agent in pl:
                    inv = ["melee", "classic", "operator" if pid == "b2" else "vandal"]
                    players.append((tid, {"id": pid, "inventory": {"items": [{"id": i} for i in inv]}, "loadoutValue": 4500}))
            state = {"games": [{"id": gid, "teams": [{"id": tid, "players": [p for t, p in players if t == tid]} for tid in TEAMS]}]}
            env(live, {"type": "round-ended-freezetime", "actor": {"state": {"id": f"round-{rn}", "teams": sides}},
                       "seriesState": state, "seriesStateDelta": delta(), "includesFullState": True})

            go_a = site_plan[gi * ROUNDS + rn - 1]
            # Alpha's smoker: the tell, ~6s after the round goes live
            lobby = POS["A Lobby"] if go_a else POS["B Lobby"]
            x, y = jitter(lobby, rng)
            casts.append(_cast(gid, "a1", "dark-cover", live + timedelta(seconds=rng.uniform(4, 8)), x, y, rng))
            # noise utility that says nothing about the site
            x, y = jitter(POS["Attacker Spawn"], rng, 300)
            casts.append(_cast(gid, "a3", "recon-bolt", live + timedelta(seconds=rng.uniform(1, 12)), x, y, rng))
            # Bravo's trapwire at A Main in 75% of rounds, set in the buy phase
            if rng.random() < 0.75:
                x, y = jitter(POS["A Main"], rng, 60)
                casts.append(_cast(gid, "b1", "trapwire", live - timedelta(seconds=rng.uniform(5, 20)), x, y, rng, aim_down=True))
            # NEW in the last two maps: Killjoy turret at B Site
            if gi >= N_GAMES - 2:
                x, y = jitter(POS["B Site"], rng, 60)
                casts.append(_cast(gid, "b3", "turret", live - timedelta(seconds=rng.uniform(3, 15)), x, y, rng, aim_down=True))
            # Bravo's Operator: a kill from Mid Top 8-14s in, in 2 of 3 rounds
            if rn % 3:
                kx, ky = jitter(POS["Mid Top"], rng, 80)
                vx, vy = jitter(POS["A Lobby"], rng, 200)
                victim = PLAYERS["1"][rn % 5][0]
                env(live + timedelta(seconds=rng.uniform(8, 14)),
                    {"type": "player-killed-player", "seriesStateDelta": delta(),
                     "actor": {"id": "b2", "state": {"game": {"position": {"x": kx, "y": ky}}},
                               "stateDelta": {"round": {"weaponKills": {"operator": 1}, "firstKill": True}}},
                     "target": {"id": victim, "state": {"game": {"position": {"x": vx, "y": vy}}}}})
            # the Operator player dies at Mid Top in every third round
            else:
                vx, vy = jitter(POS["Mid Top"], rng, 80)
                env(live + timedelta(seconds=rng.uniform(15, 25)),
                    {"type": "player-killed-player", "seriesStateDelta": delta(),
                     "actor": {"id": "a2", "state": {"game": {"position": {"x": vx + 900, "y": vy}}},
                               "stateDelta": {"round": {"weaponKills": {"vandal": 1}, "firstKill": True}}},
                     "target": {"id": "b2", "state": {"game": {"position": {"x": vx, "y": vy}}}}})
            # plant at the planned site
            px, py = jitter(POS["A Site"] if go_a else POS["B Site"], rng, 150)
            env(live + timedelta(seconds=rng.uniform(35, 50)),
                {"type": "player-completed-plantBomb", "seriesStateDelta": delta(),
                 "actor": {"id": "a4", "state": {"teamId": "1", "game": {"position": {"x": px, "y": py}}}}})
            winner = "1" if rng.random() < 0.5 else "2"
            env(live + timedelta(seconds=80),
                {"type": "team-won-round", "seriesStateDelta": delta(),
                 "actor": {"id": winner, "state": {"side": "attacker" if winner == "1" else "defender"}},
                 "target": {"state": {"sequenceNumber": rn, "teams": [{"id": winner, "won": True, "winType": "opponentEliminated"}]}}})
        env(t0 + timedelta(hours=1), {"type": "grid-ended-feed"})

        write_zst(root / "val" / f"events_{sid}_grid.jsonl.zst", envs)
        write_zst(root / "val-ability-supplements" / f"{sid}.jsonl.zst", casts)
        series_rows.append({"series_id": sid, "event": "Test Cup 2026", "stage": "Groups", "scheduled_start": iso(t0),
                            "teams": "Alpha vs Bravo", "file": f"val/events_{sid}_grid.jsonl.zst",
                            "ability_supplement": f"val-ability-supplements/{sid}.jsonl.zst"})
        game_rows.append({"title": "val", "game_id": gid, "patch": "11.0" if gi < 4 else "11.1"})
        for tid, pl in PLAYERS.items():
            for pid, name, agent in pl:
                roster_rows.append({"title": "val", "game_id": gid, "player_id": pid, "team_id": tid,
                                    "team_name": TEAMS[tid], "player_name": name, "character_name": agent})
        roster_rows += [{"title": "val", "game_id": "dead", "player_id": pid, "team_id": "2", "team_name": "Bravo",
                         "player_name": name, "character_name": agent} for pid, name, agent in PLAYERS["2"]] if gi == 0 else []

    _csv(root / "val" / "series.csv", series_rows)
    _csv(root / "meta" / "rosters.csv", roster_rows)
    _csv(root / "meta" / "games.csv", game_rows)
    _csv(root / "meta" / "teams.csv", [{"title": "val", "team_id": k, "name": v} for k, v in TEAMS.items()])
    return root


def _cast(gid, pid, ability, t, x, y, rng, aim_down=False):
    vz = -0.45 if aim_down else -0.05
    return {"game_id": gid, "player_id": pid, "ability": ability,
            "slot": "ABILITY_1", "occurred_at": iso(t), "quality": "ok",
            "interpolated": {"position": {"x": x, "y": y, "z": 0.0}, "view": {"x": 0.0, "y": -1.0, "z": vz}},
            "frame_before": {"offset_ms": -100}, "frame_after": {"offset_ms": 100}}


def _csv(path: pathlib.Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    import sys
    print(build(pathlib.Path(sys.argv[1])))
