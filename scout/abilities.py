"""Ability catalogue: coach-facing category, display name and a placement model.

`reach` is the furthest (cm, horizontal) we let an estimated placement sit from the
caster. Placeable utility (trips, alarm bots, cameras...) is set down close to the
caster in the aim direction, so projecting the aim ray onto the floor and clamping it
to `reach` gives a useful estimate. For thrown / remotely-targeted utility (Omen
smokes, Sova arrows...) the true landing point is unknown, so `reach` is 0 and the
cast position plus aim direction is shown instead.
"""

# category order = the brief's priority order
CATEGORIES = ["Placeable", "Recon", "Smoke", "Stall", "Flash", "Damage", "Movement", "Ultimate", "Other"]

# (agent, ability) -> (category, label, reach_cm)
ABILITIES = {
    # ---- placeable sentinel utility (top priority in the Category 1 brief)
    ("cypher", "trapwire"): ("Placeable", "Trapwire", 900),
    ("cypher", "spycam"): ("Recon", "Spycam", 1200),
    ("cypher", "cyber-cage"): ("Smoke", "Cyber Cage", 0),
    ("killjoy", "alarmbot"): ("Placeable", "Alarmbot", 600),
    ("killjoy", "turret"): ("Placeable", "Turret", 600),
    ("killjoy", "nanoswarm"): ("Placeable", "Nanoswarm", 0),
    ("killjoy", "lockdown"): ("Ultimate", "Lockdown", 400),
    ("vyse", "shear"): ("Placeable", "Shear (wall)", 900),
    ("vyse", "razorvine"): ("Placeable", "Razorvine", 0),
    ("vyse", "arc-rose"): ("Flash", "Arc Rose", 900),
    ("chamber", "trademark"): ("Placeable", "Trademark", 600),
    ("chamber", "rendezvous"): ("Movement", "Rendezvous", 0),
    ("deadlock", "sonic-sensor"): ("Placeable", "Sonic Sensor", 600),
    ("deadlock", "barrier-mesh"): ("Stall", "Barrier Mesh", 300),
    ("deadlock", "gravnet"): ("Stall", "GravNet", 0),
    ("sage", "barrier-orb"): ("Stall", "Barrier Orb", 900),
    ("sage", "slow-orb"): ("Stall", "Slow Orb", 0),
    ("veto", "chokehold"): ("Placeable", "Chokehold", 0),
    ("veto", "interceptor"): ("Placeable", "Interceptor", 0),
    # ---- recon
    ("sova", "recon-bolt"): ("Recon", "Recon Bolt", 0),
    ("sova", "owl-drone"): ("Recon", "Owl Drone", 0),
    ("fade", "haunt"): ("Recon", "Haunt", 0),
    ("fade", "prowler"): ("Recon", "Prowler", 0),
    ("skye", "guiding-light"): ("Flash", "Guiding Light", 0),
    ("skye", "trailblazer"): ("Recon", "Trailblazer", 0),
    ("gekko", "wingman"): ("Recon", "Wingman", 0),
    ("gekko", "dizzy"): ("Flash", "Dizzy", 0),
    ("tejo", "stealth-drone"): ("Recon", "Stealth Drone", 0),
    ("kay/o", "zero-point"): ("Recon", "ZERO/point", 0),
    ("breach", "fault-line"): ("Stall", "Fault Line", 0),
    ("breach", "flashpoint"): ("Flash", "Flashpoint", 0),
    ("breach", "aftershock"): ("Damage", "Aftershock", 0),
    # ---- smokes
    ("omen", "dark-cover"): ("Smoke", "Dark Cover", 0),
    ("brimstone", "sky-smoke"): ("Smoke", "Sky Smoke", 0),
    ("astra", "nebula-dissipate"): ("Smoke", "Nebula", 0),
    ("astra", "gravity-well"): ("Stall", "Gravity Well", 0),
    ("astra", "nova-pulse"): ("Stall", "Nova Pulse", 0),
    ("viper", "toxic-screen"): ("Smoke", "Toxic Screen", 0),
    ("viper", "poison-cloud"): ("Smoke", "Poison Cloud", 0),
    ("viper", "snake-bite"): ("Damage", "Snake Bite", 0),
    ("harbor", "cove"): ("Smoke", "Cove", 0),
    ("harbor", "high-tide"): ("Smoke", "High Tide", 0),
    ("harbor", "cascade"): ("Smoke", "Cascade", 0),
    ("harbor", "storm-surge"): ("Flash", "Storm Surge", 0),
    ("jett", "cloudburst"): ("Smoke", "Cloudburst", 0),
    ("clove", "ruse"): ("Smoke", "Ruse", 0),
    ("clove", "meddle"): ("Stall", "Meddle", 0),
    ("waylay", "saturate"): ("Stall", "Saturate", 0),
    ("waylay", "convergent-paths"): ("Ultimate", "Convergent Paths", 0),
    ("miks", "waveform"): ("Smoke", "Waveform", 0),
    # ---- flashes
    ("omen", "paranoia"): ("Flash", "Paranoia", 0),
    ("kay/o", "flash-drive"): ("Flash", "FLASH/drive", 0),
    ("phoenix", "curveball"): ("Flash", "Curveball", 0),
    ("yoru", "blindside"): ("Flash", "Blindside", 0),
    ("reyna", "leer"): ("Flash", "Leer", 0),
    ("tejo", "special-delivery"): ("Stall", "Special Delivery", 0),
    ("sova", "shock-bolt"): ("Damage", "Shock Bolt", 0),
    ("brimstone", "incendiary"): ("Damage", "Incendiary", 0),
    ("phoenix", "hot-hands"): ("Damage", "Hot Hands", 0),
    ("phoenix", "blaze"): ("Stall", "Blaze", 0),
    ("raze", "paint-shells"): ("Damage", "Paint Shells", 0),
    ("raze", "boom-bot"): ("Recon", "Boom Bot", 0),
    ("kay/o", "frag-ment"): ("Damage", "FRAG/ment", 0),
    ("tejo", "guided-salvo"): ("Damage", "Guided Salvo", 0),
    ("gekko", "mosh-pit"): ("Damage", "Mosh Pit", 0),
    ("iso", "undercut"): ("Stall", "Undercut", 0),
    ("iso", "contingency"): ("Stall", "Contingency", 0),
    ("brimstone", "stim-beacon"): ("Other", "Stim Beacon", 0),
    ("veto", "crosscut"): ("Movement", "Crosscut", 0),
}

MOVEMENT = {"tailwind", "updraft", "high-gear", "fast-lane", "relay-bolt", "blast-pack", "shrouded-step",
            "gatecrash", "fakeout", "light-speed", "refract", "dismiss", "devour", "double-tap"}


def info(agent: str, ability: str, slot: str):
    """Return (category, label, reach) for a cast, or None for casts we drop as noise."""
    hit = ABILITIES.get((agent, ability))
    if hit:
        return hit
    if ability in MOVEMENT:
        return ("Movement", ability.replace("-", " ").title(), 0)
    if slot == "ULTIMATE":
        return ("Ultimate", ability.replace("-", " ").title(), 0)
    if slot == "PASSIVE":
        return None  # Astra star placement etc.: not useful on its own
    # ability recorded for an agent that does not own it (rare GRID roster glitch)
    return None
