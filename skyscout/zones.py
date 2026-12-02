"""Schematic callout zones for Ascent in normalized coordinates.

Original schematic rectangles, not game artwork. Zones are the aggregation
unit coaches actually call out; the coordinate heatmap renders on top of the
same normalized space.
"""
ZONES_ASCENT = {
    # name: (x_min, y_min, x_max, y_max)
    "Attacker Spawn": (0.02, 0.78, 0.20, 0.98),
    "A Main":         (0.22, 0.62, 0.44, 0.86),
    "A Site":         (0.48, 0.60, 0.72, 0.88),
    "A Link":         (0.46, 0.40, 0.60, 0.58),
    "Mid":            (0.36, 0.34, 0.46, 0.56),
    "B Main":         (0.20, 0.10, 0.42, 0.32),
    "B Site":         (0.50, 0.06, 0.74, 0.30),
    "B Link":         (0.60, 0.32, 0.74, 0.52),
    "Defender Spawn": (0.78, 0.38, 0.97, 0.62),
}
MAPS = {"Ascent": ZONES_ASCENT}

def zone_at(map_name: str, x: float, y: float) -> str:
    for name, (x0, y0, x1, y1) in MAPS[map_name].items():
        if x0 <= x <= x1 and y0 <= y <= y1:
            return name
    return "Open"
