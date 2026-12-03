"""Evidence explorer backing data: the rounds behind every tendency.

A pooled percentage hides where the observations came from. These helpers
expose the per-match distribution and the per-round event timeline so a
coach (or judge) can inspect the claim instead of trusting it.
"""
from .events import Event
from .tendencies import Tendency

def per_match_breakdown(events: list[Event], t: Tendency,
                        manifest=None) -> list[dict]:
    """Qualifying vs total rounds for the tendency's scope, per match."""
    scope: dict[str, set] = {}
    if manifest is not None:
        # Same scope as tendencies.detect with a manifest: every round the
        # team played, including rounds that produced no event at all.
        for r in manifest:
            if (r.team == t.team and r.map_name == t.map_name
                    and r.side == t.side):
                scope.setdefault(r.match_id, set()).add(r.round_no)
    else:
        for e in events:
            if (e.team == t.team and e.map_name == t.map_name
                    and e.side == t.side):
                scope.setdefault(e.match_id, set()).add(e.round_no)
    qual = set(t.round_keys)
    rows = []
    for match_id in sorted(scope):
        total = len(scope[match_id])
        q = sum(1 for (m, _r) in qual if m == match_id)
        rows.append({"match_id": match_id, "qualifying": q, "total": total,
                     "frequency": (q / total) if total else 0.0})
    return rows

def round_timeline(events: list[Event], match_id: str, round_no: int) -> list[Event]:
    """Every event in one round, in time order — the replay substitute."""
    return sorted((e for e in events
                   if e.match_id == match_id and e.round_no == round_no),
                  key=lambda e: e.t)

def concentration_warning(breakdown: list[dict]) -> str | None:
    """Flag when one match supplies most of a tendency's evidence."""
    total_q = sum(r["qualifying"] for r in breakdown)
    if total_q == 0:
        return None
    top = max(breakdown, key=lambda r: r["qualifying"])
    if len(breakdown) >= 3 and top["qualifying"] / total_q > 0.5:
        return (f"Evidence is concentrated: {top['qualifying']} of {total_q} "
                f"qualifying rounds come from a single match ({top['match_id']}).")
    return None
