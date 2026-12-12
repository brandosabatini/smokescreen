"""Operator Tendency & Sniper Profiler.

Answers the coach's questions about an opponent's AWPer, from GRID data only:

* Who buys the Operator, and in what share of rounds on each side?
* Where do their Operator kills happen, and when in the round? ("holds Mid Top, 80% of kills 0-20s")
* How aggressive is the Operator: how often does it take the round's first kill?
* Where and when does their Operator player die, and to what? (the anti-strat)

Ownership comes from each player's inventory in GRID's full state at the moment the round
goes live, so "Operator round" means the player walked out of spawn holding one.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from . import callouts
from .analysis import Scout, density_peaks, time_bins, wilson

SNIPERS = ("operator", "outlaw", "marshal")
OP_RADIUS = 450.0  # cm: Operator duels are long, so group kills a little more loosely than utility


class OperatorProfiler:
    def __init__(self, scout: Scout):
        self.sc = scout
        s = scout.s
        self.k = s.kills
        self.l = s.loadouts
        self.wcode = {w: i for i, w in enumerate(s.vocab.get("weapon", []))}

    def _w(self, name):
        return self.wcode.get(name, -1)

    def profile(self, team: str, mp: int, side: str | None = "D", weapon: str = "operator",
                date_from: str | None = None) -> dict:
        sc, s = self.sc, self.sc.s
        tc = sc.team_code.get(team)
        if tc is None:
            return {"error": "unknown team"}
        f = {"team": team, "map": mp, "side": side, "date_from": date_from}
        rounds_total, games_total, gids = sc.rounds_played(f)
        side_name = {"A": "attacker", "D": "defender"}.get(side)
        team_rounds = set()  # (g, r) the team played on this side
        for gi in gids:
            for r in s.games[gi]["rounds"]:
                if side_name is None or r["sides"].get(team) == side_name:
                    team_rounds.add((gi, r["n"]))

        # --- who carries it (loadout at round start)
        L = self.l
        wc = self._w(weapon)
        sel = (L["team"] == tc) & (L["map"] == mp) & (L["weapon"] == wc)
        holders: dict[tuple, int] = {}
        per_player = Counter()
        for g, r, p in zip(L["g"][sel].tolist(), L["r"][sel].tolist(), L["player"][sel].tolist()):
            if (g, r) in team_rounds:
                holders[(g, r)] = p
                per_player[s.vocab["player"][p]] += 1
        op_rounds = len(holders)
        lo, hi = wilson(op_rounds, rounds_total)
        players = [{"name": n, "rounds": c, "share": c / op_rounds if op_rounds else 0} for n, c in per_player.most_common(4)]

        # --- kills with the weapon by this team
        K = self.k
        ksel = (K["kteam"] == tc) & (K["map"] == mp) & (K["weapon"] == wc)
        kidx = np.flatnonzero(ksel)
        kidx = np.asarray([i for i in kidx if (int(K["g"][i]), int(K["r"][i])) in team_rounds], dtype=np.int64)
        kills = self._spots(kidx, K["kx"], K["ky"], mp, op_rounds, "kills")

        # first kills: how often the Operator opens the round
        fk_rounds = len({(int(K["g"][i]), int(K["r"][i])) for i in kidx if K["fk"][i]})
        fk_lo, fk_hi = wilson(fk_rounds, op_rounds)

        # --- deaths of the Operator holder in Operator rounds
        dsel = (K["vteam"] == tc) & (K["map"] == mp)
        didx = []
        for i in np.flatnonzero(dsel):
            key = (int(K["g"][i]), int(K["r"][i]))
            if holders.get(key) == int(K["victim"][i]):
                didx.append(i)
        didx = np.asarray(didx, dtype=np.int64)
        deaths = self._spots(didx, K["vx"], K["vy"], mp, op_rounds, "deaths")
        killed_by = Counter(s.vocab["weapon"][w] for w in K["weapon"][didx].tolist()).most_common(4) if len(didx) else []
        died_first = len({(int(K["g"][i]), int(K["r"][i])) for i in didx if K["fk"][i]})

        t_k = K["t"][kidx] if len(kidx) else np.zeros(0)
        early = float(np.mean((t_k >= 0) & (t_k < 20))) if len(t_k) else 0.0
        out = {
            "team": s.teams.get(team, team), "map": s.maps[mp], "side": side, "weapon": weapon,
            "rounds": rounds_total, "games": games_total,
            "op_rounds": op_rounds, "op_rate": op_rounds / rounds_total if rounds_total else 0, "op_ci": [lo, hi],
            "players": players,
            "kills_total": int(len(kidx)), "first_kill_rounds": fk_rounds,
            "first_kill_rate": fk_rounds / op_rounds if op_rounds else 0, "first_kill_ci": [fk_lo, fk_hi],
            "early_share": early,
            "kill_time_bins": time_bins(t_k),
            "kill_spots": kills,
            "deaths_total": int(len(didx)), "died_first_rounds": died_first,
            "death_time_bins": time_bins(K["t"][didx] if len(didx) else []),
            "death_spots": deaths,
            "killed_by": [{"weapon": w, "n": n} for w, n in killed_by],
        }
        out["insights"] = self.insights(out)
        return out

    def _spots(self, idx, X, Y, mp, denom, kind):
        if len(idx) == 0:
            return []
        sc, s, K = self.sc, self.sc.s, self.k
        xs, ys = X[idx].astype(float), Y[idx].astype(float)
        rk = K["g"][idx].astype(np.int64) * 1000 + K["r"][idx]
        out = []
        for cx, cy, mem in density_peaks(xs, ys, rk, radius=OP_RADIUS, k_max=6, min_rounds=3):
            sel = idx[mem]
            t = K["t"][sel]
            t = t[~np.isnan(t)]
            n_rounds = len(set(rk[mem].tolist()))
            lo, hi = wilson(n_rounds, denom)
            who = Counter(s.vocab["player"][p] for p in (K["killer"] if kind == "kills" else K["victim"])[sel].tolist())
            hx, hy = sc.to_px(mp, cx, cy)
            tb = time_bins(t)
            n_t = max(1, len(t))
            out.append({
                "where": callouts.name_at(s.maps[mp], cx, cy), "x": float(hx), "y": float(hy), "wx": cx, "wy": cy,
                "rounds_with": n_rounds, "rounds": denom, "rate": n_rounds / denom if denom else 0, "ci": [lo, hi],
                "n": int(mem.sum()), "players": [{"name": n, "n": c} for n, c in who.most_common(2)],
                "time_bins": tb, "time_share": {b["label"]: b["n"] / n_t for b in tb},
                "t_median": float(np.median(t)) if len(t) else None,
                "radius_px": OP_RADIUS / sc.extent(mp)[2] * 256,
            })
        out.sort(key=lambda h: -h["rounds_with"])
        return out

    @staticmethod
    def insights(p: dict) -> list[str]:
        out = []
        side = {"A": "attack", "D": "defense"}.get(p["side"], "all")
        if p["op_rounds"] == 0:
            return [f"No {p['weapon'].title()} rounds for {p['team']} on {p['map'].title()} ({side}, {p['rounds']} rounds)."]
        main = p["players"][0] if p["players"] else None
        out.append(f"{p['team']} walk out with an {p['weapon'].title()} in {p['op_rounds']}/{p['rounds']} {side} rounds "
                   f"({p['op_rate']:.0%}); {main['name']} carries it in {main['share']:.0%} of them." if main else "")
        for h in p["kill_spots"][:2]:
            best = max(h["time_share"].items(), key=lambda kv: kv[1])
            out.append(f"{h['players'][0]['name']} gets {p['weapon'].title()} kills at {h['where']} in "
                       f"{h['rounds_with']}/{h['rounds']} Operator rounds ({h['rate']:.0%}); "
                       f"{best[1]:.0%} of those kills land {best[0]} into the round.")
        out.append(f"The Operator takes the round's first kill in {p['first_kill_rounds']}/{p['op_rounds']} Operator rounds "
                   f"({p['first_kill_rate']:.0%}), {p['early_share']:.0%} of its kills come in the first 20s.")
        if p["death_spots"]:
            d = p["death_spots"][0]
            out.append(f"It dies most at {d['where']} ({d['rounds_with']}/{d['rounds']} Operator rounds), "
                       f"usually to {p['killed_by'][0]['weapon'].title() if p['killed_by'] else '?'}: "
                       "the spot to contest it.")
        return [o for o in out if o]

    def roster_snipers(self, team: str, mp: int | None = None) -> list[dict]:
        """Every sniper rifle the team bought on the map, per player (Operator, Outlaw, Marshal)."""
        s, L = self.sc.s, self.l
        tc = self.sc.team_code.get(team)
        if tc is None:
            return []
        sel = L["team"] == tc
        if mp is not None:
            sel &= L["map"] == mp
        cnt = defaultdict(Counter)
        for p, w in zip(L["player"][sel].tolist(), L["weapon"][sel].tolist()):
            wn = s.vocab["weapon"][w]
            if wn in SNIPERS:
                cnt[s.vocab["player"][p]][wn] += 1
        return [{"player": p, **c} for p, c in sorted(cnt.items(), key=lambda kv: -sum(kv[1].values()))]
