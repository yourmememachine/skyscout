"""Tendency detection: round-based frequencies with honest evidence.

A frequency counts ROUNDS containing at least one qualifying event — never
raw cast counts. Every tendency carries its breadth (matches, and matches in
which the pattern actually shows), the players and spatial evidence kinds
behind it, and an interval that respects match clustering: rounds inside one
match are not independent, so the reported interval is the union of the
Wilson interval and a match-clustered interval — never narrower than either.

detect() (one cell) and scan() (all cells) share the single _assemble()
builder, so the statistics can never drift between the two paths.
"""
from dataclasses import dataclass
from .events import Event, wilson_interval

# t critical values (95%, two-sided) by degrees of freedom = matches - 1.
_T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36,
        8: 2.31, 9: 2.26, 10: 2.23, 12: 2.18, 15: 2.13, 20: 2.09, 30: 2.04}


def _t95(df: int) -> float:
    """t critical value, rounding df DOWN to the nearest tabulated entry.

    Rounding down widens the interval; falling back to the z value 1.96 for
    untabulated df (11, 13, 14, ...) would silently narrow it.
    """
    keys = [k for k in _T95 if k <= df]
    return _T95[max(keys)] if keys else 12.71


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
    opponents: int              # distinct opponents in matches where the pattern shows
    players: tuple              # players behind the qualifying events
    spatial_kinds: tuple        # sorted evidence kinds among qualifying events
    kind_counts: tuple          # ((kind, event count), ...) by count, descending
    round_keys: tuple           # ((match_id, round_no), ...) behind the claim
    scope_opponents: int = 0    # distinct opponents across ALL matches in scope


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
    half = _t95(k - 1) * (var ** 0.5)
    return (max(0.0, p - half), min(1.0, p + half))


def _assemble(*, team: str, map_name: str, agent: str, side: str, zone: str,
              t_max: float, ability: str | None, weapon: str | None,
              scope_rounds: set, hits: list[Event],
              match_opponents: dict) -> Tendency:
    """Build a Tendency from a precomputed scope and the qualifying events."""
    qualifying = {(e.match_id, e.round_no) for e in hits} & scope_rounds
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
    present = {m for m, (a, b) in per_match.items()
               if b > 0 and a / b >= BREADTH_MIN_SHARE}
    opps = {match_opponents[m] for m in present if m in match_opponents}
    all_opps = {match_opponents[m] for m in per_match if m in match_opponents}
    kind_counter: dict[str, int] = {}
    players: set = set()
    for e in hits:
        if (e.match_id, e.round_no) in qualifying:
            kind_counter[e.spatial_kind] = kind_counter.get(e.spatial_kind, 0) + 1
            players.add(e.player)
    kind_counts = tuple(sorted(kind_counter.items(), key=lambda kv: -kv[1]))
    return Tendency(team=team, map_name=map_name, agent=agent, ability=ability,
                    weapon=weapon, side=side, zone=zone, t_max=t_max,
                    qualifying_rounds=q, total_rounds=total, frequency=freq,
                    ci_low=lo, ci_high=hi, matches=len(per_match),
                    matches_with_pattern=len(present),
                    opponents=len(opps), players=tuple(sorted(players)),
                    spatial_kinds=tuple(sorted(kind_counter)),
                    kind_counts=kind_counts,
                    round_keys=tuple(sorted(qualifying)),
                    scope_opponents=len(all_opps))


def detect(events: list[Event], *, team: str, map_name: str, agent: str,
           side: str, zone: str, t_max: float,
           ability: str | None = None, weapon: str | None = None,
           player: str | None = None, manifest=None) -> Tendency:
    # Scope: every round the team played on this map+side. Rounds must NOT be
    # scoped by the agent's own events — that makes the denominator count only
    # rounds where the pattern already fired, a tautology (an Operator holder
    # would score 100% by construction). When a round manifest is supplied it
    # is the scope: rounds that produced no event still count. Without one,
    # the scope falls back to the rounds visible in the events, and callers
    # label that provenance rather than hiding it.
    if manifest is not None:
        from .events import manifest_scope
        scope_rounds, match_opponents = manifest_scope(
            manifest, team=team, map_name=map_name, side=side)
    else:
        scope_rounds = {(e.match_id, e.round_no) for e in events
                        if e.team == team and e.map_name == map_name
                        and e.side == side}
        match_opponents = {e.match_id: e.opponent for e in events
                           if e.team == team
                           and (e.match_id, e.round_no) in scope_rounds}
    hits = [e for e in events
            if e.team == team and e.map_name == map_name and e.agent == agent
            and e.side == side and e.zone == zone and e.t <= t_max
            and (ability is None or e.ability == ability)
            and (weapon is None or e.weapon == weapon)
            and (player is None or e.player == player)]
    return _assemble(team=team, map_name=map_name, agent=agent, side=side,
                     zone=zone, t_max=t_max, ability=ability, weapon=weapon,
                     scope_rounds=scope_rounds, hits=hits,
                     match_opponents=match_opponents)


def qualifying_events(events: list[Event], t: Tendency) -> list[Event]:
    """The actual events behind a tendency — the map layer's raw material.

    Same predicate as detect()/scan(): the tendency's agent, ability or
    weapon, zone, side and time window, restricted to its qualifying rounds.
    """
    keys = set(t.round_keys)
    out = [e for e in events
           if (e.match_id, e.round_no) in keys
           and e.team == t.team and e.map_name == t.map_name
           and e.agent == t.agent and e.side == t.side and e.zone == t.zone
           and e.t <= t.t_max
           and (t.ability is None or e.ability == t.ability)
           and (t.weapon is None or e.weapon == t.weapon)]
    return sorted(out, key=lambda e: (e.match_id, e.round_no, e.t))
