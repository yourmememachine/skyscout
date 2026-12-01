import unittest
from skyscout.synth import generate
from skyscout.tendencies import detect

class SeededTendencies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = generate(seed=7, matches=8)

    def test_trapwire_tendency_found(self):
        t = detect(self.events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertGreaterEqual(t.frequency, 0.65)
        self.assertGreater(t.ci_low, 0.5)
        self.assertEqual(t.matches, 8)

    def test_alarmbot_tendency_found(self):
        t = detect(self.events, team="Sentinels", map_name="Ascent", agent="Killjoy",
                   side="defense", zone="B Site", t_max=30, ability="alarmbot")
        self.assertGreaterEqual(t.frequency, 0.55)
        self.assertGreater(t.ci_low, 0.4)

    def test_operator_tendency_found(self):
        t = detect(self.events, team="Sentinels", map_name="Ascent", agent="Chamber",
                   side="defense", zone="Mid", t_max=20, weapon="operator")
        self.assertGreaterEqual(t.frequency, 0.45)

    def test_no_false_tendency_in_control_zone(self):
        t = detect(self.events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="B Link", t_max=20, ability="trapwire")
        self.assertLess(t.frequency, 0.35)

    def test_round_keys_match_count(self):
        t = detect(self.events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertEqual(len(t.round_keys), t.qualifying_rounds)

if __name__ == "__main__":
    unittest.main()
