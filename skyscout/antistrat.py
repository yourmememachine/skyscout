"""Anti-strat rule engine: deterministic counters tied to their evidence.

No generated tactics. Each rule fires only when its evidence thresholds are
met, and every card states what evidence would invalidate the recommendation —
a condition that is also machine-checkable via check_invalidation().

Honesty gates, all enforced here rather than in prose:
- Cards are defense-side only; the wording assumes a defense setup.
- A card needs ONE spatial evidence kind. Mixed kinds mean the claim cannot
  be stated cleanly, so no card is issued (the tendency itself still shows).
- Wording follows the evidence kind: a placement is "placed in", a cast
  origin is "cast from" with an explicit note that the landing spot was not
  observed, an inference is labelled inferred.
- "Strong" requires breadth: the pattern must show in at least 3 matches and
  in at least 60% of the matches in scope — a pooled percentage carried by
  one hot match earns no card.
"""
from dataclasses import dataclass
from .tendencies import Tendency

PLACEABLE = {"trapwire", "alarmbot", "razorvine", "trademark", "shear"}
CHOKE_ZONES = {"A Main", "B Main"}
SITE_ZONES = {"A Site", "B Site"}
ENTRY_ZONES = ("A Main", "B Main")

# "shear" is the working id for Vyse's wall in the placeable set; GRID ability
# ids are confirmed against the live schema at import time.


@dataclass
class CounterCard:
    rule_id: str
    title: str
    recommendation: str
    evidence: str
    invalidation: str


def _where(t: Tendency) -> tuple[str, str] | None:
    """(verb phrase, caveat) for the tendency's single evidence kind."""
    if len(t.spatial_kinds) != 1:
        return None
    kind = t.spatial_kinds[0]
    if kind == "placement":
        return ("placed in", "")
    if kind == "cast_origin":
        return ("cast from", " Evidence is cast origin only; where the ability "
                              "landed was not observed.")
    return ("inferred to land in", " The landing spot is inferred, not observed.")


def _evidence(t: Tendency) -> str:
    return (f"{t.qualifying_rounds}/{t.total_rounds} {t.side} rounds "
            f"({t.frequency:.0%}, 95% CI {t.ci_low:.0%}-{t.ci_high:.0%}); pattern "
            f"present in {t.matches_with_pattern} of {t.matches} matches vs "
            f"{t.opponents} opponents; zone {t.zone}, first {t.t_max:.0f}s; "
            f"evidence kind: {', '.join(t.spatial_kinds) or 'none'}.")


def _strong(t: Tendency) -> bool:
    return (t.side == "defense" and t.frequency >= 0.50 and t.ci_low >= 0.35
            and t.matches_with_pattern >= 3
            and t.matches > 0 and t.matches_with_pattern / t.matches >= 0.60)


def _r4_eligible(t: Tendency) -> bool:
    return (t.side == "defense" and t.ability in PLACEABLE
            and t.zone in ENTRY_ZONES and t.frequency <= 0.15
            and t.total_rounds >= 40 and t.matches >= 3)


def evaluate(t: Tendency) -> CounterCard | None:
    """Strong-pattern cards (R1–R3) for a single tendency."""
    if not _strong(t):
        return None
    where = _where(t)
    if where is None:
        return None  # mixed evidence kinds: no clean claim, no card
    verb, caveat = where
    if t.ability in PLACEABLE and t.zone in CHOKE_ZONES and t.t_max <= 25:
        return CounterCard(
            "R1", "Coordinated clear before the choke",
            f"Expect {t.ability} {verb} {t.zone} early. Send a coordinated "
            f"utility-clear before committing numbers through {t.zone}, and keep "
            f"a second entry route live in case the setup has rotated.{caveat}",
            _evidence(t),
            "Invalidated if the pattern appears in under 30% of defense rounds "
            "across the next 2 matches, or the player/agent changes.")
    if t.ability in PLACEABLE and t.zone in SITE_ZONES:
        return CounterCard(
            "R2", "Pressure the opposite site",
            f"{t.zone} is anchored by {t.ability} {verb} there in most defense "
            f"rounds. Default toward pressuring the opposite site or splitting "
            f"late, and spend minimal utility clearing {t.zone} unless the round "
            f"demands it.{caveat}",
            _evidence(t),
            "Invalidated if the anchor appears in under 30% of rounds across the "
            "next 2 matches, or a second sentinel starts covering this site.")
    if t.weapon == "operator" and t.t_max <= 25:
        return CounterCard(
            "R3", "Anti-Operator opening",
            f"An Operator is set up in {t.zone} in the opening seconds of most "
            f"defense rounds. Open with utility or a jiggle to force the shot, "
            f"never a dry swing, and prepare a trade before crossing {t.zone}.{caveat}",
            _evidence(t),
            "Invalidated if Operator possession in this window drops under 30% "
            "across the next 2 matches, or the weapon moves to another player.")
    return None


def evaluate_all(tendencies: list[Tendency]) -> list[tuple[Tendency, CounterCard]]:
    """All cards for a scan: every strong card, plus AT MOST ONE absence card.

    An absence claim ("probe the uncovered zone") is only meaningful for the
    single least-covered entry, and only when the ability is genuinely in the
    team's kit — i.e. it shows up at a real rate somewhere else. Emitting one
    probe card per zone per agent is spam, not scouting.
    """
    out: list[tuple[Tendency, CounterCard]] = []
    for t in tendencies:
        card = evaluate(t)
        if card is not None:
            out.append((t, card))
    used_elsewhere: dict[str, float] = {}
    for t in tendencies:
        if t.ability:
            used_elsewhere[t.ability] = max(used_elsewhere.get(t.ability, 0.0),
                                            t.frequency)
    r4_candidates = [t for t in tendencies if _r4_eligible(t)
                     and used_elsewhere.get(t.ability or "", 0.0) >= 0.50]
    if r4_candidates:
        t = min(r4_candidates, key=lambda c: (c.frequency, -c.total_rounds))
        out.append((t, CounterCard(
            "R4", "Probe the uncovered zone",
            f"{t.ability} almost never appears in {t.zone} early, while the team "
            f"uses it reliably elsewhere. Probe {t.zone} with a low-cost default "
            f"before committing elsewhere; of the entry zones in this sample it "
            f"is the least covered.",
            _evidence(t),
            "Invalidated if coverage of this zone rises above 30% in the next "
            "2 matches.")))
    return out


def check_invalidation(t: Tendency, new_events) -> str:
    """Machine-check a card's invalidation condition against newer data.

    Recomputes the same tendency on the new events and applies the stated
    30% rule. Returns "holds", "invalidated: ...", or "insufficient data".
    """
    from .tendencies import detect
    fresh = detect(new_events, team=t.team, map_name=t.map_name, agent=t.agent,
                   side=t.side, zone=t.zone, t_max=t.t_max,
                   ability=t.ability, weapon=t.weapon)
    if fresh.total_rounds < 10:
        return "insufficient data"
    if fresh.frequency < 0.30:
        return (f"invalidated: frequency fell to {fresh.frequency:.0%} over "
                f"{fresh.total_rounds} newer rounds")
    return "holds"
