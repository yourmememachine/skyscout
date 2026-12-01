"""Anti-strat rule engine: deterministic counters tied to their evidence.

No generated tactics. Each rule fires only when its evidence thresholds are
met, and every card states what evidence would invalidate the recommendation.
"""
from dataclasses import dataclass
from .tendencies import Tendency

PLACEABLE = {"trapwire", "alarmbot", "razorvine", "trademark"}
CHOKE_ZONES = {"A Main", "B Main"}
SITE_ZONES = {"A Site", "B Site"}

@dataclass
class CounterCard:
    rule_id: str
    title: str
    recommendation: str
    evidence: str
    invalidation: str

def _evidence(t: Tendency) -> str:
    return (f"{t.qualifying_rounds}/{t.total_rounds} {t.side} rounds "
            f"({t.frequency:.0%}, 95% CI {t.ci_low:.0%}-{t.ci_high:.0%}) across "
            f"{t.matches} matches vs {t.opponents} opponents; "
            f"zone {t.zone}, first {t.t_max:.0f}s.")

def evaluate(t: Tendency) -> CounterCard | None:
    strong = t.frequency >= 0.50 and t.ci_low >= 0.35 and t.matches >= 3
    # R1 — repeated early choke utility: clear it before committing.
    if strong and t.ability in PLACEABLE and t.zone in CHOKE_ZONES and t.t_max <= 25:
        return CounterCard(
            "R1", "Coordinated clear before the choke",
            f"Expect {t.ability} in {t.zone} early. Send a coordinated utility-clear "
            f"before committing numbers through {t.zone}, and keep a second entry "
            f"route live in case the setup has rotated.",
            _evidence(t),
            "Invalidated if the next 2 matches show the placement in under 30% of "
            "defense rounds, or the player/agent changes.")
    # R2 — consistent site-anchored placeable: attack the other site or split.
    if strong and t.ability in PLACEABLE and t.zone in SITE_ZONES:
        return CounterCard(
            "R2", "Pressure the opposite site",
            f"{t.zone} is anchored by {t.ability} in most defense rounds. Default "
            f"toward pressuring the opposite site or splitting late, and spend "
            f"minimal utility clearing {t.zone} unless the round demands it.",
            _evidence(t),
            "Invalidated if the anchor appears in under 30% of rounds across the "
            "next 2 matches, or a second sentinel starts covering this site.")
    # R3 — repeated early Operator setup: do not dry-peek the zone early.
    if strong and t.weapon == "operator" and t.t_max <= 25:
        return CounterCard(
            "R3", "Anti-Operator opening",
            f"An Operator is set up in {t.zone} in the opening seconds of most "
            f"defense rounds. Open with utility or a jiggle to force the shot, "
            f"never a dry swing, and prepare a trade before crossing {t.zone}.",
            _evidence(t),
            "Invalidated if Operator possession in this window drops under 30% "
            "across the next 2 matches, or the weapon moves to another player.")
    # R4 — persistent absence: a zone the opponent rarely covers early.
    if (t.frequency <= 0.15 and t.total_rounds >= 40 and t.matches >= 3
            and t.ability in PLACEABLE):
        return CounterCard(
            "R4", "Probe the uncovered zone",
            f"{t.ability} almost never appears in {t.zone} early. Probe {t.zone} "
            f"with a low-cost default before committing elsewhere; it is the "
            f"least-covered entry in the sample.",
            _evidence(t),
            "Invalidated if coverage rises above 30% in the next 2 matches.")
    return None
