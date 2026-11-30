"""Turns hotspots into plain-language scouting insights and anti-strat suggestions."""
from __future__ import annotations

from .analysis import Scout

SIDE_NAME = {"A": "attack", "D": "defense"}


def fmt_t(t):
    if t is None:
        return "?"
    if t < 0:
        return "buy phase"
    return f"{int(t)}s"


def window(h):
    w = h.get("t_window")
    if not w:
        return ""
    a, b = w
    if b < 0:
        return "set up during the buy phase"
    if a < 0:
        return f"from the buy phase to {fmt_t(b)} into the round"
    return f"between {fmt_t(a)} and {fmt_t(b)} into the round"


def counter(category: str, side: str, ability: str) -> str:
    if category == "Placeable" and side == "D":
        return (f"Expect the {ability} here before contact: clear it with a recon or damage ability, "
                "or fake through it to pull the sentinel's attention, before committing.")
    if category == "Placeable" and side == "A":
        return f"Their {ability} here watches the flank: punish lurks by pushing this lane after it is set."
    if category == "Recon":
        return ("Their recon comes from here: hold off-angles outside its line of sight, "
                "or bait the reveal and re-position after it.")
    if category == "Smoke":
        return ("A smoke cast from here is a timing tell: pre-plan utility or a rotate call "
                "for when it appears in that window.")
    if category == "Flash":
        return "A flash comes from here: turn away or play a retake angle during that window."
    if category == "Stall":
        return "Stall utility from here buys them time: save your entry for after it expires."
    return "Prepare for this pattern in the window shown."


def report(scout: Scout, team: str, mp: int, min_rate=0.2, min_rounds=5, per_side=6) -> dict:
    s = scout.s
    name = s.teams.get(team, team)
    map_name = s.maps[mp]
    out = {"team": name, "map": map_name, "sides": []}
    for side in ("D", "A"):
        items = []
        rounds = scout.rounds_played({"team": team, "map": mp, "side": side})[0]
        for cat in ("Placeable", "Recon", "Smoke", "Flash", "Stall"):
            q = scout.query({"team": team, "map": mp, "side": side, "category": cat})
            for h in q["hotspots"]:
                if h["rounds_with"] < min_rounds or h["rate"] < min_rate:
                    continue
                pl = h["players"][0]["name"] if h["players"] else "?"
                ab = h["abilities"][0]["name"] if h["abilities"] else cat
                ag = h["agents"][0]["name"].title() if h["agents"] else ""
                lo, hi = h["ci"]
                items.append({
                    "category": cat, "side": side, "x": h["x"], "y": h["y"], "radius_px": h["radius_px"],
                    "rate": h["rate"], "rounds_with": h["rounds_with"], "rounds": h["rounds"], "games": h["games"],
                    "headline": f"{pl} ({ag}) uses {ab} at this spot in {h['rounds_with']}/{h['rounds']} "
                                f"{SIDE_NAME[side]} rounds ({h['rate']:.0%}), {window(h)}.",
                    "evidence": f"{h['n_casts']} casts over {h['games']} maps; 95% CI {lo:.0%}-{hi:.0%}.",
                    "counter": counter(cat, side, ab),
                })
        items.sort(key=lambda i: -i["rate"])
        out["sides"].append({"side": side, "rounds": rounds, "items": items[:per_side]})
    return out
