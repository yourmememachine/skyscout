# SkyScout — VALORANT Tactical Scouting Intelligence

An evidence-backed tactical preparation system for VALORANT and Game Changers
coaches, built for the Cloud9 × JetBrains "Sky's The Limit" 2026 hackathon
(Category 1: VALORANT Tactical Scouting, Utility Placement & Operator Profiler).

SkyScout is not a stats dashboard. It discovers what an opponent repeatedly
does, shows the actual rounds behind every claim, and prepares a data-backed
counter.

## What it does

- **Utility Intelligence.** The rule set matches the placeable utility a
  feed can carry (trapwire, alarmbot, turret, trademark, shear) plus early
  recon; the laboratory seeds trapwire, alarmbot, turret, recon and Operator
  patterns — per map, on an original schematic rendering with named callout
  zones and normalized coordinates.
- **Operator Intelligence.** Operator possession in the opening 25 seconds,
  by zone. Acquisition and purchase are separate event kinds in the model
  but are not analysed in this build.
- **Tendency Replay.** Every tendency opens its evidence: the qualifying
  rounds, a per-match distribution (a pooled percentage built on one match is
  flagged, not hidden), and a per-round event timeline.
- **Anti-Strat Lab.** A deterministic rule engine turns strong tendencies into
  preparation cards. Every card carries its triggering evidence and the
  evidence that would invalidate it. No generated tactics.
- **Two maps, filterable.** Schematic zone sets for Ascent and Bind, each with
  its own choke and entry zones (the anti-strat rules are per-map). The
  dashboard and API filter tendencies by side, agent, player, and minimum
  frequency.
- **Attack-side defaults.** The laboratory also seeds attack rounds: an
  early recon default earns its own counter card (deny the information),
  gated by the same breadth and confidence rules as the defense cards.
- **Evidence points on the map.** Selecting a tendency draws the actual
  events behind it — placements, cast origins and inferred landings drawn
  differently, never merged.
- **Manifest reconciliation.** Events that fall outside the round manifest
  are counted and surfaced in the overview, never silently dropped.
- **Live invalidation checks.** Every card's status against the currently
  loaded dataset is one request away (`/api/invalidation?id=…`): load newer
  data and the endpoint reports whether each card still holds, using the
  rule the card itself carries. A pattern counts as "moved" only when the
  original players are gone entirely — a shared duty is not a move.
- **Noise laboratory.** `python3 app.py --scenario null` serves a
  noise-only dataset with no seeded tendencies, so the engine's restraint
  can be checked live: it must surface no strong tendencies and no cards.
- **Map switching.** In the demo laboratory both maps are prebuilt; the
  dashboard switches between Ascent and Bind without a server restart.

## Evidence rules

- Frequencies count **rounds** containing at least one qualifying event —
  never raw cast counts.
- Denominators are every round the team played on that map and side, taken
  from a **round manifest** whenever one is supplied (the demo laboratory
  always supplies one; the importer contract requires one): a round that
  produced no recorded event still counts. Scoping by the agent's own events
  would be a tautology (an Operator holder would score 100% by construction).
  When no manifest is supplied, denominators fall back to the rounds visible
  in the events and the overview payload labels that provenance
  ("recorded events (no manifest supplied)") instead of hiding it.
- Every frequency ships with a confidence interval that respects match
  clustering (the union of a Wilson interval and a match-clustered interval —
  rounds inside one match are not independent), the number of matches, how
  many of those matches the pattern actually shows in, and the number of
  distinct opponents — reported both for the matches where the pattern
  shows and for every opponent in scope, so the two are never confused.
  Match lengths may vary (overtime rounds): the clustered interval is a
  ratio estimator whose residuals weight each match by its own rounds, so
  a long match counts proportionally rather than equally.
- Anti-strat cards are gated on breadth and on evidence kind: a pattern
  carried by one hot match earns no card, mixed evidence kinds earn no card,
  and the wording follows the kind — "placed in" for a placement, "cast from"
  plus an explicit unobserved-landing note for a cast origin.
- Spatial honesty: events are labelled **placement**, **cast origin**, or
  **inferred**. A cast origin is never drawn as a confirmed placement —
  telemetry gives the player's position when an ability is cast, not where a
  thrown ability lands.

## Data

- **Live route:** Riot Games Open Access powered by GRID (official VALORANT
  Champions Tour data; Central Data Feed and Series State API). Every source
  is mapped into the canonical event model in `skyscout/events.py`. No live
  importer ships in this repository yet: `--data` loads canonical event JSON
  in the fields `events.py` defines.
- **Demo laboratory:** the bundled dataset is **synthetic** — deterministic,
  generated by `skyscout/synth.py` with three seeded tendencies per map
  (Ascent and Bind), a full round manifest, and labelled as demonstration
  data in the UI. It proves the engine detects real patterns;
  it is never presented as real match evidence. In the laboratory, placeable
  utility events are true placements (the generator knows where the wire
  sits); GRID-sourced events will be cast origins, and the cards word
  themselves accordingly — that distinction is enforced in code, not prose.
- **Round manifest:** importers ship a manifest (one record per round played,
  with its opponent) beside the events — `RoundRecord` in
  `skyscout/events.py`, `--manifest` on the server. With a manifest, no
  played round is invisible to a denominator; without one, the fallback and
  its caveat apply as described under Evidence rules.

## Run it

```bash
python3 app.py --port 8765                  # demo laboratory (Ascent)
python3 app.py --port 8765 --map Bind       # demo laboratory (Bind)
python3 app.py --data events.json --manifest rounds.json  # imported data
python3 -m unittest discover -s tests       # 73 tests
```

## Tooling

Developed in **PyCharm** (JetBrains): the project is a pure-Python codebase
(stdlib server, no build chain) structured so PyCharm's debugger and test
runner drive the whole workflow — the evidence calculations were developed
breakpoint-first against the synthetic laboratory.

## Methodology

Analysis pipeline: source JSON → event-level validation (side, evidence
kind, coordinate range) → canonical event model → manifest-scoped round
denominators → spatial/temporal analysis → tendency detection (round-based
frequencies, Wilson intervals, breadth checks) → evidence explorer →
anti-strat rules (fixed thresholds: frequency ≥ 50%, CI low ≥ 35%, ≥ 3 matches
for a "strong" card; absence cards require ≥ 40 rounds at ≤ 15%). Detection
thresholds and the seeded demo patterns are disclosed so any result can be
reproduced exactly. A "strong" card requires frequency ≥ 50%, a
cluster-widened CI low ≥ 35%, the pattern present (≥ 25% of rounds) in at
least 3 matches and in at least 60% of matches in scope. Absence cards are
limited to one per scan, for the entry zone with the least COMBINED coverage
(the union of rounds covered by any reliably used placeable or an Operator),
and only when that combined coverage is itself low. Every card's invalidation condition is
machine-checkable (`check_invalidation`): recomputed on newer data, a card is
invalidated when its frequency falls under 30%.
