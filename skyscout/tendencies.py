"""Tendency detection: round-based frequencies with honest evidence.

A frequency counts ROUNDS containing at least one qualifying event — never
raw cast counts. Every tendency carries its breadth (matches, and matches in
which the pattern actually shows), the spatial evidence kinds behind it, and
an interval that respects match clustering: rounds inside one match are not
independent, so the reported interval is the union of the Wilson interval and
a match-clustered interval — never narrower than either.
"""
from dataclasses import dataclass
from .events import Event, wilson_interval

# t critical values (95%, two-sided) by degrees of freedom = matches - 1.
_T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36,
        8: 2.31, 9: 2.26, 10: 2.23, 12: 2.18, 15: 2.13, 20: 2.09, 30: 2.04}

# A match counts toward pattern breadth when at least this share of its
# rounds qualify — a pattern that appears once in a match is not a habit.
BREADTH_MIN_SHARE = 0.25


@dataclass
class Tendency:
    team: str
    map_name: str
    agent: str
    ability: str | None
    weapon: str | None
    side: str
    zone: str
    t_max: float
    qualifying_rounds: int
    total_rounds: int
    frequency: float
    ci_low: float
    ci_high: float
    matches: int                # matches in scope
    matches_with_pattern: int   # matches where >= BREADTH_MIN_SHARE of rounds qualify
    opponents: int
    spatial_kinds: tuple        # sorted evidence kinds among qualifying events
    round_keys: tuple           # ((match_id, round_no), ...) behind the claim


def cluster_interval(per_match: list[tuple[int, int]]) -> tuple[float, float] | None:
    """Match-clustered interval for a proportion.

    per_match holds (qualifying, total) per match. The variance is computed
    from match-level deviations, so a pattern carried by one hot match gets a
    wide interval instead of a confident one. Returns None when there are too
    few matches to say anything.
    """
    k = len(per_match)
    n = sum(b for _, b in per_match)
    if k < 2 or n == 0:
        return None
    p = sum(a for a, _ in per_match) / n
    var = (k / (k - 1)) * sum((a - p * b) ** 2 for a, b in per_match) / (n * n)
    half = _T95.get(k - 1, 1.96) * (var ** 0.5)
    return (max(0.0, p - half), min(1.0, p + half))


def detect(events: list[Event], *, team: str, map_name: str, agent: str,
           side: str, zone: str, t_max: float,
           ability: str | None = None, weapon: str | None = None,
           player: str | None = None) -> Tendency:
    # Scope: every round the team played on this map+side. Rounds must NOT be
    # scoped by the agent's own events — that makes the denominator count only
    # rounds where the pattern already fired, a tautology (an Operator holder
    # would score 100% by construction). Whether the agent was fielded in a
    # round with no recorded event is a data-coverage caveat, stated in the
    # methodology, not silently baked into the denominator.
    scope_rounds = {(e.match_id, e.round_no) for e in events
                    if e.team == team and e.map_name == map_name
                    and e.side == side}
    qualifying: set = set()
    kinds: set = set()
    for e in events:
        if (e.team == team and e.map_name == map_name and e.agent == agent
                and e.side == side and e.zone == zone and e.t <= t_max
                and (ability is None or e.ability == ability)
                and (weapon is None or e.weapon == weapon)
                and (player is None or e.player == player)):
            qualifying.add((e.match_id, e.round_no))
            kinds.add(e.spatial_kind)
        # note: kinds are collected before the scope intersection; a kind seen
        # only outside scope cannot occur because qualifying events are drawn
        # from the team's own rounds on this map+side by construction.
    qualifying &= scope_rounds
    q = len(qualifying)
    total = len(scope_rounds)
    freq = q / total if total else 0.0
    lo, hi = wilson_interval(q, total)
    per_match: dict[str, list[int]] = {}
    for m, _r in scope_rounds:
        per_match.setdefault(m, [0, 0])[1] += 1
    for m, _r in qualifying:
        per_match[m][0] += 1
    pm = [(a, b) for a, b in per_match.values()]
    ci = cluster_interval(pm)
    if ci is not None:
        lo, hi = min(lo, ci[0]), max(hi, ci[1])
    with_pattern = sum(1 for a, b in pm if b > 0 and a / b >= BREADTH_MIN_SHARE)
    match_ids = set(per_match)
    opps = {e.opponent for e in events if e.match_id in match_ids and e.team == team}
    return Tendency(team=team, map_name=map_name, agent=agent, ability=ability,
                    weapon=weapon, side=side, zone=zone, t_max=t_max,
                    qualifying_rounds=q, total_rounds=total, frequency=freq,
                    ci_low=lo, ci_high=hi, matches=len(match_ids),
                    matches_with_pattern=with_pattern,
                    opponents=len(opps), spatial_kinds=tuple(sorted(kinds)),
                    round_keys=tuple(sorted(qualifying)))
