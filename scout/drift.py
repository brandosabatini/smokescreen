"""Drift alerts: what has this opponent changed recently?

A scouting report built on a whole season goes stale: teams swap agents and move setups
between events. Drift compares each hotspot's usage in the team's most recent maps
with its usage before, like an alerting rule on a monitoring time series:

    alert when |recent rate - earlier rate| >= 20 points and a two-proportion z-test gives p < 0.10

so a coach sees "NEW since <date>: Killjoy turret at B Main, 7/9 recent rounds vs 2/40 before"
instead of trusting a season average that no longer holds.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from .analysis import CLUSTER_R, Scout

MIN_DIFF = 0.20
MAX_P = 0.10


def two_prop_p(k1: int, n1: int, k2: int, n2: int) -> float:
    """Two-sided p-value of a pooled two-proportion z-test (1.0 when undefined)."""
    if n1 == 0 or n2 == 0:
        return 1.0
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (k1 / n1 - k2 / n2) / se
    return math.erfc(abs(z) / math.sqrt(2))


class Drift:
    def __init__(self, scout: Scout):
        self.sc = scout

    def windows(self, team: str, mp: int, recent_maps: int):
        s = self.sc.s
        gl = [gi for gi in np.flatnonzero(self.sc.game_map == mp).tolist() if team in s.games[gi]["teams"]]
        gl.sort(key=lambda gi: (s.games[gi]["date"], gi))
        return gl[:-recent_maps] if len(gl) > recent_maps else [], gl[-recent_maps:]

    def side_rounds(self, team, gids, side):
        side_name = {"A": "attacker", "D": "defender"}[side]
        s = self.sc.s
        return sum(1 for gi in gids for r in s.games[gi]["rounds"] if r["sides"].get(team) == side_name)

    def analyse(self, team: str, mp: int, side: str = "D", recent_maps: int = 4,
                categories=("Placeable", "Recon", "Smoke", "Flash")) -> dict:
        sc, s = self.sc, self.sc.s
        c = s.cols
        old, new = self.windows(team, mp, recent_maps)
        out = {"team": s.teams.get(team, team), "map": s.maps[mp], "side": side,
               "recent_maps": len(new), "earlier_maps": len(old)}
        if len(old) < 2 or not new:
            return out | {"alerts": [], "stable": [], "error": "need at least 2 earlier maps and 1 recent map"}
        n_old, n_new = self.side_rounds(team, old, side), self.side_rounds(team, new, side)
        out |= {"since": s.games[new[0]]["date"], "rounds_recent": n_new, "rounds_earlier": n_old}
        old_set, new_set = set(old), set(new)
        alerts, stable = [], []
        for cat in categories:
            f = {"team": team, "map": mp, "side": side, "category": cat}
            q = sc.query(f)
            idx = np.flatnonzero(sc.mask(f))
            for h in q["hotspots"]:
                near = idx[np.hypot(c["px"][idx] - h["wx"], c["py"][idx] - h["wy"]) < CLUSTER_R]
                rounds = set(zip(c["g"][near].tolist(), c["r"][near].tolist()))
                k_new = sum(1 for g, _ in rounds if g in new_set)
                k_old = sum(1 for g, _ in rounds if g in old_set)
                r_new, r_old = k_new / n_new if n_new else 0, k_old / n_old if n_old else 0
                p = two_prop_p(k_new, n_new, k_old, n_old)
                ab = h["abilities"][0]["name"] if h["abilities"] else cat
                pl = h["players"][0]["name"] if h["players"] else "?"
                item = {"category": cat, "where": h["where"], "ability": ab, "player": pl, "x": h["x"], "y": h["y"],
                        "radius_px": h["radius_px"], "k_recent": k_new, "n_recent": n_new, "k_earlier": k_old,
                        "n_earlier": n_old, "rate_recent": r_new, "rate_earlier": r_old, "p": p}
                if abs(r_new - r_old) >= MIN_DIFF and p < MAX_P:
                    item["kind"] = "NEW" if r_new > r_old else "DROPPED"
                    alerts.append(item)
                else:
                    item["kind"] = "STABLE"
                    stable.append(item)
        alerts.sort(key=lambda a: a["p"])
        stable.sort(key=lambda a: -(a["k_recent"] + a["k_earlier"]))
        out["alerts"] = alerts
        out["stable"] = stable[:6]
        out["agents"] = self.agent_changes(team, mp, old, new)
        return out

    def agent_changes(self, team, mp, old, new) -> list[dict]:
        """Per player: most played agent before vs in the recent maps (from casts)."""
        sc, s = self.sc, self.sc.s
        c = s.cols
        tc = sc.team_code[team]
        m = (c["team"] == tc) & (c["map"] == mp)
        idx = np.flatnonzero(m)
        old_set, new_set = set(old), set(new)
        per = {}
        for g, p, a in zip(c["g"][idx].tolist(), c["player"][idx].tolist(), c["agent"][idx].tolist()):
            w = "new" if g in new_set else "old" if g in old_set else None
            if w:
                per.setdefault(p, {"old": Counter(), "new": Counter()})[w][(g, a)] += 1
        out = []
        for p, d in per.items():
            o = Counter(a for g, a in d["old"])
            n = Counter(a for g, a in d["new"])
            if not n:
                continue
            na = s.vocab["agent"][n.most_common(1)[0][0]]
            oa = s.vocab["agent"][o.most_common(1)[0][0]] if o else None
            out.append({"player": s.vocab["player"][p], "earlier": oa, "recent": na, "changed": oa is not None and oa != na})
        out.sort(key=lambda d: (not d["changed"], d["player"].lower()))
        return out
