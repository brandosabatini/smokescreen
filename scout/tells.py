"""Site tells: how early does an opponent's utility give away which site they will hit?

For every attack round that ends in a plant we know the site (the plant position's nearest
site callout). The features are the utility the attacking team used before a cut-off time:
"Cloudburst cast from A Lobby", one binary feature per (ability, callout) pair.

Two outputs, both computed by code and shown with their evidence:

1. **Tells**: single features whose site split differs from the team's base rate,
   e.g. "Dark Cover from B Main before 15s -> B plant in 9/10 rounds (base 45%)".
   Each with its round count and a Wilson 95% interval; a tell is listed only when the
   interval's lower bound clears the base rate.
2. **Readability curve**: an L2-regularised multinomial logistic regression trained on all
   features, scored with leave-one-map-out cross-validation at several cut-offs (buy phase,
   5s, 10s ... 30s). Accuracy against the majority-site baseline tells a coach how early,
   and how reliably, the site call can be made. Out-of-fold predictions only: the model
   never scores a map it was trained on.

The same numbers on Cloud9 are a self-scout: which of our own habits leak the site.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from . import callouts
from .analysis import Scout, wilson

CUTS = (0, 5, 10, 15, 20, 30)          # seconds after the round goes live (0 = buy phase only)
KEEP_CATEGORIES = {"Placeable", "Recon", "Smoke", "Flash", "Stall", "Damage"}


L2_TEAM = 20.0                          # chosen by grouped cross-validation over 13 teams x 3 maps (see METHODOLOGY.md)
L2_LEAGUE = 5.0
PLANT_GUARD = 8.0                       # ignore utility from 8s before the plant: by then the site is no secret


def horizon(r: dict, cut: float) -> float:
    """Latest cast time that may be used as evidence for round `r`."""
    pt = r.get("plant_t")
    return min(cut, pt - PLANT_GUARD) if pt is not None else cut


# ---------------------------------------------------------------------------- model
def softmax(z):
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def fit_logreg(X: np.ndarray, y: np.ndarray, k: int, l2: float = 1.0, iters: int = 300, lr: float = 0.5):
    """Multinomial logistic regression, L2 penalty, full-batch gradient descent with momentum.
    Small, deterministic and dependency-free: the data per team is tens to hundreds of rounds."""
    n, d = X.shape
    W = np.zeros((d, k))
    b = np.log(np.bincount(y, minlength=k) + 1.0)
    b -= b.mean()
    Y = np.eye(k)[y]
    vW = np.zeros_like(W)
    vb = np.zeros_like(b)
    for _ in range(iters):
        P = softmax(X @ W + b)
        G = P - Y
        gW = X.T @ G / n + l2 * W / n
        gb = G.mean(0)
        vW = 0.9 * vW - lr * gW
        vb = 0.9 * vb - lr * gb
        W += vW
        b += vb
    return W, b


def predict(W, b, X):
    return softmax(X @ W + b)


# ---------------------------------------------------------------------------- data
class SiteTells:
    def __init__(self, scout: Scout):
        self.sc = scout
        self._rounds_cache: dict = {}

    def attack_rounds(self, team: str, mp: int, date_from: str | None = None) -> list[dict]:
        """Attack rounds of `team` on map `mp` that ended in a plant, with the site and the casts."""
        key = (team, mp, date_from)
        if key in self._rounds_cache:
            return self._rounds_cache[key]
        sc, s = self.sc, self.sc.s
        c = s.cols
        tc = sc.team_code.get(team)
        if tc is None:
            return []
        map_name = s.maps[mp]
        gsel = np.flatnonzero((sc.game_map == mp))
        rounds = {}
        for gi in gsel.tolist():
            g = s.games[gi]
            if team not in g["teams"] or (date_from and g["date"] < date_from):
                continue
            for r in g["rounds"]:
                if r["sides"].get(team) != "attacker" or not r.get("plant"):
                    continue
                site = callouts.site_at(map_name, r["plant"]["x"], r["plant"]["y"])
                if site is None:
                    continue
                rounds[(gi, r["n"])] = {"g": gi, "r": r["n"], "date": g["date"], "site": site,
                                        "won": r.get("w") == team, "plant_t": r["plant"].get("t"), "casts": []}
        if not rounds:
            self._rounds_cache[key] = []
            return []
        m = (c["team"] == tc) & (c["map"] == mp) & (c["side"] == 0)
        idx = np.flatnonzero(m)
        zi, _ = callouts.nearest(map_name, c["x"][idx], c["y"][idx])
        cal = callouts.callouts(map_name)
        for j, i in enumerate(idx.tolist()):
            rr = rounds.get((int(c["g"][i]), int(c["r"][i])))
            if rr is None:
                continue
            meta = s.ability_meta[int(c["ability"][i])]
            if meta[2] not in KEEP_CATEGORIES:
                continue
            t = float(c["t"][i])
            if np.isnan(t):
                continue
            where = cal[zi[j]]["name"] if zi[j] >= 0 else "?"
            rr["casts"].append((t, f"{meta[3]} from {where}", s.vocab["player"][int(c["player"][i])]))
        # first contacts are tells too: where the attackers trade before the plant
        K = s.kills
        for side_col, pos, verb in (("kteam", ("vx", "vy"), "Kill in"), ("vteam", ("vx", "vy"), "Death in")):
            km = (K[side_col] == tc) & (K["map"] == mp)
            kidx = np.flatnonzero(km)
            if not len(kidx):
                continue
            zi, _ = callouts.nearest(map_name, K[pos[0]][kidx], K[pos[1]][kidx])
            for j, i in enumerate(kidx.tolist()):
                rr = rounds.get((int(K["g"][i]), int(K["r"][i])))
                t = float(K["t"][i])
                if rr is None or np.isnan(t) or zi[j] < 0:
                    continue
                who = s.vocab["player"][int(K["killer"][i] if verb == "Kill in" else K["victim"][i])]
                rr["casts"].append((t, f"{verb} {cal[zi[j]]['name']}", who))
        out = sorted(rounds.values(), key=lambda r: (r["date"], r["g"], r["r"]))
        self._rounds_cache[key] = out
        return out

    @staticmethod
    def design(rounds, cut: float, vocab: dict) -> np.ndarray:
        X = np.zeros((len(rounds), len(vocab)), dtype=np.float32)
        for i, r in enumerate(rounds):
            lim = horizon(r, cut)
            for t, f, _ in r["casts"]:
                j = vocab.get(f)
                if j is not None and t < lim:
                    X[i, j] = 1.0
        return X

    def league_model(self, team: str, mp: int, cut: float, sites: list[str]):
        """Logistic model trained on every OTHER team's attack rounds on this map: league knowledge
        of what each (ability, callout) usually means. Excluding the scouted team keeps the
        evaluation honest."""
        key = ("league", team, mp, cut, tuple(sites))
        if key in self._rounds_cache:
            return self._rounds_cache[key]
        sc, s = self.sc, self.sc.s
        teams = Counter(t for gi in np.flatnonzero(sc.game_map == mp).tolist() for t in s.games[gi]["teams"])
        others = [r for tid in teams if tid != team for r in self.attack_rounds(tid, mp) if r["site"] in sites]
        if len(others) < 50:
            self._rounds_cache[key] = None
            return None
        support = Counter(f for r in others for f in {f for t, f, _ in r["casts"] if t < horizon(r, cut)})
        vocab = {f: i for i, f in enumerate(f for f, n in support.items() if n >= 5)}
        X = self.design(others, cut, vocab)
        y = np.asarray([sites.index(r["site"]) for r in others])
        W, b = fit_logreg(X, y, len(sites), l2=L2_LEAGUE, iters=200)
        out = (vocab, W, b, len(others))
        self._rounds_cache[key] = out
        return out

    @staticmethod
    def features(rounds, cut: float):
        """Binary design matrix: feature present before `cut` seconds (cut 0 = buy phase only)."""
        vocab: dict[str, int] = {}
        rows = []
        for r in rounds:
            lim = horizon(r, cut)
            fs = {f for t, f, _ in r["casts"] if t < lim}
            rows.append(fs)
            for f in fs:
                vocab.setdefault(f, len(vocab))
        X = np.zeros((len(rounds), len(vocab)))
        for i, fs in enumerate(rows):
            for f in fs:
                X[i, vocab[f]] = 1.0
        return X, vocab, rows

    # ------------------------------------------------------------------------ outputs
    def analyse(self, team: str, mp: int, tell_cut: float = 20, date_from: str | None = None,
                min_support: int = 4) -> dict:
        rounds = self.attack_rounds(team, mp, date_from)
        s = self.sc.s
        base = {"team": s.teams.get(team, team), "map": s.maps[mp], "n_rounds": len(rounds),
                "n_games": len({r["g"] for r in rounds})}
        if len(rounds) < 8:
            return base | {"error": f"only {len(rounds)} attack rounds with a plant: not enough to call tells"}
        sites = sorted({r["site"] for r in rounds})
        y_all = np.asarray([sites.index(r["site"]) for r in rounds])
        site_counts = Counter(r["site"] for r in rounds)
        base_rate = {k: v / len(rounds) for k, v in site_counts.items()}

        curve = [self.cv_accuracy(rounds, sites, y_all, cut, team, mp) for cut in CUTS]
        tells = self.single_tells(rounds, tell_cut, base_rate, min_support)
        oof = curve[CUTS.index(15) if 15 in CUTS else -1]["oof"]
        recent = []
        for r, p in list(zip(rounds, oof))[-12:]:
            recent.append({"date": r["date"], "round": r["r"], "site": r["site"], "won": r["won"],
                           "pred": {sites[i]: float(v) for i, v in enumerate(p)} if p is not None else None,
                           "casts": [{"t": round(t, 1), "what": f, "who": w} for t, f, w in sorted(r["casts"])[:8]]})
        for c in curve:
            c.pop("oof", None)
        best = max(curve, key=lambda c: c["accuracy"] - c["baseline"])
        return base | {"sites": sites, "site_split": [{"site": k, "n": site_counts[k], "rate": base_rate[k]} for k in sites],
                       "curve": curve, "tells": tells, "recent": recent, "headline": self.headline(base, curve, best, tells)}

    def cv_accuracy(self, rounds, sites, y, cut, team: str | None = None, mp: int | None = None) -> dict:
        X, vocab, _ = self.features(rounds, cut)
        league = self.league_model(team, mp, cut, sites) if team is not None else None
        P_league = predict(league[1], league[2], self.design(rounds, cut, league[0])) if league else None
        games = np.asarray([r["g"] for r in rounds])
        k = len(sites)
        oof: list = [None] * len(rounds)
        correct = correct_base = 0
        ll = 0.0
        for gi in np.unique(games):
            te = games == gi
            tr = ~te
            if tr.sum() < 5:
                continue
            ytr = y[tr]
            maj = np.bincount(ytr, minlength=k).argmax()
            if X.shape[1]:
                W, b = fit_logreg(X[tr], ytr, k, l2=L2_TEAM)
                P = predict(W, b, X[te])
            else:
                pr = (np.bincount(ytr, minlength=k) + 1) / (len(ytr) + k)
                P = np.tile(pr, (te.sum(), 1))
            if P_league is not None:
                P = 0.5 * P + 0.5 * P_league[te]   # league knowledge + this team's own habits
            for j, i in enumerate(np.flatnonzero(te)):
                oof[i] = P[j]
                correct += int(P[j].argmax() == y[i])
                correct_base += int(maj == y[i])
                ll += -np.log(max(P[j][y[i]], 1e-9))
        n = sum(1 for o in oof if o is not None)
        acc = correct / n if n else 0
        lo, hi = wilson(correct, n)
        return {"cut": cut, "label": "buy phase" if cut == 0 else f"by {cut}s", "n": n,
                "accuracy": acc, "ci": [lo, hi], "baseline": correct_base / n if n else 0,
                "log_loss": ll / n if n else None, "n_features": X.shape[1],
                "league_rounds": league[3] if league else 0, "oof": oof}

    def single_tells(self, rounds, cut, base_rate, min_support) -> list[dict]:
        by_feat = defaultdict(list)
        who = defaultdict(Counter)
        times = defaultdict(list)
        for r in rounds:
            seen = set()
            lim = horizon(r, cut)
            for t, f, w in r["casts"]:
                if t < lim and f not in seen:
                    seen.add(f)
                    by_feat[f].append(r["site"])
                    who[f][w] += 1
                    times[f].append(t)
        out = []
        for f, sites in by_feat.items():
            n = len(sites)
            if n < min_support:
                continue
            for site, k in Counter(sites).items():
                lo, hi = wilson(k, n)
                b = base_rate.get(site, 0)
                if lo <= b:
                    continue
                out.append({"feature": f, "site": site, "k": k, "n": n, "rate": k / n, "ci": [lo, hi],
                            "base": b, "lift": (k / n) / b if b else None,
                            "who": who[f].most_common(1)[0][0], "t_median": float(np.median(times[f]))})
        out.sort(key=lambda d: (-(d["ci"][0] - d["base"]), -d["n"]))
        return out[:10]

    @staticmethod
    def headline(base, curve, best, tells) -> str:
        acc, bl = best["accuracy"], best["baseline"]
        s = (f"{base['team']}'s site on {base['map'].title()} is readable {best['label']}: the model calls it right in "
             f"{acc:.0%} of {best['n']} held-out attack rounds (CI {best['ci'][0]:.0%}-{best['ci'][1]:.0%}) vs "
             f"{bl:.0%} by always guessing their favourite site.")
        if acc - bl < 0.05:
            s = (f"{base['team']} hide their site well on {base['map'].title()}: early utility adds little over guessing "
                 f"their favourite site ({acc:.0%} vs {bl:.0%}, {best['n']} rounds).")
        if tells:
            t = tells[0]
            s += (f" Strongest tell: {t['feature']} before {int(t['t_median']) if t['t_median'] >= 0 else 0}s -> "
                  f"{t['site']} in {t['k']}/{t['n']} rounds.")
        return s
