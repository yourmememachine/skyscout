"""Anti-strat rule engine: deterministic counters tied to their evidence.

No generated tactics. Each rule fires only when its evidence thresholds are
met, and every card carries the rule that would invalidate it as data —
check_invalidation() applies that rule to newer events, so invalidation is
evaluated, not just narrated.

Honesty gates, all enforced here rather than in prose:
- Cards are defense-side only; the wording assumes a defense setup.
- Wording follows the dominant spatial evidence kind: a placement is "placed
  in", a cast origin is "cast from" with an explicit note that the landing
  spot was not observed, an inference is labelled inferred. A card needs one
  kind to hold at least 90% of the qualifying events; a genuinely mixed
  evidence base earns no card, and any minority kind is counted in the
  evidence line.
- "Strong" requires breadth: the pattern must show in at least 3 matches and
  in at least 60% of the matches in scope — a pooled percentage carried by
  one hot match earns no card.
- The single absence card (R4) is chosen by COMBINED placeable coverage of
  each entry zone (the union of rounds covered by any reliably used
  placeable), never by one ability's numbers alone.
"""
from dataclasses import dataclass
from .tendencies import Tendency

PLACEABLE = {"trapwire", "alarmbot", "razorvine", "trademark", "shear",
             "turret"}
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
        return ("cast from", " Evidence is cast origin only; where the ability "
                              "landed was not observed.")
    return ("inferred to land in", " The landing spot is inferred, not observed.")


def _evidence(t: Tendency) -> str:
    kinds = ", ".join(f"{k} ×{c}" for k, c in t.kind_counts) or "none"
    return (f"{t.qualifying_rounds}/{t.total_rounds} {t.side} rounds "
            f"({t.frequency:.0%}, 95% CI {t.ci_low:.0%}-{t.ci_high:.0%}); pattern "
            f"present in {t.matches_with_pattern} of {t.matches} matches vs "
            f"{t.opponents} opponents; zone {t.zone}, first {t.t_max:.0f}s; "
            f"evidence: {kinds}.")


def _strong(t: Tendency) -> bool:
    return (t.side == "defense" and t.frequency >= 0.50 and t.ci_low >= 0.35
            and t.matches_with_pattern >= 3
            and t.matches > 0 and t.matches_with_pattern / t.matches >= 0.60)


def evaluate(t: Tendency) -> CounterCard | None:
    """Strong-pattern cards (R1–R3) for a single tendency."""
    if not _strong(t):
        return None
    where = _where(t)
    if where is None:
        return None  # mixed evidence kinds: no clean claim, no card
    verb, caveat = where
    rule = InvalidationRule("below", 0.30, 2)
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
            "next 2 matches, or a second sentinel starts covering this site.", rule)
    if t.weapon == "operator" and t.t_max <= 25:
        return CounterCard(
            "R3", "Anti-Operator opening",
            f"An Operator is set up in {t.zone} in the opening seconds of most "
            f"defense rounds. Open with utility or a jiggle to force the shot, "
            f"never a dry swing, and prepare a trade before crossing {t.zone}.{caveat}",
            _evidence(t),
            "Invalidated if Operator possession in this window drops under 30% "
            "across the next 2 matches, or the weapon moves to another player.", rule)
    return None


def combined_entry_coverage(tendencies: list[Tendency]):
    """(base cells, per-zone union of covered rounds, scope total).

    Coverage of an entry zone is the union of rounds in which ANY reliably
    used placeable ability appears there — the measure both the R4 card and
    its invalidation check are stated in.
    """
    entry_zones = _entry_zones(tendencies[0].map_name) if tendencies else ENTRY_ZONES
    reliable = {t.ability for t in tendencies
                if t.ability in PLACEABLE and t.frequency >= 0.50}
    base = [t for t in tendencies if t.side == "defense"
            and t.ability in reliable and t.zone in entry_zones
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
        if total > 0 and len(cover[zone]) / total <= 0.15:
            cell = min((t for t in base if t.zone == zone),
                       key=lambda c: c.frequency)
            out.append((cell, CounterCard(
                "R4", "Probe the uncovered zone",
                f"Placeable utility of any kind covers {zone} in only "
                f"{len(cover[zone])} of {total} early defense rounds, while this "
                f"team uses its placeables reliably elsewhere. Probe {zone} with "
                f"a low-cost default before committing elsewhere; of the entry "
                f"zones in this sample it is the least covered.",
                _evidence(cell),
                "Invalidated if combined placeable coverage of this zone rises "
                "above 30% in the next 2 matches.",
                InvalidationRule("above", 0.30, 2))))
    return out


def check_invalidation(card: CounterCard, t: Tendency, new_events) -> str:
    """Machine-check a card's invalidation rule against newer data.

    The rule travels on the card: strong cards (R1–R3) die when the pattern
    falls under their threshold or moves to a new player; the absence card
    (R4) dies when coverage rises over its threshold. Fewer newer matches
    than the rule requires means the check may not speak yet.
    """
    from .tendencies import detect
    if card.rule is None:
        return "no rule on card"
    r = card.rule
    fresh = detect(new_events, team=t.team, map_name=t.map_name, agent=t.agent,
                   side=t.side, zone=t.zone, t_max=t.t_max,
                   ability=t.ability, weapon=t.weapon)
    if fresh.matches < r.min_matches:
        return "insufficient data"
    if r.direction == "below":
        if fresh.frequency < r.threshold:
            return (f"invalidated: frequency fell to {fresh.frequency:.0%} over "
                    f"{fresh.total_rounds} newer rounds")
        new_players = set(fresh.players) - set(t.players)
        if t.players and new_players:
            return f"invalidated: pattern moved to a new player ({', '.join(sorted(new_players))})"
    else:  # "above": recompute the COMBINED placeable coverage of the zone
        # on the newer data — the same measure the R4 card is stated in.
        from .scan import scan
        _base, cover, total = combined_entry_coverage(
            scan(new_events, team=t.team, map_name=t.map_name, side=t.side,
                 t_max=t.t_max))
        if total == 0:
            return "insufficient data"
        share = len(cover[t.zone]) / total
        if share > r.threshold:
            return (f"invalidated: combined coverage of {t.zone} rose to "
                    f"{share:.0%} over {total} newer rounds")
    return "holds"
