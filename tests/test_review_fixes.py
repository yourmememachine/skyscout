import json, subprocess, time, unittest, urllib.request, urllib.error
from skyscout.events import Event, wilson_interval
from skyscout.synth import generate, generate_null
from skyscout.zones import MAPS, zone_at
from skyscout.scan import scan
from skyscout.tendencies import detect
from skyscout.antistrat import evaluate, evaluate_all, check_invalidation
from skyscout.events import Event as _Event

def ev(match, rnd, agent="Cypher", ability="trapwire", weapon=None,
       kind="ability_cast", zone="A Main", t=10, sk="placement", side="defense"):
    return Event(match_id=match, round_no=rnd, map_name="Ascent", patch="11.10",
                 team="Sentinels", opponent="Fnatic", player="p", agent=agent,
                 side=side, kind=kind, ability=ability, weapon=weapon,
                 x=0.3, y=0.7, zone=zone, t=t, spatial_kind=sk)

class ScanCrashCase(unittest.TestCase):
    def test_agent_with_ability_and_weapon_events(self):
        events = [ev("m1", 1, agent="Chamber", ability="trademark"),
                  ev("m1", 1, agent="Chamber", ability=None, weapon="operator",
                     kind="weapon_possession", zone="Mid", sk="cast_origin")]
        events += [ev(f"m{i}", r) for i in range(1, 4) for r in range(1, 9)]
        out = scan(events, team="Sentinels", map_name="Ascent", min_rounds=5)
        self.assertTrue(any(t.weapon == "operator" for t in out))

class ZoneIntegrity(unittest.TestCase):
    def test_zones_pairwise_disjoint(self):
        zs = list(MAPS["Ascent"].items())
        for i, (n1, (a, b, c, d)) in enumerate(zs):
            for n2, (e, f, g, h) in zs[i + 1:]:
                self.assertFalse(a < g and e < c and b < h and f < d,
                                 f"{n1} overlaps {n2}")

    def test_synth_coordinates_match_labels(self):
        for gen in (generate, generate_null):
            for e in gen():
                self.assertEqual(zone_at(e.map_name, e.x, e.y), e.zone)

class SpatialHonesty(unittest.TestCase):
    def test_cast_origin_wording_and_caveat(self):
        events = generate()
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Chamber",
                   side="defense", zone="Mid", t_max=20, weapon="operator")
        card = evaluate(t)
        self.assertIsNotNone(card)
        # A weapon is held, not cast (round-3 fix): the card says "held in"
        # and the caveat is about the holder's position, not a landing.
        self.assertIn("held in", card.recommendation)
        self.assertIn("holder's recorded position", card.recommendation)
        self.assertNotIn("landed was not observed", card.recommendation)

    def test_mixed_kinds_no_card(self):
        events = []
        for m in range(1, 5):
            for r in range(1, 13):
                events.append(ev(f"x-{m}", r, sk="placement" if r % 2 else "cast_origin"))
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertEqual(len(t.spatial_kinds), 2)
        self.assertIsNone(evaluate(t))

    def test_attack_side_no_card(self):
        events = [ev(f"a-{m}", r, side="attack") for m in range(1, 5) for r in range(1, 13)]
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="attack", zone="A Main", t_max=20, ability="trapwire")
        self.assertIsNone(evaluate(t))

class BreadthGate(unittest.TestCase):
    def test_two_hot_two_cold_matches_no_card(self):
        events = []
        rates = {"h-1": 17, "h-2": 17, "h-3": 3, "h-4": 3}
        for m, k in rates.items():
            for r in range(1, 21):
                events.append(ev(m, r, agent="Sova", ability="recon_bolt",
                                 zone="Mid", sk="cast_origin"))
                if r <= k:
                    events.append(ev(m, r))
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertEqual(t.matches_with_pattern, 2)
        self.assertIsNone(evaluate(t))

class InvalidationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        events = generate()
        cls.trap = detect(events, team="Sentinels", map_name="Ascent",
                          agent="Cypher", side="defense", zone="A Main",
                          t_max=20, ability="trapwire")
        from skyscout.antistrat import evaluate
        cls.card = evaluate(cls.trap)
        assert cls.card is not None

    def test_holds_on_similar_data(self):
        self.assertEqual(check_invalidation(self.card, self.trap, generate(seed=8)),
                         "holds")

    def test_invalidated_when_pattern_vanishes(self):
        out = check_invalidation(self.card, self.trap, generate_null(seed=5))
        self.assertTrue(out.startswith("invalidated"), out)

    def test_insufficient_on_empty(self):
        self.assertEqual(check_invalidation(self.card, self.trap, []),
                         "insufficient data")

    def test_invalidated_when_player_changes(self):
        events = generate(seed=8)
        moved = [Event(**{**e.__dict__, "player": "someone-else"})
                 if e.ability == "trapwire" and e.zone == "A Main" else e
                 for e in events]
        out = check_invalidation(self.card, self.trap, moved)
        self.assertTrue(out.startswith("invalidated: pattern moved"), out)

class WilsonEdges(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(wilson_interval(0, 0), (0.0, 1.0))
        lo, hi = wilson_interval(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertGreater(hi, 0.0)
        lo, hi = wilson_interval(10, 10)
        self.assertEqual(hi, 1.0)
        self.assertLess(lo, 1.0)

class AppRobustness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen(
            ["python3", "app.py", "--port", "8799"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen("http://127.0.0.1:8799/api/overview", timeout=1)
                break
            except Exception:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8799{path}", timeout=3) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_bad_params_get_json_errors(self):
        code, body = self.get("/api/breakdown?id=nope")
        self.assertEqual(code, 404)  # unknown id: 404, not 400 (round-3 fix)
        self.assertIn("error", body)
        code, body = self.get("/api/round?match=m&round=abc")
        self.assertEqual(code, 400)
        code, body = self.get("/nope")
        self.assertEqual(code, 404)

    def test_label_in_every_payload(self):
        for path in ("/api/overview", "/api/tendencies"):
            _c, body = self.get(path)
            items = body if isinstance(body, list) else [body]
            for item in items:
                self.assertIn("DEMONSTRATION DATA", item["label"])

    def test_cards_present_and_bounded(self):
        _c, body = self.get("/api/tendencies")
        cards = [t for t in body if t["counter"]]
        r4 = [t for t in cards if t["counter"]["rule_id"] == "R4"]
        self.assertLessEqual(len(r4), 1)
        self.assertTrue(any(t["counter"]["rule_id"] == "R1" for t in cards))

if __name__ == "__main__":
    unittest.main()

class RoundTwoFixes(unittest.TestCase):
    def test_t95_rounds_down_not_to_z(self):
        from skyscout.tendencies import _t95
        self.assertEqual(_t95(11), 2.23)   # df 11 -> tabulated df 10
        self.assertEqual(_t95(13), 2.18)   # df 13 -> tabulated df 12
        self.assertEqual(_t95(4), 2.78)

    def test_opponents_counted_only_where_pattern_shows(self):
        events = []
        opps = {"p-1": "Fnatic", "p-2": "LOUD", "p-3": "NRG", "p-4": "G2 Esports"}
        for m, opp in opps.items():
            for r in range(1, 13):
                e = ev(m, r, agent="Sova", ability="recon_bolt", zone="Mid",
                       sk="cast_origin")
                events.append(Event(**{**e.__dict__, "opponent": opp}))
                if m in ("p-1", "p-2"):  # pattern in only 2 of 4 matches
                    t = ev(m, r)
                    events.append(Event(**{**t.__dict__, "opponent": opp}))
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        self.assertEqual(t.matches, 4)
        self.assertEqual(t.matches_with_pattern, 2)
        self.assertEqual(t.opponents, 2)

    def test_dominant_kind_card_with_minority_noted(self):
        events = []
        for m in range(1, 5):
            for r in range(1, 16):
                events.append(ev(f"d-{m}", r, sk="placement"))
        events.append(ev("d-1", 1, sk="cast_origin"))  # one stray kind
        t = detect(events, team="Sentinels", map_name="Ascent", agent="Cypher",
                   side="defense", zone="A Main", t_max=20, ability="trapwire")
        card = evaluate(t)
        self.assertIsNotNone(card)
        self.assertIn("cast_origin ×1", card.evidence)

    def test_scan_matches_detect(self):
        events = generate()
        scanned = {(t.agent, t.ability, t.weapon, t.zone): t
                   for t in scan(events, team="Sentinels", map_name="Ascent")}
        for key in [("Cypher", "trapwire", None, "A Main"),
                    ("Killjoy", "alarmbot", None, "B Site"),
                    ("Chamber", None, "operator", "Mid")]:
            agent, ability, weapon, zone = key
            d = detect(events, team="Sentinels", map_name="Ascent", agent=agent,
                       side="defense", zone=zone, t_max=25,
                       ability=ability, weapon=weapon)
            s = scanned[key]
            self.assertEqual((s.qualifying_rounds, s.total_rounds, s.frequency),
                             (d.qualifying_rounds, d.total_rounds, d.frequency))

    def test_scan_scales(self):
        import time
        events = generate(seed=3, matches=200)  # ~7,400 events, 2,400 rounds
        start = time.time()
        out = scan(events, team="Sentinels", map_name="Ascent")
        self.assertLess(time.time() - start, 2.0)
        self.assertTrue(out)
