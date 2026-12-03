"""Scan a dataset for candidate tendencies across zones.

Enumerates the (agent, ability) and (agent, weapon) pairs actually present,
tests each against every zone in an early-round window, and returns the
patterns with enough rounds behind them to be worth a coach's attention.

Implementation notes:
- Single pass: the scope, the per-match opponents, and the qualifying events
  per cell are grouped once, then every cell is built by the same
  tendencies._assemble() that detect() uses — one source of statistical
  truth, and no pairs × zones × events blow-up on real data volumes.
- Pairs are keyed with None in the unused slot and never sorted against
  strings — an agent can hold both ability and weapon events (Chamber:
  Trademark + Operator), and a naive sort crashes on exactly that.
- Zero-hit cells for placeable abilities in the entry zones are included, so
  a genuine absence is visible to the anti-strat layer instead of being
  silently dropped.
"""
from .events import Event
from .tendencies import Tendency, _assemble
from .zones import MAPS
from .antistrat import PLACEABLE, _entry_zones


def scan(events: list[Event], *, team: str, map_name: str, side: str = "defense",
         t_max: float = 25, min_rounds: int = 20,
         manifest=None) -> list[Tendency]:
    scoped = [e for e in events
              if e.team == team and e.map_name == map_name and e.side == side]
    if manifest is not None:
        from .events import manifest_scope
        scope_rounds, match_opponents = manifest_scope(
            manifest, team=team, map_name=map_name, side=side)
    else:
        scope_rounds = {(e.match_id, e.round_no) for e in scoped}
        match_opponents = {e.match_id: e.opponent for e in scoped}
    if len(scope_rounds) < min_rounds:
        return []
    hits: dict[tuple, list[Event]] = {}
    pairs = set()
    for e in scoped:
        if e.kind == "ability_cast" and e.ability:
            key = (e.agent, e.ability, None, e.zone)
            pairs.add(key[:3])
        elif e.kind == "weapon_possession" and e.weapon:
            key = (e.agent, None, e.weapon, e.zone)
            pairs.add(key[:3])
        else:
            continue
        if e.t <= t_max:
            hits.setdefault(key, []).append(e)
    found: list[Tendency] = []
    for agent, ability, weapon in pairs:
        for zone in MAPS[map_name]:
            cell_hits = hits.get((agent, ability, weapon, zone), [])
            t = _assemble(team=team, map_name=map_name, agent=agent, side=side,
                          zone=zone, t_max=t_max, ability=ability, weapon=weapon,
                          scope_rounds=scope_rounds, hits=cell_hits,
                          match_opponents=match_opponents)
            if t.qualifying_rounds > 0:
                found.append(t)
            elif (ability in PLACEABLE and zone in _entry_zones(map_name)
                    and t.total_rounds >= min_rounds):
                found.append(t)  # true absence, kept for the anti-strat layer
    found.sort(key=lambda t: (-t.frequency, -t.qualifying_rounds))
    return found
