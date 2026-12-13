"""Name a world position after the nearest map callout ("B Main", "A Site"...).

Coaches talk in callouts, not coordinates. `data/callouts.json` holds each map's callout
names and world positions (from valorant-api.com, via the MIT-licensed ValoMapper project).
GRID positions use the same world coordinates (centimetres), so the nearest callout is
a good label. Plant positions decide the site of a round (A, B or C).
"""
from __future__ import annotations

import json
import pathlib
from functools import lru_cache

import numpy as np

DATA = pathlib.Path(__file__).resolve().parent.parent / "data" / "callouts.json"
SITES = ("A", "B", "C")


@lru_cache(maxsize=1)
def _table() -> dict:
    raw = json.loads(DATA.read_text(encoding="utf-8"))["maps"]
    out = {}
    for name, rows in raw.items():
        out[name] = {
            "region": [r[0] for r in rows],
            "name": [r[1] for r in rows],
            "xy": np.asarray([[r[2], r[3]] for r in rows], dtype=np.float64),
        }
    return out


def has_map(map_name: str) -> bool:
    return map_name in _table()


def label(region: str, name: str) -> str:
    """'A' + 'Main' -> 'A Main'; 'Mid' + 'Courtyard' -> 'Mid Courtyard'; side regions keep the name only."""
    if region in ("Attacker Side", "Defender Side"):
        return name
    if name.lower().startswith(region.lower()):
        return name
    return f"{region} {name}"


def nearest(map_name: str, x, y) -> tuple[np.ndarray, np.ndarray]:
    """Index of the nearest callout and its distance (cm) for each point."""
    t = _table().get(map_name)
    pts = np.stack([np.atleast_1d(np.asarray(x, dtype=np.float64)), np.atleast_1d(np.asarray(y, dtype=np.float64))], 1)
    if t is None or len(pts) == 0:
        return np.full(len(pts), -1), np.full(len(pts), np.inf)
    d = np.hypot(pts[:, None, 0] - t["xy"][None, :, 0], pts[:, None, 1] - t["xy"][None, :, 1])
    i = d.argmin(1)
    return i, d[np.arange(len(pts)), i]


def name_at(map_name: str, x: float, y: float) -> str:
    i, _ = nearest(map_name, x, y)
    if i[0] < 0:
        return f"({x:.0f}, {y:.0f})"
    t = _table()[map_name]
    return label(t["region"][i[0]], t["name"][i[0]])


def site_at(map_name: str, x: float, y: float) -> str | None:
    """Site (A/B/C) of a plant position: the region of the nearest site callout."""
    t = _table().get(map_name)
    if t is None:
        return None
    mask = np.asarray([r in SITES for r in t["region"]])
    if not mask.any():
        return None
    xy = t["xy"][mask]
    regions = [r for r, m in zip(t["region"], mask) if m]
    d = np.hypot(xy[:, 0] - x, xy[:, 1] - y)
    return regions[int(d.argmin())]


def callouts(map_name: str) -> list[dict]:
    t = _table().get(map_name)
    if t is None:
        return []
    return [{"name": label(r, n), "region": r, "x": float(p[0]), "y": float(p[1])}
            for r, n, p in zip(t["region"], t["name"], t["xy"])]
