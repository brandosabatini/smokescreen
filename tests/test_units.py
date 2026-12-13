"""Small pure functions: statistics, callouts, ability catalogue."""
import pytest

from scout import abilities, callouts
from scout.analysis import density_peaks, time_bins, wilson


def test_wilson_bounds():
    lo, hi = wilson(8, 10)
    assert 0.44 < lo < 0.5 and 0.94 < hi < 0.98
    assert wilson(0, 0) == (0.0, 0.0)
    lo, hi = wilson(0, 20)
    assert lo == 0.0 and hi < 0.2


def test_density_peaks_counts_rounds_not_casts():
    # 10 casts in one round at the same spot must not beat 4 rounds at another spot
    xs = [0] * 10 + [5000] * 4
    ys = [0] * 10 + [5000] * 4
    rk = [1] * 10 + [1, 2, 3, 4]
    peaks = density_peaks(xs, ys, rk, min_rounds=1)
    assert peaks[0][0] == pytest.approx(5000)


def test_time_bins():
    bins = {b["label"]: b["n"] for b in time_bins([-3, 5, 19.9, 25, 70, float("nan")])}
    assert bins == {"buy phase": 1, "0-20s": 2, "20-40s": 1, "40-60s": 0, "60s+": 1}


def test_callout_names_and_sites():
    assert callouts.name_at("ascent", 5321, -4710) == "A Main"
    assert callouts.name_at("ascent", 60, 50) == "Spawn"
    assert callouts.site_at("ascent", 6100, -6600) == "A"
    assert callouts.site_at("haven", *callouts_xy("haven", "C", "Site")) == "C"
    assert callouts.site_at("nowhere", 0, 0) is None
    assert callouts.name_at("nowhere", 1, 2) == "(1, 2)"


def callouts_xy(m, region, name):
    for c in callouts.callouts(m):
        if c["region"] == region and c["name"].endswith(name):
            return c["x"], c["y"]
    raise KeyError(name)


def test_every_data_map_has_callouts():
    for m in ("abyss", "ascent", "bind", "breeze", "corrode", "fracture", "haven", "icebox", "lotus",
              "pearl", "split", "summit", "sunset"):
        assert callouts.has_map(m)
        assert {c["region"] for c in callouts.callouts(m)} >= {"A", "B"}


def test_ability_catalogue():
    assert abilities.info("cypher", "trapwire", "ABILITY_1")[0] == "Placeable"
    assert abilities.info("jett", "tailwind", "ABILITY_2")[0] == "Movement"
    assert abilities.info("astra", "astral-form", "PASSIVE") is None
    for (agent, ab), (cat, label, reach) in abilities.ABILITIES.items():
        assert cat in abilities.CATEGORIES and reach >= 0 and label
