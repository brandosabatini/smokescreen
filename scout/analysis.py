"""Scouting analytics on top of the Store: filtering, map backdrops, hotspots and insights."""
from __future__ import annotations

import base64
import math
from collections import Counter

import numpy as np

from . import callouts
from .abilities import CATEGORIES
from .store import Store

GRID = 256          # backdrop / heatmap resolution (pixels per side)
CLUSTER_R = 350.0   # cm: casts within this radius of a hotspot centre belong to it
TIME_BINS = [(-1e9, 0, "buy phase"), (0, 20, "0-20s"), (20, 40, "20-40s"), (40, 60, "40-60s"), (60, 1e9, "60s+")]


def density_peaks(xs, ys, rk, radius=CLUSTER_R, k_max=8, min_rounds=3):
    """Greedy density peaks over distinct rounds. Returns [(cx, cy, member_mask)], densest first.

    rk identifies the round of each point, so one player repeating an action in a single round
    counts once: the unit of evidence is a round, which is what a coach plans against.
    """
    xs, ys, rk = np.asarray(xs, float), np.asarray(ys, float), np.asarray(rk)
    alive = np.ones(len(xs), dtype=bool)
    out = []
    for _ in range(k_max):
        if alive.sum() < min_rounds:
            break
        ax, ay = xs[alive], ys[alive]
        gx, gy = np.floor(ax / radius).astype(np.int64), np.floor(ay / radius).astype(np.int64)
        key = gx * 100000 + gy
        pairs = np.unique(np.stack([key, rk[alive]], 1), axis=0)
        kk, cnt = np.unique(pairs[:, 0], return_counts=True)
        best = kk[np.argmax(cnt)]
        inb = key == best
        cx0, cy0 = np.median(ax[inb]), np.median(ay[inb])
        mem = alive & (np.hypot(xs - cx0, ys - cy0) < radius)
        cx0, cy0 = np.median(xs[mem]), np.median(ys[mem])
        mem = alive & (np.hypot(xs - cx0, ys - cy0) < radius)
        alive &= ~mem
        if len(set(rk[mem].tolist())) >= min_rounds:
            out.append((float(cx0), float(cy0), mem))
    return out


def time_bins(t):
    t = np.asarray(t, float)
    t = t[~np.isnan(t)]
    return [{"label": lab, "n": int(((t >= a) & (t < b)).sum())} for a, b, lab in TIME_BINS]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


class Scout:
    def __init__(self, store: Store):
        self.s = store
        c = store.cols
        self.n = len(c["x"])
        self.cat_of_ability = np.asarray([CATEGORIES.index(m[2]) for m in store.ability_meta], dtype=np.int8)
        self.cat = self.cat_of_ability[c["ability"]]
        self.game_map = np.asarray([store.map_code(g["map"]) for g in store.games])
        self.game_date = np.asarray([g["date"] for g in store.games])
        self.game_patch = np.asarray([g["patch"] for g in store.games])
        self.team_code = {t: i for i, t in enumerate(store.vocab["team"])}
        self._extent = {}
        self._backdrop = {}

    # ------------------------------------------------------------------ catalogue for the UI
    def catalogue(self) -> dict:
        s, c = self.s, self.s.cols
        # games per team, for the team picker (most data first)
        per_team = Counter()
        gc_games = Counter()
        map_games: dict = {}
        for gi, g in enumerate(s.games):
            for tid in g["teams"]:
                per_team[tid] += 1
                gc_games[tid] += "Game Changers" in g["event"]
                mg = map_games.setdefault(tid, Counter())
                mg[int(self.game_map[gi])] += 1
        teams = [{"id": tid, "name": s.teams.get(tid, tid), "maps": n,
                  "circuit": "Game Changers" if gc_games[tid] * 2 > n else "VCT",
                  "map_games": {str(k): v for k, v in map_games[tid].items()}}
                 for tid, n in per_team.most_common()]
        abilities = []
        counts = np.bincount(c["ability"], minlength=len(s.ability_meta))
        for i, (agent, ab, cat, label, reach) in enumerate(s.ability_meta):
            abilities.append({"id": i, "agent": agent, "ability": ab, "category": cat, "label": label,
                              "placed": reach > 0, "n": int(counts[i])})
        abilities.sort(key=lambda a: (CATEGORIES.index(a["category"]), a["agent"], a["label"]))
        maps = [{"id": i, "name": m, "games": int((self.game_map == i).sum())} for i, m in enumerate(s.maps)]
        maps.sort(key=lambda m: -m["games"])
        patches = sorted({p for p in self.game_patch if p}, key=lambda p: [int(x) if x.isdigit() else 0 for x in p.split(".")])
        return {"teams": teams, "maps": maps, "abilities": abilities, "categories": CATEGORIES,
                "patches": patches, "n_casts": self.n, "n_games": len(s.games),
                "date_range": [min(self.game_date.tolist()), max(self.game_date.tolist())]}

    # ------------------------------------------------------------------ map frame + backdrop
    def extent(self, m: int):
        if m not in self._extent:
            sel = self.s.cols["map"] == m
            x, y = self.s.cols["x"][sel], self.s.cols["y"][sel]
            x0, x1 = np.percentile(x, [0.2, 99.8])
            y0, y1 = np.percentile(y, [0.2, 99.8])
            side = max(x1 - x0, y1 - y0) * 1.06
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            self._extent[m] = (float(cx - side / 2), float(cy - side / 2), float(side))
        return self._extent[m]

    def to_px(self, m, x, y):
        x0, y0, side = self.extent(m)
        return (np.asarray(x) - x0) / side * GRID, (1 - (np.asarray(y) - y0) / side) * GRID

    def backdrop(self, m: int) -> str:
        """Map silhouette from where every pro player has stood when casting: no game art needed."""
        if m not in self._backdrop:
            sel = self.s.cols["map"] == m
            px, py = self.to_px(m, self.s.cols["x"][sel], self.s.cols["y"][sel])
            h, _, _ = np.histogram2d(py, px, bins=GRID, range=[[0, GRID], [0, GRID]])
            h = np.log1p(h)
            # light blur so walkable space reads as a solid shape
            k = np.array([1, 4, 6, 4, 1], dtype=float)
            k /= k.sum()
            h = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 0, h)
            h = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, h)
            img = np.clip(h / (np.percentile(h[h > 0], 97) + 1e-9), 0, 1)
            self._backdrop[m] = base64.b64encode((img * 255).astype(np.uint8).tobytes()).decode()
        return self._backdrop[m]

    # ------------------------------------------------------------------ filtering
    def mask(self, f: dict) -> np.ndarray:
        c = self.s.cols
        m = np.ones(self.n, dtype=bool)
        if f.get("map") is not None:
            m &= c["map"] == int(f["map"])
        if f.get("team") is not None and f["team"] in self.team_code:
            m &= c["team"] == self.team_code[f["team"]]
        if f.get("side") in ("A", "D"):
            m &= c["side"] == (0 if f["side"] == "A" else 1)
        if f.get("abilities"):
            m &= np.isin(c["ability"], [int(a) for a in f["abilities"]])
        elif f.get("category") is not None:
            m &= self.cat == CATEGORIES.index(f["category"])
        if f.get("player"):
            pc = self.s.vocab["player"].index(f["player"]) if f["player"] in self.s.vocab["player"] else -1
            m &= c["player"] == pc
        if f.get("agent"):
            ac = self.s.vocab["agent"].index(f["agent"]) if f["agent"] in self.s.vocab["agent"] else -1
            m &= c["agent"] == ac
        if f.get("t_min") is not None:
            m &= c["t"] >= float(f["t_min"])
        if f.get("t_max") is not None:
            m &= c["t"] < float(f["t_max"])
        gsel = self._game_sel(f)
        if gsel is not None:
            m &= gsel[c["g"]]
        return m

    def _game_sel(self, f):
        sel = None
        if f.get("date_from"):
            sel = self.game_date >= f["date_from"]
        if f.get("date_to"):
            s2 = self.game_date <= f["date_to"]
            sel = s2 if sel is None else sel & s2
        if f.get("patches"):
            s3 = np.isin(self.game_patch, f["patches"])
            sel = s3 if sel is None else sel & s3
        return sel

    def rounds_played(self, f: dict) -> tuple[int, int, set]:
        """Denominator: rounds the team played on the chosen side in matching games."""
        team = f.get("team")
        side = {"A": "attacker", "D": "defender"}.get(f.get("side"))
        gsel = self._game_sel(f)
        rounds = games = 0
        gids = set()
        # if a player / agent is selected, only count games in which they cast something
        need = None
        if f.get("player") or f.get("agent"):
            ff = {k: f.get(k) for k in ("map", "team", "player", "agent")}
            need = set(np.unique(self.s.cols["g"][self.mask(ff)]).tolist())
        for gi, g in enumerate(self.s.games):
            if f.get("map") is not None and self.game_map[gi] != int(f["map"]):
                continue
            if gsel is not None and not gsel[gi]:
                continue
            if team and team not in g["teams"]:
                continue
            if need is not None and gi not in need:
                continue
            n = sum(1 for r in g["rounds"] if (not team or not side or r["sides"].get(team) == side))
            if n:
                rounds += n
                games += 1
                gids.add(gi)
        return rounds, games, gids

    # ------------------------------------------------------------------ main query
    def query(self, f: dict) -> dict:
        if f.get("map") is None:
            return {"error": "choose a map"}
        mp = int(f["map"])
        c = self.s.cols
        m = self.mask(f)
        idx = np.flatnonzero(m)
        total_rounds, total_games, _ = self.rounds_played(f)
        placed = f.get("view", "placement") == "placement"
        xs, ys = (c["px"][idx], c["py"][idx]) if placed else (c["x"][idx], c["y"][idx])
        px, py = self.to_px(mp, xs, ys)
        heat, _, _ = np.histogram2d(py, px, bins=GRID // 2, range=[[0, GRID], [0, GRID]])

        hotspots = self.hotspots(idx, xs, ys, total_rounds, mp, f)
        # time profile of the selection
        t = c["t"][idx]
        tprof = [{"label": lab, "n": int(((t >= a) & (t < b)).sum())} for a, b, lab in TIME_BINS]
        # sample of individual casts for the dot layer (with aim)
        take = idx if len(idx) <= 4000 else np.random.default_rng(0).choice(idx, 4000, replace=False)
        cx, cy = self.to_px(mp, c["x"][take], c["y"][take])
        qx, qy = self.to_px(mp, c["px"][take], c["py"][take])
        dots = np.stack([cx, cy, qx, qy, c["side"][take], self.cat[take]], 1).round(1).tolist()

        breakdown = lambda col, vocab: [{"name": vocab[k], "n": int(v)} for k, v in
                                        Counter(c[col][idx].tolist()).most_common(8)]
        return {
            "n_casts": int(len(idx)), "rounds": total_rounds, "games": total_games,
            "rounds_with": int(len(set(zip(c["g"][idx].tolist(), c["r"][idx].tolist())))),
            "heat": base64.b64encode(heat.astype(np.uint16).tobytes()).decode(), "heat_n": GRID // 2,
            "hotspots": hotspots, "time_profile": tprof, "dots": dots,
            "players": breakdown("player", self.s.vocab["player"]),
            "agents": breakdown("agent", self.s.vocab["agent"]),
            "abilities": [{"id": int(k), "name": self.s.ability_meta[k][3], "agent": self.s.ability_meta[k][0], "n": int(v)}
                          for k, v in Counter(c["ability"][idx].tolist()).most_common(8)],
        }

    def hotspots(self, idx, xs, ys, total_rounds, mp, f, k_max=8, min_rounds=3):
        """Greedy density peaks: each hotspot = casts within CLUSTER_R of the densest remaining point."""
        c = self.s.cols
        if len(idx) == 0:
            return []
        rk = c["g"][idx].astype(np.int64) * 1000 + c["r"][idx]
        alive = np.ones(len(idx), dtype=bool)
        cell = CLUSTER_R
        out = []
        for _ in range(k_max):
            if alive.sum() < min_rounds:
                break
            ax, ay = xs[alive], ys[alive]
            # densest cell by distinct rounds
            gx, gy = np.floor(ax / cell).astype(np.int64), np.floor(ay / cell).astype(np.int64)
            key = gx * 100000 + gy
            pairs = np.unique(np.stack([key, rk[alive]], 1), axis=0)
            kk, cnt = np.unique(pairs[:, 0], return_counts=True)
            best = kk[np.argmax(cnt)]
            inb = key == best
            cx0, cy0 = np.median(ax[inb]), np.median(ay[inb])
            d = np.hypot(xs - cx0, ys - cy0)
            mem = alive & (d < CLUSTER_R)
            cx0, cy0 = np.median(xs[mem]), np.median(ys[mem])  # recentre
            mem = alive & (np.hypot(xs - cx0, ys - cy0) < CLUSTER_R)
            alive &= ~mem
            sel = idx[mem]
            rounds_with = len(set(rk[mem].tolist()))
            if rounds_with < min_rounds:
                continue
            lo, hi = wilson(rounds_with, total_rounds)
            t = c["t"][sel]
            t = t[~np.isnan(t)]
            players = Counter(self.s.vocab["player"][p] for p in c["player"][sel].tolist()).most_common(3)
            abil = Counter(self.s.ability_meta[a][3] for a in c["ability"][sel].tolist()).most_common(2)
            agents = Counter(self.s.vocab["agent"][a] for a in c["agent"][sel].tolist()).most_common(2)
            games = len(set(c["g"][sel].tolist()))
            hx, hy = self.to_px(mp, cx0, cy0)
            out.append({
                "where": callouts.name_at(self.s.maps[mp], cx0, cy0),
                "x": float(hx), "y": float(hy), "wx": float(cx0), "wy": float(cy0),
                "rounds_with": rounds_with, "rounds": total_rounds, "games": games,
                "rate": rounds_with / total_rounds if total_rounds else 0, "ci": [lo, hi],
                "n_casts": int(mem.sum()),
                "t_median": float(np.median(t)) if len(t) else None,
                "t_window": [float(np.percentile(t, 20)), float(np.percentile(t, 80))] if len(t) else None,
                "time_bins": [{"label": lab, "n": int(((t >= a) & (t < b)).sum())} for a, b, lab in TIME_BINS],
                "players": [{"name": p, "n": n} for p, n in players],
                "abilities": [{"name": a, "n": n} for a, n in abil],
                "agents": [{"name": a, "n": n} for a, n in agents],
                "radius_px": CLUSTER_R / self.extent(mp)[2] * GRID,
            })
        out.sort(key=lambda h: -h["rounds_with"])
        return out
