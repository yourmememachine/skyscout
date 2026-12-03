"""Deterministic synthetic match generator — the demo laboratory.

Generates matches in the canonical event shape with seeded, labelled
tendencies per map. The engine's tests assert it rediscovers them. This data
is demonstration data and is labelled as such everywhere it surfaces.

manifest() returns the round manifest for the same match plan: every round
played, including rounds that produced no event. It is the denominator the
analysis prefers whenever it exists.
"""
import random
from .events import Event, RoundRecord
from .zones import zone_at

TEAM = "Sentinels"
OPPONENTS = ["Fnatic", "Paper Rex", "LOUD", "NRG", "G2 Esports", "Team Heretics"]
ROUNDS_PER_MATCH = 12


def _match_plan(matches: int, map_name: str):
    """(match_id, opponent, patch) per match — shared by events + manifest."""
    prefix = "synth" if map_name == "Ascent" else "synthb"
    return [(f"{prefix}-{m + 1:02d}", OPPONENTS[m % len(OPPONENTS)],
             "11.10" if m < 5 else "11.11") for m in range(matches)]


def _ev(rng, match_id, round_no, patch, opponent, player, agent, side, kind,
        ability, weapon, zone, t, spatial_kind, map_name="Ascent"):
    # Coordinates are sampled inside the labelled zone's own rectangle, so a
    # coordinate plot can never contradict the zone on the tendency card.
    from .zones import MAPS
    x0, y0, x1, y1 = MAPS[map_name][zone]
    x = rng.uniform(x0 + 0.01, x1 - 0.01); y = rng.uniform(y0 + 0.01, y1 - 0.01)
    return Event(match_id=match_id, round_no=round_no, map_name=map_name, patch=patch,
                 team=TEAM, opponent=opponent, player=player, agent=agent, side=side,
                 kind=kind, ability=ability, weapon=weapon, x=x, y=y,
                 zone=zone_at(map_name, x, y) if zone == "auto" else zone,
                 t=t, spatial_kind=spatial_kind)


def generate(seed: int = 7, matches: int = 8, map_name: str = "Ascent") -> list[Event]:
    rng = random.Random(seed)
    events: list[Event] = []
    for match_id, opponent, patch in _match_plan(matches, map_name):
        for r in range(1, ROUNDS_PER_MATCH + 1):  # defense rounds
            if map_name == "Bind":
                events += _bind_round(rng, match_id, r, patch, opponent)
            else:
                events += _ascent_round(rng, match_id, r, patch, opponent)
    if map_name == "Ascent":
        events += _decoy()
    return events


def _decoy() -> list[Event]:
    """A hot-match decoy: one match floods a cell the rest never touch.

    In synth-03 only, violet also sets her alarmbot on A Site in all 12
    rounds. The pooled cell reads 12/96 — far too weak for a card — and the
    per-match breakdown shows every qualifying round in a single match, so
    the concentration warning fires on a real card-adjacent cell instead of
    only on noise. Drawn from its own stream so the seeded tendencies'
    numbers never move.
    """
    rng = random.Random(4242)
    match_id, opponent, patch = _match_plan(8, "Ascent")[2]
    return [_ev(rng, match_id, r, patch, opponent, "violet", "Killjoy",
                "defense", "ability_cast", "alarmbot", None,
                "A Site", rng.uniform(4, 20), "placement")
            for r in range(1, ROUNDS_PER_MATCH + 1)]


def generate_attack(seed: int = 7, matches: int = 8,
                    map_name: str = "Ascent") -> list[Event]:
    """Attack-side laboratory: one seeded default, plus noise.

    Faye's Sova opens most attack rounds with a recon bolt from the entry
    zone (A Main on Ascent, A Lobby on Bind) — the pattern the R5 rule
    answers. Its own random stream, offset from the defense seed, so the
    two halves of the laboratory never interfere.
    """
    rng = random.Random(seed + 1000)
    entry = "A Main" if map_name == "Ascent" else "A Lobby"
    noise_zones = (["A Site", "B Site", "Mid", "A Main"] if map_name == "Ascent"
                   else ["A Site", "B Site", "A Lobby", "B Long"])
    events: list[Event] = []
    for match_id, opponent, patch in _match_plan(matches, map_name):
        for r in range(1, ROUNDS_PER_MATCH + 1):  # attack rounds
            if rng.random() < 0.67:
                events.append(_ev(rng, match_id, r, patch, opponent, "faye",
                                  "Sova", "attack", "ability_cast", "recon_bolt",
                                  None, entry, rng.uniform(3, 18),
                                  "cast_origin", map_name))
            for agent, ability in (("Omen", "dark_cover"),
                                   ("Killjoy", "turret")):
                if rng.random() < 0.20:
                    zone = rng.choice(noise_zones)
                    events.append(_ev(rng, match_id, r, patch, opponent, "noise",
                                      agent, "attack", "ability_cast", ability,
                                      None, zone, rng.uniform(0, 90),
                                      "cast_origin", map_name))
    return events


def _ascent_round(rng, match_id, r, patch, opponent) -> list[Event]:
    out = []
    # Seeded tendency 1: Cypher trapwire, A Main, first 20s, ~80% of rounds
    if rng.random() < 0.80:
        out.append(_ev(rng, match_id, r, patch, opponent, "cinder", "Cypher",
                       "defense", "ability_cast", "trapwire", None,
                       "A Main", rng.uniform(2, 19), "placement"))
    # Seeded tendency 2: Killjoy alarmbot, B Site, ~70% of rounds
    if rng.random() < 0.70:
        out.append(_ev(rng, match_id, r, patch, opponent, "violet", "Killjoy",
                       "defense", "ability_cast", "alarmbot", None,
                       "B Site", rng.uniform(3, 25), "placement"))
    # Seeded tendency 3: Operator possession, Mid setup, 0-20s, ~60% of rounds
    if rng.random() < 0.60:
        out.append(_ev(rng, match_id, r, patch, opponent, "hawk", "Chamber",
                       "defense", "weapon_possession", None, "operator",
                       "Mid", rng.uniform(4, 18), "cast_origin"))
    # Background noise: random other utility, no pattern
    for agent, ability in (("Sova", "recon_bolt"), ("Omen", "dark_cover"),
                           ("Cypher", "trapwire"), ("Killjoy", "alarmbot")):
        if rng.random() < 0.25:
            zone = rng.choice(["A Site", "B Main", "A Link", "B Link", "Mid"])
            out.append(_ev(rng, match_id, r, patch, opponent, "noise", agent,
                           "defense", "ability_cast", ability, None,
                           zone, rng.uniform(0, 90), "cast_origin"))
    return out


def _bind_round(rng, match_id, r, patch, opponent) -> list[Event]:
    out = []
    # Seeded tendency 1: Killjoy turret, A Site, ~75% of rounds
    if rng.random() < 0.75:
        out.append(_ev(rng, match_id, r, patch, opponent, "violet", "Killjoy",
                       "defense", "ability_cast", "turret", None,
                       "A Site", rng.uniform(3, 22), "placement", "Bind"))
    # Seeded tendency 2: Cypher trapwire, B Long choke, ~65% of rounds
    if rng.random() < 0.65:
        out.append(_ev(rng, match_id, r, patch, opponent, "cinder", "Cypher",
                       "defense", "ability_cast", "trapwire", None,
                       "B Long", rng.uniform(2, 20), "placement", "Bind"))
    # Seeded tendency 3: Operator possession, B Window, ~55% of rounds
    if rng.random() < 0.55:
        out.append(_ev(rng, match_id, r, patch, opponent, "hawk", "Chamber",
                       "defense", "weapon_possession", None, "operator",
                       "B Window", rng.uniform(4, 18), "cast_origin", "Bind"))
    # Background noise
    for agent, ability in (("Sova", "recon_bolt"), ("Omen", "dark_cover"),
                           ("Cypher", "trapwire"), ("Killjoy", "turret")):
        if rng.random() < 0.25:
            zone = rng.choice(["A Site", "A Lobby", "B Site", "B Long", "A Short"])
            out.append(_ev(rng, match_id, r, patch, opponent, "noise", agent,
                           "defense", "ability_cast", ability, None,
                           zone, rng.uniform(0, 90), "cast_origin", "Bind"))
    return out


def manifest(matches: int = 8, map_name: str = "Ascent",
             side: str = "defense") -> list[RoundRecord]:
    """The round manifest for the generated plan: 12 rounds a match."""
    out: list[RoundRecord] = []
    for match_id, opponent, _patch in _match_plan(matches, map_name):
        for r in range(1, ROUNDS_PER_MATCH + 1):
            out.append(RoundRecord(match_id=match_id, round_no=r, team=TEAM,
                                   map_name=map_name, side=side,
                                   opponent=opponent))
    return out


def generate_null(seed: int = 100, matches: int = 8) -> list[Event]:
    """Noise-only dataset: the same background process, NO seeded tendencies.

    Used by the false-positive tests — a sound engine must not manufacture
    strong tendencies (or strong anti-strat cards) from this data.
    """
    rng = random.Random(seed)
    events: list[Event] = []
    for m in range(matches):
        match_id = f"null-{m+1:02d}"
        opponent = OPPONENTS[m % len(OPPONENTS)]
        for r in range(1, 13):
            for agent, ability in (("Sova", "recon_bolt"), ("Omen", "dark_cover"),
                                   ("Cypher", "trapwire"), ("Killjoy", "alarmbot"),
                                   ("Chamber", "operator")):
                if rng.random() < 0.25:
                    zone = rng.choice(["A Site", "B Main", "A Link", "B Link", "Mid",
                                       "A Main", "B Site"])
                    if ability == "operator":
                        events.append(_ev(rng, match_id, r, "11.10", opponent, "noise",
                                          agent, "defense", "weapon_possession", None,
                                          "operator", zone, rng.uniform(0, 90),
                                          "cast_origin"))
                    else:
                        events.append(_ev(rng, match_id, r, "11.10", opponent, "noise",
                                          agent, "defense", "ability_cast", ability,
                                          None, zone, rng.uniform(0, 90), "cast_origin"))
    return events
