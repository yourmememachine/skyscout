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

def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total == 0:
        return (0.0, 1.0)
    p = successes / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = (z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))
