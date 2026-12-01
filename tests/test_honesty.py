import unittest
from skyscout.events import Event
from skyscout.synth import generate_null
from skyscout.tendencies import detect
from skyscout.scan import scan
from skyscout.evidence import per_match_breakdown, concentration_warning
from skyscout.antistrat import evaluate

class NullSimulation(unittest.TestCase):
    """No seeded tendency in -> no strong tendency out, across many seeds."""

    def test_no_strong_cards_from_noise(self):
        for seed in range(100, 130):
            events = generate_null(seed=seed, matches=8)
            for t in scan(events, team="Sentinels", map_name="Ascent"):
                card = evaluate(t)
                if card is not None:
                    self.assertEqual(card.rule_id, "R4",
                                     f"seed {seed}: {card.rule_id} fired on noise "
                                     f"({t.agent} {t.ability or t.weapon} {t.zone} "
                                     f"{t.qualifying_rounds}/{t.total_rounds})")

    def test_no_high_frequencies_from_noise(self):
        for seed in range(200, 215):
            events = generate_null(seed=seed, matches=8)
            for t in scan(events, team="Sentinels", map_name="Ascent"):
                self.assertLess(t.frequency, 0.5,
                                f"seed {seed}: noise produced {t.frequency:.0%}")

class ConcentrationWarningFires(unittest.TestCase):
    """A pattern living in a single match must be flagged, not pooled away."""

    def _events(self):
        evs = []
        for m in (1, 2, 3):
            for r in range(1, 13):
                # one scope-establishing event per round
                evs.append(Event(match_id=f"c-{m}", round_no=r, map_name="Ascent",
                                 patch="11.10", team="Sentinels", opponent="Fnatic",
                                 player="p", agent="Sova", side="defense",
                                 kind="ability_cast", ability="recon_bolt",
                                 weapon=None, x=0.5, y=0.5, zone="Mid", t=50,
                                 spatial_kind="cast_origin"))
        for r in range(1, 13):  # trapwire in A Main: all of match 1...
            evs.append(Event(match_id="c-1", round_no=r, map_name="Ascent",
                             patch="11.10", team="Sentinels", opponent="Fnatic",
                             player="c", agent="Cypher", side="defense",
                             kind="ability_cast", ability="trapwire", weapon=None,
                             x=0.3, y=0.7, zone="A Main", t=10,
                             spatial_kind="placement"))
        evs.append(Event(match_id="c-2", round_no=1, map_name="Ascent",  # ...one stray
                         patch="11.10", team="Sentinels", opponent="Fnatic",
                         player="c", agent="Cypher", side="defense",
                         kind="ability_cast", ability="trapwire", weapon=None,
                         x=0.3, y=0.7, zone="A Main", t=10, spatial_kind="placement"))
        return evs

    def test_warning_fires(self):
        events = self._events()
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        rows = per_match_breakdown(events, t)
        self.assertIsNotNone(concentration_warning(rows))

if __name__ == "__main__":
    unittest.main()
