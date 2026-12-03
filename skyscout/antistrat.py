"""Anti-strat rule engine: deterministic counters tied to their evidence.

No generated tactics. Each rule fires only when its evidence thresholds are
met, and every card carries the rule that would invalidate it as data —
check_invalidation() applies that rule to newer events, so invalidation is
evaluated, not just narrated.

Honesty gates, all enforced here rather than in prose:
- Card wording follows the side: R1–R4 and R6 speak to facing a defense,
  R5 to facing an attack default.
- Wording follows the dominant spatial evidence kind: a placement is "placed
  in", a cast origin is "cast from" with an explicit note that the landing
  spot was not observed, an inference is labelled inferred. A card needs one
  kind to hold at least 90% of the qualifying events; a genuinely mixed
  evidence base earns no card, and any minority kind is counted in the
  evidence line.
- "Strong" requires breadth: the pattern must show in at least 3 matches and
  in at least 60% of the matches in scope — a pooled percentage carried by
  one hot match earns no card.
- The single absence card (R4) is chosen by COMBINED coverage of each entry
  zone (the union of rounds covered by any reliably used placeable OR an
  Operator), never by one ability's numbers alone — a zone an Operator
  watches every round is not "uncovered" just because no wire sits in it.
"""
from dataclasses import dataclass
from .tendencies import Tendency

PLACEABLE = {"trapwire", "alarmbot", "razorvine", "trademark", "shear",
             "turret"}
INFO = {"recon_bolt"}


def _covers(t: Tendency) -> bool:
    """Does this tendency watch its zone? Placeables and the Operator do."""
    return t.ability in PLACEABLE or t.weapon == "operator"


def _key(t: Tendency) -> tuple:
    return (t.ability, t.weapon)
SITE_ZONES = {"A Site", "B Site"}
# Zone roles are per map: a choke on Ascent is not a choke on Bind. The
# defaults below are Ascent's, kept under their original names.
CHOKE_ZONES = {"A Main", "B Main"}
ENTRY_ZONES = ("A Main", "B Main")
CHOKE_ZONES_BY_MAP = {"Ascent": {"A Main", "B Main"},
                      "Bind": {"A Short", "B Long"}}
ENTRY_ZONES_BY_MAP = {"Ascent": ("A Main", "B Main"),
                      "Bind": ("A Lobby", "A Short", "B Long", "B Window")}


def _choke_zones(map_name: str) -> set:
    return CHOKE_ZONES_BY_MAP.get(map_name, CHOKE_ZONES)


def _entry_zones(map_name: str) -> tuple:
    return ENTRY_ZONES_BY_MAP.get(map_name, ENTRY_ZONES)

# TODO(importer): "shear" is the working id for Vyse's wall. Confirm every
# ability id against the live GRID schema when the importer is built; the
# engine itself never invents ids, it only matches what the data carries.


@dataclass(frozen=True)
class InvalidationRule:
    direction: str      # "below": pattern must not fall under threshold
                        # "above": absence must not rise over threshold
    threshold: float
    min_matches: int    # newer matches required before the rule may speak
    covering: tuple = ()  # ((ability, weapon), ...) whose union is "coverage"
                          # — carried on R4 cards so their invalidation check
                          # measures the same thing the card claims


@dataclass
class CounterCard:
    rule_id: str
    title: str
    recommendation: str
    evidence: str
    invalidation: str
    rule: InvalidationRule | None = None


def _where(t: Tendency) -> tuple[str, str] | None:
    """(verb phrase, caveat) from the dominant evidence kind, or None.

    A kind must hold >= 90% of the qualifying events. Below that the evidence
    is genuinely mixed and no clean claim exists, so no card is issued.
    """
    if not t.kind_counts:
        return None
    total = sum(c for _k, c in t.kind_counts)
    kind, count = t.kind_counts[0]
    if count / total < 0.90:
        return None
    if kind == "placement":
        return ("placed in", "")
    if kind == "cast_origin":
        if t.weapon:
            # A weapon is held, not cast: the evidence is where the holder
            # stood, and the wording must not talk about an ability landing.
            return ("held in", " Evidence is the holder's recorded position "
                               "at that moment, not a confirmed anchor spot.")
        return ("cast from", " Evidence is cast origin only; where the ability "
                              "landed was not observed.")
    return ("inferred to land in", " The landing spot is inferred, not observed.")


def _evidence(t: Tendency) -> str:
    kinds = ", ".join(f"{k} ×{c}" for k, c in t.kind_counts) or "none"
    opps = f"{t.opponents} opponents"
    if t.scope_opponents:
        # "4 opponents" alone hides whether the other opponents in scope
        # were never faced or simply never showed the pattern.
        opps += f" of {t.scope_opponents} in scope"
    return (f"{t.qualifying_rounds}/{t.total_rounds} {t.side} rounds "
            f"({t.frequency:.0%}, 95% CI {t.ci_low:.0%}-{t.ci_high:.0%}); pattern "
            f"present in {t.matches_with_pattern} of {t.matches} matches vs "
            f"{opps}; zone {t.zone}, first {t.t_max:.0f}s; "
            f"evidence: {kinds}.")


def _strong(t: Tendency) -> bool:
    return (t.frequency >= 0.50 and t.ci_low >= 0.35
            and t.matches_with_pattern >= 3
            and t.matches > 0 and t.matches_with_pattern / t.matches >= 0.60)


def evaluate(t: Tendency) -> CounterCard | None:
    """Strong-pattern cards for a single tendency (R1–R3 defense, R5 attack)."""
    if not _strong(t):
        return None
    where = _where(t)
    if where is None:
        return None  # mixed evidence kinds: no clean claim, no card
    verb, caveat = where
    rule = InvalidationRule("below", 0.30, 2)
    if t.side == "attack":
        if t.ability in INFO and t.t_max <= 25:
            return CounterCard(
                "R5", "Deny the early recon",
                f"Expect {t.ability} {verb} {t.zone} early in attack rounds, "
                f"revealing defenders. Deny the information: hold non-default "
                f"off-angles, destroy the bolt where you can, and stay out of "
                f"its reveal radius.{caveat}",
                _evidence(t),
                "Invalidated if the recon appears in under 30% of attack "
                "rounds across the next 2 matches, or moves to a different "
                "player.", rule)
        return None
    if t.ability in PLACEABLE and t.zone in _choke_zones(t.map_name) and t.t_max <= 25:
        return CounterCard(
            "R1", "Coordinated clear before the choke",
            f"Expect {t.ability} {verb} {t.zone} early. Send a coordinated "
            f"utility-clear before committing numbers through {t.zone}, and keep "
            f"a second entry route live in case the setup has rotated.{caveat}",
            _evidence(t),
            "Invalidated if the pattern appears in under 30% of defense rounds "
            "across the next 2 matches, or the player changes.", rule)
    if t.ability in PLACEABLE and t.zone in SITE_ZONES:
        return CounterCard(
            "R2", "Pressure the opposite site",
            f"{t.zone} is anchored by {t.ability} {verb} there in most defense "
            f"rounds. Default toward pressuring the opposite site or splitting "
            f"late, and spend minimal utility clearing {t.zone} unless the round "
            f"demands it.{caveat}",
            _evidence(t),
            "Invalidated if the anchor appears in under 30% of rounds across the "
            "next 2 matches, or moves to a different player.", rule)
    if t.ability in PLACEABLE and t.t_max <= 25:
        return CounterCard(
            "R6", "Factor the off-site anchor",
            f"Expect {t.ability} {verb} {t.zone} in most defense rounds — it "
            f"is part of their default, not a tell for either site. Plan "
            f"mid-round timings and utility around it instead of reading it "
            f"as a site commitment.{caveat}",
            _evidence(t),
            "Invalidated if the pattern appears in under 30% of defense rounds "
            "across the next 2 matches, or moves to a different player.", rule)
    if t.weapon == "operator" and t.t_max <= 25:
        return CounterCard(
            "R3", "Anti-Operator opening",
            f"An Operator is {verb} {t.zone} in the opening seconds of most "
            f"defense rounds. Open with utility or a jiggle to force the shot, "
            f"never a dry swing, and prepare a trade before crossing {t.zone}.{caveat}",
            _evidence(t),
            "Invalidated if Operator possession in this window drops under 30% "
            "across the next 2 matches, or the weapon moves to another player.", rule)
    return None


def _reliable_keys(tendencies: list[Tendency]) -> set:
    """(ability, weapon) keys that watch a zone reliably (frequency >= 50%)."""
    return {_key(t) for t in tendencies
            if _covers(t) and t.frequency >= 0.50}


def combined_entry_coverage(tendencies: list[Tendency]):
    """(base cells, per-zone union of covered rounds, scope total).

    Coverage of an entry zone is the union of rounds in which ANY reliably
    used covering tendency (a placeable, or an Operator) appears there — the
    measure the R4 card is stated in.
    """
    entry_zones = _entry_zones(tendencies[0].map_name) if tendencies else ENTRY_ZONES
    reliable = _reliable_keys(tendencies)
    base = [t for t in tendencies if t.side == "defense"
            and _key(t) in reliable and t.zone in entry_zones
            and t.total_rounds >= 40 and t.matches >= 3]
    cover = {z: set() for z in entry_zones}
    for t in base:
        cover[t.zone] |= set(t.round_keys)
    total = max((t.total_rounds for t in base), default=0)
    return base, cover, total


def evaluate_all(tendencies: list[Tendency]) -> list[tuple[Tendency, CounterCard]]:
    """All cards for a scan: every strong card, plus AT MOST ONE absence card.

    The absence card goes to the entry zone with the least COMBINED placeable
    coverage — the union of rounds in which any reliably used placeable
    ability appears there — and only when that combined coverage is itself
    low (<= 15% of rounds). One ability's absence proves nothing while a
    teammate's utility covers the same ground.
    """
    out: list[tuple[Tendency, CounterCard]] = []
    for t in tendencies:
        card = evaluate(t)
        if card is not None:
            out.append((t, card))
    base, cover, total = combined_entry_coverage(tendencies)
    if base:
        entry_zones = _entry_zones(base[0].map_name)
        zone = min(entry_zones, key=lambda z: (len(cover[z]), z))
        cells = [t for t in base if t.zone == zone and t.ability in PLACEABLE]
        if total > 0 and len(cover[zone]) / total <= 0.15 and cells:
            cell = min(cells, key=lambda c: c.frequency)
            out.append((cell, CounterCard(
                "R4", "Probe the uncovered zone",
                f"Neither reliably used placeable utility nor an Operator "
                f"covers {zone} early: {len(cover[zone])} of {total} early "
                f"defense rounds. Probe {zone} with a low-cost default before "
                f"committing elsewhere; of the entry zones in this sample it "
                f"is the least covered.",
                _evidence(cell),
                "Invalidated if combined coverage of this zone rises above "
                "30% in the next 2 matches.",
                InvalidationRule("above", 0.30, 2,
                                 tuple(sorted(_reliable_keys(tendencies),
                                              key=str))))))
    return out


def zone_coverage(events, *, team: str, map_name: str, side: str, zone: str,
                  t_max: float, covering, manifest=None):
    """(covered rounds, scope rounds, scope matches) for one zone, directly.

    The R4 invalidation check measures coverage from the raw events with the
    covering keys the card carries — NOT through scan(), whose card-oriented
    gates (>= 40 rounds, >= 3 matches) would make the check unable to speak
    at exactly the "next 2 matches" horizon the card promises.
    """
    if manifest is not None:
        from .events import manifest_scope
        scope, _ = manifest_scope(manifest, team=team, map_name=map_name,
                                  side=side)
    else:
        scope = {(e.match_id, e.round_no) for e in events
                 if e.team == team and e.map_name == map_name and e.side == side}
    keys = set(covering)
    covered = {(e.match_id, e.round_no) for e in events
               if e.team == team and e.map_name == map_name and e.side == side
               and e.zone == zone and e.t <= t_max
               and (e.ability, e.weapon) in keys} & scope
    return len(covered), len(scope), len({m for m, _r in scope})


def check_invalidation(card: CounterCard, t: Tendency, new_events,
                       manifest=None) -> str:
    """Machine-check a card's invalidation rule against newer data.

    The rule travels on the card: strong cards (R1–R3, R5) die when the
    pattern falls under their threshold or moves to a new player; the
    absence card (R4) dies when the combined coverage it names — measured
    directly with the covering keys stored on the rule — rises over its
    threshold. Fewer newer matches than the rule requires means the check
    may not speak yet.
    """
    from .tendencies import detect
    if card.rule is None:
        return "no rule on card"
    r = card.rule
    if r.direction == "below":
        fresh = detect(new_events, team=t.team, map_name=t.map_name,
                       agent=t.agent, side=t.side, zone=t.zone, t_max=t.t_max,
                       ability=t.ability, weapon=t.weapon, manifest=manifest)
        if fresh.matches < r.min_matches:
            return "insufficient data"
        if fresh.frequency < r.threshold:
            return (f"invalidated: frequency fell to {fresh.frequency:.0%} over "
                    f"{fresh.total_rounds} newer rounds")
        # "Moved to a different player" means the original players are
        # GONE — a substitute appearing alongside them is a shared duty,
        # not a move, and must not kill the card.
        if t.players and fresh.players and not (set(t.players) & set(fresh.players)):
            return (f"invalidated: pattern moved from "
                    f"{', '.join(sorted(t.players))} to "
                    f"{', '.join(sorted(fresh.players))}")
        return "holds"
    # "above": direct coverage of the zone by the keys the card carries.
    covered, total, n_matches = zone_coverage(
        new_events, team=t.team, map_name=t.map_name, side=t.side,
        zone=t.zone, t_max=t.t_max, covering=r.covering, manifest=manifest)
    if n_matches < r.min_matches or total == 0:
        return "insufficient data"
    share = covered / total
    if share > r.threshold:
        return (f"invalidated: combined coverage of {t.zone} rose to "
                f"{share:.0%} over {total} newer rounds")
    return "holds"
