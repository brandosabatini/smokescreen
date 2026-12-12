# How AI accelerated Smokescreen: a short case study

*Bonus prize entry: Best AI-Powered Workflow Story.*

Smokescreen was built by one person with AI coding agents doing most of the typing, and a human
setting the rules the agents had to follow. This is what that looked like and what we learned.

## The setup

- **Agents:** Claude Code (Anthropic) for the heavy lifting: reading the GRID schema, writing the
  pipeline, the models, the UI and the tests. **[Brando: add the JetBrains part here once done:
  Junie / JetBrains Air in PyCharm, see JETBRAINS.md.]**
- **Rules file:** `.junie/guidelines.md` (mirrored to `AGENTS.md`) gives every agent the same
  hard rules: never commit the licensed data, every number must carry its sample size and
  interval, models are scored only on maps they never saw.
- **Guard rails in CI:** tests on synthetic data, a syntax check of the front-end, and a step
  that fails the build if any data file is ever tracked by git.

## Where AI saved the most time

1. **Learning a 160 GB event format.** The agent read the data repository's README and AGENTS.md,
   sampled a few envelopes cheaply (never printing full states), and mapped exactly which events
   carry what: inventories only in freeze-time full states, the weapon of a kill only in the
   killer's `stateDelta`, plant sites nowhere. That took minutes instead of an evening.
2. **Finding the missing piece.** GRID has no site labels or callout names. The agent proposed
   callout tables, found an MIT-licensed source with every 2026 map, and then *verified* the
   coordinate systems matched by checking 29,000 plants against the callouts before building on
   it.
3. **Honest machine learning.** The first site model looked good until the agent pointed out it
   could cheat: utility thrown just before the plant gives the answer away. It added an 8-second
   guard before the plant, switched to leave-one-map-out scoring, and ran a small grouped
   cross-validation over 13 teams x 3 maps to pick the regularisation and to compare a team-only,
   a league-only and a blended model (league-only and blend tied at about 61% vs 45% baseline;
   team-only was 57%).
4. **Tests that prove the analysis, not just the code.** Instead of mocking, the agent wrote a
   generator for a fake GRID dataset with patterns planted on purpose. If the Operator profiler
   says the planted Operator plays Mid Top 8-14 s in, it works; if it doesn't, a test fails.
5. **Competitive research.** Before building, the agent read the public pages of other scouting
   tools in this hackathon and steered Smokescreen to what they did not have: the site-tell model
   and drift alerts.

## Where the human had to stay in charge

- Deciding what a coach actually needs, and that every claim must show its evidence.
- The data licence: the agent proposed the static judge demo, the human decided it may contain
  only aggregates and six example rounds per team and map.
- Reading results against real pro knowledge ("does this Viper line-up exist?").

## Numbers

- About 2,200 lines of Python, JavaScript and CSS added or rewritten in one long working session.
- 24 automated tests, green in CI.
- Full data pipeline: ~6 minutes on a 4-core machine; every view answers in under a second,
  except the site model at ~7 s on first open (cached after).
