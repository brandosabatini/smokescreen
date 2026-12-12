"""Columnar in-memory store of every utility cast, built once from .cache/games/*.json."""
from __future__ import annotations

import csv
import json
import pathlib
from dataclasses import dataclass, field

import numpy as np

from .abilities import CATEGORIES, info
from .ingest import CACHE, data_dir

EYE_CM = 140.0  # supplement z is the player's origin; eyes sit roughly this high above it


@dataclass
class Store:
    games: list[dict]                    # one per map played: map, date, series, event, teams, patch, rounds
    teams: dict[str, str]                # team_id -> latest display name
    cols: dict[str, np.ndarray]          # one entry per cast
    vocab: dict[str, list[str]]          # string columns are stored as int codes into these lists
    ability_meta: list[tuple]            # per ability code: (agent, ability, category, label, reach)
    kills: dict[str, np.ndarray] = field(default_factory=dict)     # one entry per kill
    loadouts: dict[str, np.ndarray] = field(default_factory=dict)  # one entry per player per round (at round live)
    density: dict[str, dict] = field(default_factory=dict)

    # ------------------------------------------------------------------ building
    @classmethod
    def build(cls, data: str | None = None) -> "Store":
        dd = data_dir(data)
        patches = {}
        with open(dd / "meta" / "games.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["title"] == "val":
                    patches[r["game_id"]] = r["patch"]
        team_names = {}
        with open(dd / "meta" / "teams.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["title"] == "val":
                    team_names[r["team_id"]] = r["name"]

        vocab = {k: [] for k in ("team", "player", "agent", "ability")}
        codes = {k: {} for k in vocab}

        def code(kind, value):
            d = codes[kind]
            if value not in d:
                d[value] = len(vocab[kind])
                vocab[kind].append(value)
            return d[value]

        ab_meta: dict[int, tuple] = {}
        buf = {k: [] for k in ("g", "r", "team", "player", "agent", "ability", "side", "t",
                               "x", "y", "z", "vx", "vy", "vz", "lr")}
        kb = {k: [] for k in ("g", "r", "killer", "victim", "kteam", "vteam", "weapon", "fk", "t",
                              "kx", "ky", "vx", "vy")}
        lb = {k: [] for k in ("g", "r", "team", "player", "weapon", "value")}
        vocab["weapon"] = []
        codes["weapon"] = {}
        games = []
        index = json.loads((CACHE / "index.json").read_text())
        for gi, meta in enumerate(index):
            g = json.loads((CACHE / "games" / f"{meta['game']}.json").read_text())
            pteam = {}
            for c in g["casts"]:
                pteam[c["pl"]] = c["tid"]
            for r in g["rounds"]:
                for k in r.pop("k", []) or []:
                    pteam[k["k"]], pteam[k["v"]] = k["kt"], k["vt"]
                    kb["g"].append(gi)
                    kb["r"].append(r["n"])
                    kb["killer"].append(code("player", k["k"]))
                    kb["victim"].append(code("player", k["v"]))
                    kb["kteam"].append(code("team", k["kt"]))
                    kb["vteam"].append(code("team", k["vt"]))
                    kb["weapon"].append(code("weapon", k["w"] or "unknown"))
                    kb["fk"].append(k["fk"])
                    kb["t"].append(np.nan if k["t"] is None else k["t"])
                    for key in ("kx", "ky", "vx", "vy"):
                        kb[key].append(k[key])
                for pl, (w, val) in (r.pop("lo", {}) or {}).items():
                    if pl not in pteam:
                        continue
                    lb["g"].append(gi)
                    lb["r"].append(r["n"])
                    lb["team"].append(code("team", pteam[pl]))
                    lb["player"].append(code("player", pl))
                    lb["weapon"].append(code("weapon", w or "none"))
                    lb["value"].append(val or 0)
            games.append({"series": g["series"], "event": g["event"], "stage": g["stage"], "date": g["date"],
                          "game": g["game"], "map": g["map"], "patch": patches.get(g["game"], ""),
                          "teams": g["teams"], "rounds": g["rounds"]})
            for c in g["casts"]:
                inf = info(c["ag"], c["ab"], c["sl"])
                if inf is None:
                    continue
                ac = code("ability", f"{c['ag']}:{c['ab']}")
                ab_meta[ac] = (c["ag"], c["ab"]) + inf
                buf["g"].append(gi)
                buf["r"].append(c["r"])
                buf["team"].append(code("team", c["tid"]))
                buf["player"].append(code("player", c["pl"]))
                buf["agent"].append(code("agent", c["ag"]))
                buf["ability"].append(ac)
                buf["side"].append(0 if c["sd"] == "A" else 1)
                buf["t"].append(np.nan if c["t"] is None else c["t"])
                for k in ("x", "y", "z", "vx", "vy", "vz", "lr"):
                    buf[k].append(c[k])
        dt = {"g": np.int32, "r": np.int16, "team": np.int32, "player": np.int32, "agent": np.int16,
              "ability": np.int16, "side": np.int8, "t": np.float32, "x": np.float32, "y": np.float32,
              "z": np.float32, "vx": np.float32, "vy": np.float32, "vz": np.float32, "lr": np.int8}
        cols = {k: np.asarray(v, dtype=dt[k]) for k, v in buf.items()}
        ability_meta = [ab_meta[i] for i in range(len(vocab["ability"]))]
        teams = {tid: team_names.get(tid) or tid for tid in vocab["team"]}
        kdt = {"g": np.int32, "r": np.int16, "killer": np.int32, "victim": np.int32, "kteam": np.int32,
               "vteam": np.int32, "weapon": np.int16, "fk": np.int8, "t": np.float32,
               "kx": np.float32, "ky": np.float32, "vx": np.float32, "vy": np.float32}
        kills = {k: np.asarray(v, dtype=kdt[k]) for k, v in kb.items()}
        ldt = {"g": np.int32, "r": np.int16, "team": np.int32, "player": np.int32, "weapon": np.int16,
               "value": np.int32}
        loadouts = {k: np.asarray(v, dtype=ldt[k]) for k, v in lb.items()}
        st = cls(games=games, teams=teams, cols=cols, vocab=vocab, ability_meta=ability_meta,
                 kills=kills, loadouts=loadouts)
        st._maps = []
        st.cols["px"], st.cols["py"] = st._placements()
        st.cols["map"] = np.asarray([st.map_code(games[g]["map"]) for g in cols["g"]], dtype=np.int8)
        gm = np.asarray([st.map_code(g["map"]) for g in games], dtype=np.int8)
        st.kills["map"] = gm[st.kills["g"]] if len(st.kills["g"]) else np.zeros(0, np.int8)
        st.loadouts["map"] = gm[st.loadouts["g"]] if len(st.loadouts["g"]) else np.zeros(0, np.int8)
        return st

    _maps: list = field(default_factory=list)

    def map_code(self, name: str) -> int:
        if name not in self._maps:
            self._maps.append(name)
        return self._maps.index(name)

    @property
    def maps(self) -> list[str]:
        return self._maps

    def _placements(self):
        """Estimated placement: aim ray from eye height hits the floor, clamped to the ability's reach."""
        c = self.cols
        reach = np.asarray([m[4] for m in self.ability_meta], dtype=np.float32)[c["ability"]]
        hxy = np.hypot(c["vx"], c["vy"]) + 1e-6
        down = np.clip(-c["vz"], 1e-3, None)
        floor_dist = EYE_CM * hxy / down               # horizontal distance where the ray meets the floor
        d = np.minimum(floor_dist, reach)
        return (c["x"] + c["vx"] / hxy * d).astype(np.float32), (c["y"] + c["vy"] / hxy * d).astype(np.float32)

    # ------------------------------------------------------------------ persistence
    def save(self, path=None):
        path = pathlib.Path(path or CACHE / "store.npz")
        meta = {"games": self.games, "teams": self.teams, "vocab": self.vocab,
                "ability_meta": self.ability_meta, "maps": self._maps}
        arrays = dict(self.cols)
        arrays.update({f"k_{k}": v for k, v in self.kills.items()})
        arrays.update({f"l_{k}": v for k, v in self.loadouts.items()})
        np.savez_compressed(path, meta=np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8), **arrays)

    @classmethod
    def load(cls, path=None) -> "Store":
        path = pathlib.Path(path or CACHE / "store.npz")
        z = np.load(path)
        meta = json.loads(bytes(z["meta"]).decode())
        cols = {k: z[k] for k in z.files if k != "meta" and not k.startswith(("k_", "l_"))}
        kills = {k[2:]: z[k] for k in z.files if k.startswith("k_")}
        loadouts = {k[2:]: z[k] for k in z.files if k.startswith("l_")}
        st = cls(games=meta["games"], teams=meta["teams"], cols=cols, vocab=meta["vocab"],
                 ability_meta=[tuple(m) for m in meta["ability_meta"]], kills=kills, loadouts=loadouts)
        st._maps = meta["maps"]
        return st

    @classmethod
    def get(cls, data=None) -> "Store":
        p = CACHE / "store.npz"
        if p.exists():
            return cls.load(p)
        st = cls.build(data)
        st.save(p)
        return st


if __name__ == "__main__":
    import time
    t0 = time.time()
    s = Store.build()
    s.save()
    print(f"{len(s.cols['x'])} casts, {len(s.games)} games, {len(s.vocab['ability'])} abilities "
          f"in {time.time() - t0:.1f}s; categories: {CATEGORIES}")
