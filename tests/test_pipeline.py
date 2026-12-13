"""End to end: synthetic GRID files -> ingest -> store -> every analysis finds what was planted."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

from synth import N_GAMES, ROUNDS


# ---------------------------------------------------------------- ingest + store
def test_ingest_drops_rolled_back_game(store):
    assert len(store.games) == N_GAMES
    assert all(g["game"] != "dead" for g in store.games)


def test_rounds_sides_and_plants(store):
    g = store.games[0]
    assert len(g["rounds"]) == ROUNDS
    r = g["rounds"][0]
    assert set(r["sides"].values()) == {"attacker", "defender"}
    assert r["plant"] is not None and r["plant"]["t"] > 30


def test_cast_times_are_relative_to_round_live(store):
    c = store.cols
    tc = store.vocab["team"].index("2")
    trap = [i for i, m in enumerate(store.ability_meta) if m[1] == "trapwire"][0]
    t = c["t"][(c["team"] == tc) & (c["ability"] == trap)]
    assert len(t) > 0 and np.all(t < 0)  # trapwires are set in the buy phase


def test_kills_and_loadouts_columns(store):
    k, lo = store.kills, store.loadouts
    assert len(k["g"]) == N_GAMES * ROUNDS
    op = store.vocab["weapon"].index("operator")
    assert (k["weapon"] == op).sum() == N_GAMES * sum(1 for rn in range(1, ROUNDS + 1) if rn % 3)
    # one Operator per round, always carried by bOp
    holders = lo["player"][lo["weapon"] == op]
    assert len(holders) == N_GAMES * ROUNDS
    assert {store.vocab["player"][p] for p in holders} == {"bOp"}


def test_store_roundtrip(store, tmp_path):
    p = tmp_path / "s.npz"
    store.save(p)
    from scout.store import Store
    s2 = Store.load(p)
    assert np.array_equal(s2.cols["x"], store.cols["x"])
    assert np.array_equal(s2.kills["t"], store.kills["t"], equal_nan=True)
    assert s2.vocab == store.vocab


# ---------------------------------------------------------------- utility hotspots
def test_trapwire_hotspot_rate_and_callout(scout, ids):
    q = scout.query({"team": ids["bravo"], "map": ids["map"], "side": "D", "category": "Placeable"})
    assert q["rounds"] == N_GAMES * ROUNDS
    top = q["hotspots"][0]
    assert top["abilities"][0]["name"] == "Trapwire"
    assert top["where"] == "A Main"
    assert 0.6 < top["rate"] < 0.9          # planted at 75%
    lo, hi = top["ci"]
    assert lo < top["rate"] < hi


def test_query_requires_map(scout, ids):
    assert "error" in scout.query({"team": ids["bravo"]})


# ---------------------------------------------------------------- Operator
def test_operator_profile(engine, ids):
    p = engine.operator(ids["bravo"], ids["map"], "D")
    assert p["op_rounds"] == p["rounds"] == N_GAMES * ROUNDS
    assert p["players"][0]["name"] == "bOp" and p["players"][0]["share"] == 1.0
    spot = p["kill_spots"][0]
    assert spot["where"] == "Mid Top"
    assert spot["time_share"]["0-20s"] == 1.0           # all kills 8-14s
    assert p["death_spots"][0]["where"] == "Mid Top"
    assert p["killed_by"][0]["weapon"] == "vandal"
    assert any("Mid Top" in s for s in p["insights"])


def test_operator_unknown_team(engine, ids):
    assert "error" in engine.operator("nope", ids["map"], "D")


# ---------------------------------------------------------------- site tells (ML)
def test_tells_find_the_planted_tell(engine, ids):
    t = engine.tells(ids["alpha"], ids["map"])
    assert t["n_rounds"] == N_GAMES * ROUNDS
    feats = {(x["feature"], x["site"]) for x in t["tells"]}
    assert ("Dark Cover from A Lobby", "A") in feats
    assert ("Dark Cover from B Lobby", "B") in feats
    assert not any("Recon Bolt" in f for f, _ in feats)   # noise is not a tell


def test_readability_curve_is_honest(engine, ids):
    curve = {c["cut"]: c for c in engine.tells(ids["alpha"], ids["map"])["curve"]}
    # before the smoke (buy phase) the model can't beat guessing; after it, it reads the site
    assert curve[0]["accuracy"] <= curve[0]["baseline"] + 0.1
    assert curve[10]["accuracy"] > 0.9 and curve[10]["accuracy"] > curve[10]["baseline"] + 0.25


def test_plant_guard_blocks_leakage():
    from scout.tells import SiteTells, horizon
    r = {"plant_t": 20.0, "casts": [(5.0, "early", "p"), (15.0, "late", "p")]}
    assert horizon(r, 30) == 12.0
    X, vocab, _ = SiteTells.features([r], 30)
    assert "late" not in vocab and "early" in vocab


def test_logreg_learns_separable_data():
    from scout.tells import fit_logreg, predict
    rng = np.random.default_rng(0)
    X = rng.integers(0, 2, size=(200, 5)).astype(float)
    y = X[:, 2].astype(int)
    W, b = fit_logreg(X, y, 2, l2=1.0)
    assert (predict(W, b, X).argmax(1) == y).mean() > 0.97


# ---------------------------------------------------------------- drift
def test_drift_flags_new_turret(engine, ids):
    d = engine.drift(ids["bravo"], ids["map"], "D", 2)
    news = [a for a in d["alerts"] if a["kind"] == "NEW"]
    assert any(a["ability"] == "Turret" and a["where"] == "B Site" for a in news)
    assert not any(a["ability"] == "Trapwire" for a in d["alerts"])   # unchanged habit stays quiet


def test_two_prop_p():
    from scout.drift import two_prop_p
    assert two_prop_p(5, 10, 5, 10) == pytest.approx(1.0)
    assert two_prop_p(9, 10, 1, 10) < 0.001
    assert two_prop_p(0, 0, 3, 10) == 1.0


# ---------------------------------------------------------------- report + server
def test_report_has_counter_and_answers(engine, ids):
    r = engine.report(ids["bravo"], ids["map"], ids["alpha"])
    d = next(s for s in r["sides"] if s["side"] == "D")
    assert d["items"] and "Trapwire" in d["items"][0]["headline"] and "A Main" in d["items"][0]["headline"]
    assert d["items"][0]["answers"]          # Alpha's Sova / KAY/O can clear a trapwire
    assert r["operator"]["answers"]


def test_http_api(engine, ids):
    from scout import server
    server.ENGINE = engine
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        get = lambda p: json.loads(urllib.request.urlopen(base + p, timeout=30).read())
        assert get("/api/catalogue")["n_games"] == N_GAMES
        bd = get(f"/api/backdrop?map={ids['map']}")
        assert bd["callouts"] and len(bd["data"]) > 100
        assert get(f"/api/operator?team={ids['bravo']}&map={ids['map']}&side=D")["op_rounds"] > 0
        assert get(f"/api/tells?team={ids['alpha']}&map={ids['map']}")["tells"]
        req = urllib.request.Request(base + "/api/query", data=json.dumps(
            {"team": ids["bravo"], "map": ids["map"], "side": "D", "category": "Placeable"}).encode(), method="POST")
        assert json.loads(urllib.request.urlopen(req, timeout=30).read())["hotspots"]
        with pytest.raises(urllib.error.HTTPError) as ex:
            urllib.request.urlopen(base + "/api/operator?map=x", timeout=30)
        assert ex.value.code == 400
        html = urllib.request.urlopen(base + "/", timeout=30).read().decode()
        assert "Smokescreen" in html
        # path traversal falls back to index.html
        assert b"Smokescreen" in urllib.request.urlopen(base + "/../../etc/passwd", timeout=30).read()
    finally:
        httpd.shutdown()


def test_static_export(engine, ids, tmp_path, monkeypatch):
    from scout import export
    monkeypatch.setattr(export, "MIN_MAP_GAMES", 1)
    export.main(["--out", str(tmp_path / "static"), "--jobs", "1", "--teams", "Alpha", "Bravo"])
    cat = json.loads((tmp_path / "static" / "catalogue.json").read_text())
    assert cat["static"] and {t["name"] for t in cat["teams"]} == {"Alpha", "Bravo"}
    q = json.loads((tmp_path / "static" / "query" / ids["bravo"] / str(ids["map"]) / "D" / "Placeable.json").read_text())
    assert "heat_sparse" in q and "heat" not in q and "dots" not in q    # aggregates only
    t = json.loads((tmp_path / "static" / "tells" / ids["alpha"] / f"{ids['map']}.json").read_text())
    assert len(t["recent"]) <= export.RECENT_EXAMPLES
