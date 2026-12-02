"""Scan a dataset for candidate tendencies across zones.

Enumerates the (agent, ability) and (agent, weapon) pairs actually present,
tests each against every zone in an early-round window, and returns the
patterns with enough rounds behind them to be worth a coach's attention.

Implementation notes:
- Pairs are sorted with a None-safe key — an agent can hold both ability and
  weapon events (Chamber: Trademark + Operator), and a naive sort compares
  None against str and crashes on exactly the real data the demo never had.
- Zero-hit cells for placeable abilities in the entry zones are included, so
  a genuine absence is visible to the anti-strat layer instead of being
  silently dropped.
- Every cell is computed with tendencies.detect itself (no parallel math to
  drift), over event lists grouped once per pair.
"""
from .events import Event
from .tendencies import Tendency, detect
from .zones import MAPS
from .antistrat import PLACEABLE, ENTRY_ZONES


def scan(events: list[Event], *, team: str, map_name: str, side: str = "defense",
         t_max: float = 25, min_rounds: int = 20) -> list[Tendency]:
    scoped = [e for e in events
              if e.team == team and e.map_name == map_name and e.side == side]
    total_rounds = len({(e.match_id, e.round_no) for e in scoped})
    if total_rounds < min_rounds:
        return []
    pairs = set()
    for e in scoped:
        if e.kind == "ability_cast" and e.ability:
            pairs.add((e.agent, e.ability, None))
        elif e.kind == "weapon_possession" and e.weapon:
            pairs.add((e.agent, None, e.weapon))
    found: list[Tendency] = []
    seen_cells = set()
    for agent, ability, weapon in sorted(pairs, key=lambda p: tuple(v or "" for v in p)):
        for zone in MAPS[map_name]:
            t = detect(events, team=team, map_name=map_name, agent=agent, side=side,
                       zone=zone, t_max=t_max, ability=ability, weapon=weapon)
            if t.total_rounds >= min_rounds and t.qualifying_rounds > 0:
                found.append(t)
                seen_cells.add((agent, ability, weapon, zone))
    # Zero-hit entry-zone cells for placeable abilities: true absences.
    for agent, ability, weapon in sorted(pairs, key=lambda p: tuple(v or "" for v in p)):
        if ability not in PLACEABLE:
            continue
        for zone in ENTRY_ZONES:
            if (agent, ability, weapon, zone) in seen_cells:
                continue
            t = detect(events, team=team, map_name=map_name, agent=agent, side=side,
                       zone=zone, t_max=t_max, ability=ability, weapon=weapon)
            if t.total_rounds >= min_rounds and t.qualifying_rounds == 0:
                found.append(t)
    found.sort(key=lambda t: (-t.frequency, -t.qualifying_rounds))
    return found
