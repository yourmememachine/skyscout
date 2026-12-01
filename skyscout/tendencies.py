"""Tendency detection: round-based frequencies with honest evidence.

A frequency counts ROUNDS containing at least one qualifying event — never
raw cast counts. Every tendency carries its breadth (matches, opponents) and
a Wilson interval, plus the round keys behind it for the evidence explorer.
"""
from dataclasses import dataclass
from .events import Event, wilson_interval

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
    matches: int
    opponents: int
    round_keys: tuple  # ((match_id, round_no), ...) behind the claim

def detect(events: list[Event], *, team: str, map_name: str, agent: str,
           side: str, zone: str, t_max: float,
           ability: str | None = None, weapon: str | None = None) -> Tendency:
    # Scope: every round the team played on this map+side. Rounds must NOT be
    # scoped by the agent's own events — that makes the denominator count only
    # rounds where the pattern already fired, a tautology (an Operator holder
    # would score 100% by construction). Whether the agent was fielded in a
    # round with no recorded event is a data-coverage caveat, stated in the
    # methodology, not silently baked into the denominator.
    scope_rounds = {(e.match_id, e.round_no) for e in events
                    if e.team == team and e.map_name == map_name
                    and e.side == side}
    qualifying = set()
    for e in events:
        if (e.team == team and e.map_name == map_name and e.agent == agent
                and e.side == side and e.zone == zone and e.t <= t_max
                and (ability is None or e.ability == ability)
                and (weapon is None or e.weapon == weapon)):
            qualifying.add((e.match_id, e.round_no))
    q = len(qualifying & scope_rounds)
    total = len(scope_rounds)
    freq = q / total if total else 0.0
    lo, hi = wilson_interval(q, total)
    match_ids = {m for m, _ in scope_rounds}
    opps = {e.opponent for e in events if e.match_id in match_ids and e.team == team}
    return Tendency(team=team, map_name=map_name, agent=agent, ability=ability,
                    weapon=weapon, side=side, zone=zone, t_max=t_max,
                    qualifying_rounds=q, total_rounds=total, frequency=freq,
                    ci_low=lo, ci_high=hi, matches=len(match_ids),
                    opponents=len(opps), round_keys=tuple(sorted(qualifying)))
