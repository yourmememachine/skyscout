"""Scan a dataset for candidate tendencies across zones.

Enumerates the (agent, ability) and (agent, weapon) pairs actually present,
tests each against every zone in an early-round window, and returns the
patterns with enough rounds behind them to be worth a coach's attention.
"""
from .events import Event
from .tendencies import Tendency, detect
from .zones import MAPS

def scan(events: list[Event], *, team: str, map_name: str, side: str = "defense",
         t_max: float = 25, min_rounds: int = 20) -> list[Tendency]:
    pairs = set()
    for e in events:
        if e.team == team and e.map_name == map_name and e.side == side:
            if e.kind == "ability_cast" and e.ability:
                pairs.add((e.agent, e.ability, None))
            elif e.kind == "weapon_possession" and e.weapon:
                pairs.add((e.agent, None, e.weapon))
    found: list[Tendency] = []
    for agent, ability, weapon in sorted(pairs):
        for zone in MAPS[map_name]:
            t = detect(events, team=team, map_name=map_name, agent=agent, side=side,
                       zone=zone, t_max=t_max, ability=ability, weapon=weapon)
            if t.total_rounds >= min_rounds and t.qualifying_rounds > 0:
                found.append(t)
    found.sort(key=lambda t: (-t.frequency, -t.qualifying_rounds))
    return found
