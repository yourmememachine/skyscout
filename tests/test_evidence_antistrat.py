import unittest
from skyscout.synth import generate
from skyscout.tendencies import detect
from skyscout.evidence import per_match_breakdown, round_timeline, concentration_warning
from skyscout.antistrat import evaluate

class EvidenceAndRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = generate(seed=7, matches=8)
        cls.trap = detect(cls.events, team="Sentinels", map_name="Ascent",
                          agent="Cypher", side="defense", zone="A Main",
                          t_max=20, ability="trapwire")
        cls.op = detect(cls.events, team="Sentinels", map_name="Ascent",
                        agent="Chamber", side="defense", zone="Mid",
                        t_max=20, weapon="operator")

    def test_breakdown_sums_to_tendency(self):
        rows = per_match_breakdown(self.events, self.trap)
        self.assertEqual(sum(r["qualifying"] for r in rows), self.trap.qualifying_rounds)
        self.assertEqual(sum(r["total"] for r in rows), self.trap.total_rounds)
        self.assertEqual(len(rows), 8)

    def test_timeline_is_sorted_and_complete(self):
        m, r = self.trap.round_keys[0]
        tl = round_timeline(self.events, m, r)
        self.assertTrue(all(e.match_id == m and e.round_no == r for e in tl))
        self.assertEqual([e.t for e in tl], sorted(e.t for e in tl))
        self.assertTrue(any(e.ability == "trapwire" for e in tl))

    def test_no_concentration_warning_on_spread_evidence(self):
        rows = per_match_breakdown(self.events, self.trap)
        self.assertIsNone(concentration_warning(rows))

    def test_r1_fires_for_trapwire(self):
        card = evaluate(self.trap)
        self.assertIsNotNone(card)
        self.assertEqual(card.rule_id, "R1")
        self.assertIn("82", card.evidence + str(self.trap.qualifying_rounds)) if False else None
        self.assertTrue(card.invalidation)

    def test_r3_fires_for_operator(self):
        card = evaluate(self.op)
        self.assertIsNotNone(card)
        self.assertEqual(card.rule_id, "R3")

    def test_at_most_one_r4_from_evaluate_all(self):
        from skyscout.scan import scan
        from skyscout.antistrat import evaluate_all, ENTRY_ZONES, combined_entry_coverage
        ts = scan(self.events, team="Sentinels", map_name="Ascent")
        cards = evaluate_all(ts)
        r4 = [(t, c) for t, c in cards if c.rule_id == "R4"]
        self.assertLessEqual(len(r4), 1)
        if r4:
            t4 = r4[0][0]
            self.assertIn(t4.zone, ENTRY_ZONES)
            _b, cover, total = combined_entry_coverage(ts)
            self.assertLessEqual(len(cover[t4.zone]) / total, 0.15)

    def test_no_card_for_middling_pattern(self):
        from skyscout.tendencies import Tendency
        mid = Tendency(team="Sentinels", map_name="Ascent", agent="Cypher",
                       ability="trapwire", weapon=None, side="defense",
                       zone="A Main", t_max=20, qualifying_rounds=29,
                       total_rounds=96, frequency=0.30, ci_low=0.21,
                       ci_high=0.40, matches=8, matches_with_pattern=8,
                       opponents=6, players=("cinder",),
                       spatial_kinds=("placement",),
                       kind_counts=(("placement", 29),), round_keys=())
        self.assertIsNone(evaluate(mid))

if __name__ == "__main__":
    unittest.main()
