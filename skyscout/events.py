"""Canonical event model for SkyScout.

Every data source (GRID feed, synthetic generator, future importers) enters the
pipeline as these events. Spatial honesty is a field, not a comment: an event is
a confirmed placement, a cast origin, or an inferred landing, and the analysis
layer never mixes the three without saying so.
"""
from dataclasses import dataclass, field
import math

SPATIAL_KINDS = ("placement", "cast_origin", "inferred")
SIDES = ("attack", "defense")

@dataclass(frozen=True)
class Event:
    match_id: str
    round_no: int
    map_name: str
    patch: str
    team: str
    opponent: str
    player: str
    agent: str
    side: str               # "attack" | "defense"
    kind: str               # "ability_cast" | "weapon_possession"
    ability: str | None     # e.g. "trapwire"; None for weapon events
    weapon: str | None      # e.g. "operator"; None for ability events
    x: float                # normalized map coordinate 0..1
    y: float                # normalized map coordinate 0..1
    zone: str               # callout zone name
    t: float                # seconds into the round
    spatial_kind: str       # one of SPATIAL_KINDS

    def __post_init__(self):
        if self.side not in SIDES:
            raise ValueError(f"bad side {self.side!r}")
        if self.spatial_kind not in SPATIAL_KINDS:
            raise ValueError(f"bad spatial_kind {self.spatial_kind!r}")
        if not (0.0 <= self.x <= 1.0 and 0.0 <= self.y <= 1.0):
            raise ValueError("coordinates must be normalized 0..1")

@dataclass(frozen=True)
class RoundRecord:
    """One round a team played, whether or not it produced any event.

    A round manifest is the denominator source of truth: frequencies are
    qualifying rounds over rounds PLAYED, and a round with no recorded event
    still counts. Importers supply a manifest alongside the events; without
    one, the analysis falls back to the rounds visible in the events and
    says so.
    """
    match_id: str
    round_no: int
    team: str
    map_name: str
    side: str
    opponent: str


def manifest_scope(manifest, *, team: str, map_name: str, side: str):
    """(scope_rounds, match_opponents) from a round manifest."""
    scope = {(r.match_id, r.round_no) for r in manifest
             if r.team == team and r.map_name == map_name and r.side == side}
    opponents = {r.match_id: r.opponent for r in manifest
                 if r.team == team and r.map_name == map_name and r.side == side}
    return scope, opponents


def reconcile(events, manifest, *, team: str, map_name: str, side: str) -> dict:
    """Check events against the manifest instead of dropping mismatches.

    Analysis scopes events to manifest rounds; an event recorded in a round
    the manifest does not know would otherwise vanish without a trace. This
    counts them, so a surface can show the discrepancy instead of hiding it.
    """
    scope, _ = manifest_scope(manifest, team=team, map_name=map_name, side=side)
    keys = [(e.match_id, e.round_no) for e in events
            if e.team == team and e.map_name == map_name and e.side == side]
    orphan = sum(1 for k in keys if k not in scope)
    return {"ok": orphan == 0, "events": len(keys), "orphan_events": orphan,
            "scope_rounds": len(scope)}


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total == 0:
        return (0.0, 1.0)
    p = successes / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = (z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))
