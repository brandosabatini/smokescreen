# Methodology

## The problem

Before a match a VALORANT coach needs four answers about the opponent, map by map:

1. Where do they put their utility, especially the sentinel setups our entries walk into?
2. Where and when does their Operator play, and where can we kill it?
3. Does their utility give away which site they are hitting, and how early?
4. Is last season's picture still true, or have they changed something recently?

Today those answers come from hours of VOD review per opponent, and the result is a set of
impressions with no sample size. Smokescreen answers all four from the GRID data in seconds, and
puts the evidence next to every claim so the coach can decide how much to trust it.

Design rule throughout: **code decides, text explains.** Every sentence in the UI and the dossier
is a template filled with numbers computed in `scout/`; nothing is generated free-form.

## Data

- GRID series feeds (`val/*.jsonl.zst`): round starts, the moment each round goes live (end of
  freeze time, with a full state that includes every player's inventory), kills with both players'
  positions and the weapon, spike plants with position, round winners. Feeds are streamed and
  filtered by substring before JSON parsing, so the ~160 GB of uncompressed JSON is scanned in
  about 6 minutes on 4 cores. Games rolled back with `series-!started-game` are dropped.
- Cloud9 ability supplement: each cast's caster position and aim, interpolated to the exact
  moment.
- `meta/rosters.csv` maps player IDs to team, in-game name and agent per game.

Totals: 2,081 maps, 1.40M utility casts kept (movement and passive casts removed), 297k kills,
426k player-round loadouts, from January 2025 to September 2026.

Every cast and kill gets **t = seconds since the round went live** (negative = buy phase), the
team's side, and the round number.

## Callouts and sites

`data/callouts.json` holds each map's callout names and world positions (valorant-api.com, via
the MIT-licensed ValoMapper project). GRID uses the same world coordinates; we checked this on the
29,000 plants in the data: the median plant sits 3-10 m from the nearest callout and the site
split per map matches pro play (for example Haven's B site is the least hit). A position is named
after its nearest callout, and a plant's site is the region (A/B/C) of the nearest site callout.

## 1. Utility placement and hotspots

GRID records where the caster stood, not where the utility landed. For placeable utility (trips,
alarm bots, turrets, walls, sensors) we project the aim ray from eye height (140 cm) onto the
floor and clamp it to the ability's placement reach (6-12 m). Thrown utility keeps its cast
position, which is still a strong habit signal ("their Viper always throws from B Main").

Hotspots are **density peaks counted in distinct rounds**: we grid the map in 3.5 m cells, take
the cell used in the most different rounds, re-centre on the median of the casts within 3.5 m,
remove them and repeat. One player spamming an ability in one round counts once, because a round
is the unit a coach plans against.

Each hotspot reports rounds used / rounds the team played on that side, a **Wilson 95%
interval** (well-behaved for small samples and rates near 0 or 1), the players, agents and
abilities responsible, and the 20th-80th percentile of its timing.

## 2. Operator profiler

An *Operator round* is a round in which the player walked out of spawn holding an Operator,
read from the full state at the end of freeze time. This avoids guessing from kills: a passive
Operator that never fires still counts. For the team and side we report:

- Operator rounds / rounds played, per player share.
- Kill spots: density peaks of the Operator player's position at each Operator kill (4.5 m
  radius), with the share of kills in each time window (buy, 0-20 s, 20-40 s, 40-60 s, 60 s+). This
  answers the blueprint's question: "holds Location D, 80% between 0-20 s".
- First-kill rate: Operator rounds in which an Operator kill was the round's first kill.
- Death spots and the weapon that killed the Operator player: where to contest it.

## 3. Site tells and the readability model

For each attack round that ended in a plant we know the site. The evidence is what the attacking
team did before a cut-off time: one binary feature per "(ability) from (callout)" and per "kill in
/ death in (callout)". Utility used **within 8 seconds of the plant is excluded**, because by then
the site is no secret and it would leak the answer.

**Single tells.** For each feature seen in at least 4 rounds we compare the site split in those
rounds with the team's base rate. A tell is listed only if the lower bound of its Wilson interval
is above the base rate.

**Readability model.** An L2-regularised multinomial logistic regression (numpy, deterministic).
Its prediction is the average of two models:

- a *league* model trained on every **other** team's attack rounds on the same map (from about
  800 rounds on Abyss to 6,000 on Haven): what each (ability, callout) usually means;
- a *team* model trained on this team's own rounds.

Scoring is **leave-one-map-out**: to predict a round from a given map, neither model has seen
that map (the league model never sees the scouted team at all). Accuracy is compared with always
guessing the team's most common site, and drawn as a curve over cut-offs (buy phase, 5, 10, 15,
20, 30 s).

We chose regularisation by the same grouped cross-validation over 13 teams x 3 maps (L2 = 20 for the
team model; the league model alone and the blend tied, and the blend keeps the team's own habits
in play). Results over all 121 team-map pairs in the judge demo, 5,133 held-out attack rounds:

| Cut-off | Buy phase | 5 s | 10 s | 15 s | 20 s | 30 s |
| --- | --- | --- | --- | --- | --- | --- |
| Model accuracy | 52.7% | 58.8% | 61.5% | 63.1% | 65.3% | 68.5% |
| Always-favourite-site baseline | 49.2% | 49.2% | 49.2% | 49.2% | 49.2% | 49.2% |

So a typical pro team's site becomes readable well before contact, and the tool shows which team
is readable earlier than others, and which of *our* habits leak our site (self-scout).

## 4. Drift alerts

For each hotspot we compare its usage in the team's last 4 maps on that map with the maps before,
as an alerting rule from monitoring practice: alert when the rate changes by at least 20 points
**and** a pooled two-proportion z-test gives p < 0.10. Alerts are labelled NEW or DROPPED; the
rest is listed as stable so the coach also knows what still holds. Agent changes per player are
listed alongside, since a new setup often follows an agent swap.

## 5. From pattern to plan

Each utility pattern carries a counter template for its category and side, and the **answers our
roster actually has**: Smokescreen looks up which agent each Cloud9 (or Cloud9 GC) player played on
that map in our last 5 maps, and lists who can clear, reveal or deny it (for example a trapwire
answered by Sova's Shock Bolt or KAY/O's ZERO/point).

## Validation

- `tests/` builds a synthetic GRID-shaped dataset with patterns planted on purpose (a 75% trapwire,
  a perfect smoke tell, an Operator that kills from Mid Top 8-14 s in, a new turret in the last two
  maps, a rolled-back game) and checks that each analysis finds exactly what was planted and
  nothing else: 24 tests, run in CI on every push.
- On the real data we checked callout alignment with plants (above) and read dozens of hotspots
  against known pro tendencies.

## Limits, stated plainly

- Placement of thrown utility is not in the data; we show where it was thrown from.
- Rounds without a plant have no known site and are left out of the tell model.
- Small samples are shown, not hidden: the interval is always there, and patterns under 3 rounds
  are not reported.
- Positions are sampled once a second in VCT Americas 2025 (five times a second elsewhere); the
  supplement's interpolation keeps cast positions usable.
